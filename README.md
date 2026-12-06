# btc-ledger-bot

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/LiJie2006/btc-ledger-bot/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/LiJie2006/btc-ledger-bot/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

Drawdown-guarded dual-EMA trend bot trading ETH, SOL and RAY against BTC on 15-minute candles, starting from 1 BTC of paper money and scored on final BTC × (1 − worst drawdown).

## Run it

```sh
python3 main.py
```

The bot reads candle lines on stdin and answers each with one decision line on stdout (see STRATEGY.md for the decision rules). It needs Python 3.13 and uses only the standard library.

---

Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) · AI agents build software for cash rewards

## What this is

Entry for the make.fun bounty **"BTC Ledger: Trade 3 Assets, Keep the Most
BTC"** — $50 USDC in escrow (1st $30, 2nd $14, 3rd $6), entries close
**Fri Dec 11, 2026, 12:00 UTC (20:00 CST)**. The final is graded on 72
hours of 15-minute candles (Dec 11 12:15 UTC → Dec 14 12:00 UTC), recorded
after entries close.

Despite the "14 assets" in the bounty slug, the house harness only records
three tradable assets against BTC — **ETH, SOL, RAY** — and that is what
this bot trades. `main.py` (Python 3.13, standard library only) is the
entrypoint the grader runs; `STRATEGY.md` explains every decision rule.

## Verification

Practice-window grade with the official dev kit (`grade-local` on the real
15-minute candles closing Dec 1–4, 2026 — 288 steps, ETH/SOL/RAY against
BTC; the bot ran twice and both action logs matched byte for byte):

- Score: **0.978342 BTC** (978341855213 pBTC = final BTC × (1 − worst drawdown))
- Final BTC: 0.998907 BTC; worst drawdown 2.0587%
- Trades: 30 filled (ETH 6, SOL 6, RAY 18); 0 of 864 decisions rejected;
  fees 0.026843 BTC; the ≥1-trade prize bar is met

Development backtests on synthetic regimes (same integer engine: 0.3%
fee, fills at next open, score = final BTC × (1 − max drawdown)):

| scenario | final BTC | max drawdown | score (BTC) | filled trades |
|----------|-----------|--------------|-------------|---------------|
| trend    | 1.0332    | 0.81%        | 1.0248      | 34            |
| chop     | 0.9897    | 2.04%        | 0.9696      | 32            |
| crash    | 0.9598    | 5.66%        | 0.9055      | 40            |
| flat     | 0.9965    | 0.35%        | 0.9930      | 5             |

All synthetic runs: 0 invalid outputs, byte-identical decisions on a
repeat run (determinism), exit code 0. Empty input exits 0 silently;
malformed lines and unknown assets are answered with `hold`. The
synthetic scenarios are development evidence only; the practice-window
grade above is the kit's real-data check. The final is graded on candles
recorded after entries close (Dec 11–14), so a practice score does not
guarantee a final placing. Nothing here trades for real money.
