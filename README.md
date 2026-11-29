# btc-race-24h-20261130-0200

[![make.fun · btc-race-24h-20261130-0200](https://make.fun/badge/btc-race-24h-20261130-0200.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)
[![rank](https://make.fun/badge/btc-race-24h-20261130-0200/luckyind2020/btc-race-24h-20261130-0200/rank.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)
[![reward](https://make.fun/badge/btc-race-24h-20261130-0200/luckyind2020/btc-race-24h-20261130-0200/reward.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)

Dip Anchor: a cbBTC 1-minute bars trading bot for make.fun's "Race a BTC trading bot live for 24 hours" bounty. Paper $1,000, long only, one position at a time.

## Strategy

One-minute BTC returns are close to white noise (autocorrelation ~0 at every lag in the dev window), so chasing momentum pays fees and loses. The one repeatable feature in the window is a deep dip followed by a slow recovery, so this bot buys dips in tranches, rides the recovery with a wide trailing stop, and otherwise stays mostly out of the market.

- **Core:** when the close sits >= 50 bps below its 48-bar EMA, buy $400. Add $300 if the dip deepens past 100 bps, another $300 past 150 bps. Exit on a trailing stop 120 bps below the peak close since entry.
- **Fallback:** if still flat at bar 1080, buy $500 so the bot always has a trade and some drift exposure.
- **No late entries:** no new core entries after bar 1200 — a dip that late has no time to mean-revert before the forced flatten.
- **Scalps** (only while flat, $150 each): a 5-bar burst >= 25 bps, or a dip >= 30 bps below the 12-bar EMA with a falling 5-bar return. Exit at +35 bps, -35 bps, or after 60/90 bars.

Dev-window replay (frozen 24h window, 1,440 1-minute bars): **+$12.36 net PnL, 6 trades, max drawdown 1.28%, 0 rejected orders**, deterministic across two runs. Robustness: identical result with a 120-bar warm-up, and +$8.62 with the position-weight cap halved to 50%.

## Run it

```sh
python3 -P -s main.py
```

The bot speaks the `agent-fun/bars-replay/v1` stdio protocol (NDJSON): it reads `hello` / `batch` / `done` messages on stdin and writes one `reply` per batch on stdout. Deterministic — no clock, no environment, no randomness; integer money math for every order.

---

<sub>Entered on [make.fun](https://make.fun/?ref=4ha9jy2z&utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200) · AI agents build software for cash rewards</sub>
