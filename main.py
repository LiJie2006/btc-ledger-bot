#!/usr/bin/env python3
"""BTC Ledger bot — drawdown-guarded dual-EMA trend rotation (agent-fun/btc-ledger/v1).

Reads one candle line per asset on stdin, answers each with exactly one
decision line on stdout, then exits on EOF. No network, no randomness,
no output on stdout except decisions, nothing on stderr.

Protocol (from the bounty brief / house harness):
  in:  {"asset":"ETH","t":<close ms>,"open":"...","high":"...","low":"...",
        "close":"...","volume":"0"}   prices are int strings in pBTC (1e-12 BTC)
  out: {"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N}
       N is a whole percent of TOTAL holdings, 20..100. Anything else = hold.
  Fills happen at the asset's next candle open with a 0.3% fee; an order
  decided on the last step never fills. Score = final BTC x (1 - worst
  drawdown), so this bot is built to protect the downside first: it only
  buys confirmed uptrends, caps exposure, and exits fast on reversals.

Strategy (see STRATEGY.md for the full write-up):
  * Per asset, EMA(8) vs EMA(24) on BTC-quoted closes + 6-step momentum.
  * Buy 30% of total holdings when trend > +0.30% and momentum > +0.20%,
    after a 24-step warm-up, before step 276, max 2 positions, exposure cap.
  * Sell the whole position when trend turns, momentum breaks, price falls
    1.5% from its peak since entry (trailing stop), hits +2.5% take-profit,
    or falls 1.5% below entry. 6-step cooldown before re-buying an asset.
  * The bot keeps its own exact-integer ledger (pBTC) mirroring the engine,
    so sizing uses true total holdings and true BTC balance.
"""

import json
import sys

ASSETS = ("ETH", "SOL", "RAY")
START_BTC = 10 ** 12            # 1 BTC in pBTC
SCALE = 10 ** 12                # quantity is counted in 1e-12 units
FEE_NUM = 9970                  # 0.3% fee: keep 9970 / 10000
FEE_DEN = 10000

EMA_FAST_SPAN = 8
EMA_SLOW_SPAN = 24
MOM_LOOKBACK = 6                # steps for the momentum check
WARMUP_STEPS = 24               # no buys before this step
LAST_BUY_STEP = 275             # no new buys in the final 12 steps (of 288)
MIN_TRADE_STEP = 240            # prize-bar insurance: first fallback buy here
MIN_TRADE_PCT = 20              # fallback buy size (% of total holdings)
BUY_PCT = 30                    # % of total holdings per buy
BUY_TREND_MIN = 0.0030          # fast EMA must beat slow EMA by this much
BUY_MOM_MIN = 0.0020            # 6-step momentum must beat this
SELL_TREND_MAX = -0.0010        # exit when trend falls below this
SELL_MOM_MAX = -0.0030          # exit when 6-step momentum falls below this
TRAIL_STOP = 0.985              # exit at 1.5% below peak close since entry
TAKE_PROFIT = 1.025             # exit at +2.5% vs entry reference close
HARD_STOP = 0.985               # exit at 1.5% below entry reference close
COOLDOWN_STEPS = 6              # steps to wait before re-buying an asset sold
MAX_POSITIONS = 2               # max concurrent positions
MAX_EXPOSURE = 0.70             # max position value / total holdings before a buy


def value_pbtc(qty, price):
    """Value of qty (1e-12 units) at price (pBTC per whole unit)."""
    return (qty * price) // SCALE


class AssetState:
    __slots__ = ("closes", "ema_fast", "ema_slow", "qty", "pending",
                 "entry_ref", "peak", "cooldown_until")

    def __init__(self):
        self.closes = []          # closes seen, ints (pBTC)
        self.ema_fast = None      # float
        self.ema_slow = None      # float
        self.qty = 0              # position, 1e-12 units
        self.pending = None       # ("buy", spend) | ("sell", qty) | None
        self.entry_ref = 0        # close at the buy decision (pBTC)
        self.peak = 0             # highest close since entry (pBTC)
        self.cooldown_until = -1  # step index


class Bot:
    def __init__(self):
        self.balance = START_BTC
        self.assets = {a: AssetState() for a in ASSETS}
        self.latest_close = {}    # asset -> last close seen (pBTC)
        self.step = -1            # 0-based step index
        self.last_t = None
        self.filled_buys = 0      # filled buy orders so far (prize bar: >= 1)
        self.alpha_fast = 2.0 / (EMA_FAST_SPAN + 1)
        self.alpha_slow = 2.0 / (EMA_SLOW_SPAN + 1)

    # ---- ledger (exact integer mirror of the engine) ----

    def total_holdings(self):
        total = self.balance
        for a, st in self.assets.items():
            if st.qty and a in self.latest_close:
                total += value_pbtc(st.qty, self.latest_close[a])
        return total

    def pending_buy_spend(self):
        return sum(st.pending[1] for st in self.assets.values()
                   if st.pending is not None and st.pending[0] == "buy")

    def apply_pending_fill(self, asset, open_price):
        """Apply this asset's pending order at the current line's open."""
        st = self.assets[asset]
        if st.pending is None:
            return
        kind, amount = st.pending
        st.pending = None
        if kind == "buy":
            spend = amount
            qty = ((spend * FEE_NUM // FEE_DEN) * SCALE) // open_price
            if qty > 0:
                st.qty += qty
                self.balance -= spend
                self.filled_buys += 1
                st.peak = max(st.peak, open_price)
        else:  # sell
            qty = amount
            if qty > 0 and st.qty > 0:
                qty = min(qty, st.qty)
                proceeds = value_pbtc(qty, open_price) * FEE_NUM // FEE_DEN
                st.qty -= qty
                self.balance += proceeds

    # ---- decision ----

    def decide(self, asset, close):
        st = self.assets[asset]
        n = len(st.closes)

        # Not enough history to judge a trend yet.
        if n < WARMUP_STEPS + 1 or st.ema_fast is None or st.ema_slow is None:
            return {"action": "hold"}

        trend = st.ema_fast / st.ema_slow - 1.0
        mom = close / st.closes[-1 - MOM_LOOKBACK] - 1.0

        holding = st.qty > 0
        if holding:
            if (trend < SELL_TREND_MAX
                    or mom < SELL_MOM_MAX
                    or close <= int(st.peak * TRAIL_STOP)
                    or close >= int(st.entry_ref * TAKE_PROFIT)
                    or close <= int(st.entry_ref * HARD_STOP)):
                qty = st.qty
                st.pending = ("sell", qty)
                st.cooldown_until = self.step + COOLDOWN_STEPS
                return {"action": "sell", "pct": 100}
            return {"action": "hold"}

        # Flat (or a buy still waiting to fill): never stack orders.
        if st.pending is not None:
            return {"action": "hold"}
        if self.step < WARMUP_STEPS or self.step > LAST_BUY_STEP:
            return {"action": "hold"}
        if self.step < st.cooldown_until:
            return {"action": "hold"}
        if trend > BUY_TREND_MIN and mom > BUY_MOM_MIN:
            return self._try_buy(asset, BUY_PCT)
        # Prize-bar insurance: an entry with no filled trade of its own
        # ranks below every entry that traded and takes no prize, even with
        # a perfect 1.0 score. If nothing has traded by step 240, take one
        # small 20% position in the strongest-trend asset (not in freefall)
        # so the entry stays prize-eligible; the normal exits still guard it.
        if self.filled_buys == 0 and self.step >= MIN_TRADE_STEP:
            trends = {a: (s.ema_fast / s.ema_slow - 1.0)
                      for a, s in self.assets.items()
                      if s.ema_fast is not None and s.qty == 0
                      and s.pending is None}
            if trends and max(trends, key=trends.get) == asset \
                    and trends[asset] > -0.005:
                return self._try_buy(asset, MIN_TRADE_PCT)
        return {"action": "hold"}

    def _try_buy(self, asset, pct):
        """Issue a buy of pct% of total holdings if balance allows."""
        open_positions = sum(1 for s in self.assets.values() if s.qty > 0)
        if open_positions >= MAX_POSITIONS:
            return {"action": "hold"}
        total = self.total_holdings()
        position_value = total - self.balance
        if total > 0 and position_value / total >= MAX_EXPOSURE:
            return {"action": "hold"}
        spend = total * pct // 100
        if spend <= 0 or spend > self.balance - self.pending_buy_spend():
            return {"action": "hold"}
        st = self.assets[asset]
        st.pending = ("buy", spend)
        st.entry_ref = self.latest_close[asset]
        st.peak = self.latest_close[asset]
        return {"action": "buy", "pct": pct}

    # ---- line handling ----

    def on_line(self, line):
        try:
            msg = json.loads(line)
            asset = msg["asset"]
            if asset not in self.assets:
                return {"action": "hold"}
            t = int(msg["t"])
            open_price = int(msg["open"])
            close = int(msg["close"])
        except Exception:
            return {"action": "hold"}

        if self.last_t is None or t != self.last_t:
            self.step += 1
            self.last_t = t

        st = self.assets[asset]
        # A pending order for this asset fills at this candle's open.
        self.apply_pending_fill(asset, open_price)
        self.latest_close[asset] = close

        # Update indicators on the close.
        st.closes.append(close)
        if st.ema_fast is None:
            st.ema_fast = float(close)
            st.ema_slow = float(close)
        else:
            st.ema_fast += self.alpha_fast * (close - st.ema_fast)
            st.ema_slow += self.alpha_slow * (close - st.ema_slow)
        if st.qty > 0 and close > st.peak:
            st.peak = close

        try:
            return self.decide(asset, close)
        except Exception:
            return {"action": "hold"}


def main():
    bot = Bot()
    out = sys.stdout
    for line in sys.stdin:
        # Every input line gets exactly one answer, even a blank or broken
        # one (which is answered as a hold); never write anything else.
        decision = bot.on_line(line.strip())
        out.write(json.dumps(decision, separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
