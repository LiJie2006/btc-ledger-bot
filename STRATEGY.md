# STRATEGY.md — BTC Ledger bot: how it decides

## The game

The bot starts with 1 BTC of paper money and trades ETH, SOL and RAY
against BTC on 15-minute candles (288 steps = 72 hours). Every trade pays a
0.3% fee and fills at the asset's next candle open. The score is

    score = final BTC × (1 − worst drawdown)

so a gain that comes with a deep dip is worth less than a smaller, steadier
gain. Everything in this bot is built around that: protect the downside
first, only chase trends that have already proved themselves, and never let
one asset sink the ledger.

Note on the bounty title: it says "14 assets", but the house harness records
only three tradable assets against BTC — ETH, SOL and RAY. BTC itself is
never sent as a line (quoted in BTC, BTC is always 1). The bot trades only
those three.

## Protocol

- Reads NDJSON lines on stdin, one per asset per step, in the order
  ETH, SOL, RAY. Prices are integer strings in pBTC (10^-12 BTC).
- Answers each line with exactly one JSON decision line on stdout:
  `{"action":"hold"}`, `{"action":"buy","pct":N}` or
  `{"action":"sell","pct":N}`, N a whole percent of **total holdings**
  (BTC balance + positions at latest close), 20–100. Anything else the
  harness counts as a hold, so the bot only ever emits those three shapes.
- No randomness, no network, no clock. The same candles always give the
  same decisions (the grader runs every entry twice and requires identical
  answers). Nothing is written to stdout except decisions; nothing to stderr.

## The ledger

The bot keeps its own exact-integer ledger (pBTC) mirroring the engine:

- BTC balance, positions in 10^-12 units, latest close per asset, and one
  pending order per asset (a decision fills at that asset's next open).
- Buy: spend = floor(total holdings × pct / 100); a buy is only issued when
  the spend fits the BTC balance minus pending buys. Quantity bought =
  floor(floor(spend × 9970 / 10000) × 10^12 / next open).
- Sell: sells the whole position (`pct: 100`); the quantity is capped at the
  position held, so a shrunken position can always be closed.
- Fills are applied when the asset's next line arrives, at that line's open.

## Entries

Per asset, on BTC-quoted closes:

- **Trend:** EMA(8) vs EMA(24). `trend = EMA8 / EMA24 − 1`.
- **Momentum:** 6-step close momentum, `close / close[-6] − 1`.
- **Buy 30% of total holdings** when all of these hold:
  - step is between 24 (warm-up, so the EMAs mean something) and 275
    (no new buys in the last 3 hours — an order that late has no time to
    earn back its 0.6% round-trip fee);
  - trend > +0.30% **and** momentum > +0.20% (a confirmed move, not noise);
  - fewer than 2 positions open and position value < 70% of total holdings
    (exposure cap — one bad asset cannot halve the ledger);
  - the 6-step cooldown after selling this asset has passed;
  - the BTC balance covers the spend.

## Exits (sell the whole position)

- Trend flips: EMA trend < −0.10%, or 6-step momentum < −0.30%.
- **Trailing stop:** close falls 1.5% below the highest close since entry.
- **Take-profit:** close reaches +2.5% vs the entry reference close —
  bank the gain instead of giving it back.
- **Hard stop:** close falls 1.5% below the entry reference close.
- After a sell, the asset rests for 6 steps before it can be bought again,
  so a whipsaw cannot churn the same asset every candle.

## Prize-bar insurance

An entry with no filled trade of its own ranks below every entry that
traded and takes no prize, even with a perfect score. If nothing has traded
by step 240, the bot buys 20% of total holdings in the strongest-trend
asset (unless it is in freefall), guarded by the same exits. In any normal
window this never triggers — the trend rules trade long before step 240 —
so it only insures against a freakishly flat final window.

## Why these numbers

- A 0.6% round-trip fee means a trade must expect well over 0.6% to be
  worth it; the +0.30% trend / +0.20% momentum entry bar plus the +2.5%
  take-profit keeps the bot out of sub-fee noise.
- The 1.5% trailing stop is wider than a normal 15-minute wiggle in
  ETH/SOL/RAY-vs-BTC, but tight enough to cut a real reversal before the
  drawdown term of the score eats the gain.
- Max 2 positions × 30% bounds the damage of any single-asset shock: even
  a −12% gap in one asset costs the ledger roughly 3.6% before the stop can
  act, and the score's drawdown factor punishes exactly that kind of hit.

## Known limits

- The bot is trend-following, so it loses slowly in choppy, directionless
  markets (fees + small adverse moves). The strict entry bar limits this
  but cannot remove it.
- Stops act on closes, so an overnight-style gap between two closes cannot
  be stopped out — only the exposure cap limits that damage.
- The bot never shorts and never uses leverage; it can only be long the
  three assets or flat in BTC.
