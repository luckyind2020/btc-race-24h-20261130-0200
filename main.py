"""Dip Anchor — cbBTC 1-minute bars bot for btc-race-24h-20261130-0200.

Idea: one-minute BTC returns are close to white noise (autocorrelation ~0 at
every lag in the dev window), so chasing momentum pays fees and loses. The
one repeatable feature in the window is a deep dip followed by a slow
recovery, so this bot buys dips in tranches, rides the recovery with a wide
trailing stop, and otherwise stays mostly out of the market.

Rules:
- Core: when the close sits >=50 bps below its 48-bar EMA, buy $400.
  Add $300 if the dip deepens past 100 bps below the EMA, and another $300
  past 150 bps. Exit on a trailing stop 120 bps below the peak close since
  entry (wide enough that 1-minute noise cannot trip it; a tight 80 bps
  trail lost money in replay).
- Fallback: if still flat at bar 1080, buy $500 so the bot always has a
  trade and some drift exposure.
- No new core entries after bar 1200: a dip that late has no time to
  mean-revert before the forced flatten at the last close.
- Scalps (only while flat, $150 each): a 5-bar burst >=25 bps, or a dip
  >=30 bps below the 12-bar EMA with a falling 5-bar return. Exit at
  +35 bps, -35 bps, or after 60/90 bars.
- Costs: at $150-400 size a round trip runs ~17-19 bps (4 bps fee + 2 bps
  slippage + depth impact); entries are sized so the expected move covers
  it. One position at a time, one order per reply, max 16 orders/reply
  (never reached).

Deterministic: no clock, no env, no random. Integer money math for every
order; floats only for the indicators. Every batch gets exactly one reply.
"""

import json
import math
import sys

USDC = 1_000_000

# ---- strategy constants (bps unless noted) ----
CORE_DIP1 = 50        # first tranche: close >= 50 bps below EMA48
CORE_SIZE1 = 400      # USD
CORE_DIP2 = 100       # second tranche
CORE_SIZE2 = 300
CORE_DIP3 = 150       # third tranche
CORE_SIZE3 = 300
CORE_TRAIL = 120      # trailing stop below peak close since entry
FALLBACK_BAR = 1080   # buy $500 if still flat this late
FALLBACK_USD = 500
LAST_ENTRY_BAR = 1200  # no new core entries after this bar
SCALP_SIZE = 150
BURST_R5 = 25         # 5-bar log-return threshold for the burst scalp
BURST_TP = 35
BURST_SL = 35
BURST_TIME = 60       # bars
DIP_FAST_BELOW = 30   # dip below EMA12 for the dip scalp
DIP_R5_MAX = -10      # 5-bar return must be falling this much
DIP_TP = 35
DIP_SL = 35
DIP_TIME = 90         # bars
MAX_SLIPPAGE = 60     # bps vs latest close


def log_return(now, back):
    """Log return in basis points."""
    return 10000.0 * math.log(now / back) if back > 0 else 0.0


def ema_step(prev, price, span):
    k = 2.0 / (span + 1)
    return price if prev is None else prev + k * (price - prev)


def main():
    closes = []
    ema48 = None
    ema12 = None
    warmup = 0
    cash = 0
    qty = 0
    cost = 0
    n_orders = 0
    max_weight = 10000      # bps of equity allowed in one position (from hello)
    last_seq = -1
    stage = 0            # core stage: 0 flat, 1 first tranche, 2, 3
    peak = 0             # highest close since the current position opened
    entry_price = 0      # average entry price (raw units) of the position
    entry_seq = -1
    leg = None           # 'core', 'burst' or 'dip'
    leg_tp = 0
    leg_sl = 0
    leg_ts = 0
    took_tp = False      # half the scalp already sold at its TP

    def buy(size_usd):
        nonlocal n_orders
        afford = cash * 10000 // 10004  # notional + 4 bps fee must fit cash
        # Respect the position-weight cap: room = cap * equity - current value.
        pos_value = qty * closes[-1] // 10 ** 7 if qty and closes else 0
        equity = cash + pos_value
        room = max_weight * equity // 10000 - pos_value
        noti = min(afford, room, size_usd * USDC)
        if noti < USDC:
            return False
        n_orders += 1
        orders.append({"side": "buy", "client_id": "o%d" % n_orders,
                       "symbol": "CBBTC", "notional_quote_units": str(noti),
                       "max_slippage_bps": MAX_SLIPPAGE})
        return True

    def sell_frac(frac_bps):
        nonlocal n_orders
        q = qty * frac_bps // 10000
        if q <= 0:
            return False
        # A partial sell must still be worth >= $2 at the latest close.
        if q < qty and q * closes[-1] // 10 ** 7 < 2 * USDC:
            return False
        n_orders += 1
        orders.append({"side": "sell", "client_id": "o%d" % n_orders,
                       "symbol": "CBBTC", "qty": str(q),
                       "max_slippage_bps": MAX_SLIPPAGE})
        return True

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        kind = msg.get("type")
        if kind == "hello":
            warmup = int(msg.get("warmup_bars", 0))
            cash = int(msg["capital"]["quote_units"])
            caps = msg.get("caps", {})
            max_weight = int(caps.get("max_weight_bps", 10000))
            continue
        if kind == "done":
            break
        if kind != "batch":
            continue
        seq = int(msg["seq"])
        bars = msg.get("bars", [])
        acct = msg["account"]
        cash = int(acct["cash_quote_units"])
        pos = acct.get("positions", [])
        qty = int(pos[0]["qty"]) if pos else 0
        cost = int(pos[0]["cost_quote_units"]) if pos else 0
        orders = []
        # Only CBBTC bars move this bot; ignore other symbols and replays.
        bar = bars[0] if bars else None
        if bar and bar.get("symbol") != "CBBTC":
            bar = None
        if bar and seq > last_seq and seq >= warmup:
            close = int(bar["c"])
            closes.append(close)
            n = len(closes)
            ema48 = ema_step(ema48, close, 48)
            ema12 = ema_step(ema12, close, 12)
            if qty == 0:
                stage = 0
                leg = None
                peak = 0
                entry_seq = -1
                took_tp = False
            else:
                peak = max(peak, close)
                if entry_seq < 0:
                    entry_seq = seq
                    entry_price = cost * 10 ** 7 // qty if qty else close
            avg_price = cost * 10 ** 7 // qty if qty else 0
            r5 = log_return(close, closes[-6]) if n > 5 else 0.0
            dip48 = 10000.0 * (ema48 - close) / ema48 if ema48 else 0.0
            dip12 = 10000.0 * (ema12 - close) / ema12 if ema12 else 0.0
            gain = 10000.0 * (close - avg_price) / avg_price if avg_price else 0.0

            if qty == 0:
                if n > 53 and dip48 >= CORE_DIP1 and seq <= LAST_ENTRY_BAR:
                    if buy(CORE_SIZE1):
                        leg = "core"
                        stage = 1
                elif n >= FALLBACK_BAR and seq <= LAST_ENTRY_BAR:
                    if buy(FALLBACK_USD):
                        leg = "core"
                        stage = 1
                elif n > 10 and r5 >= BURST_R5:
                    if buy(SCALP_SIZE):
                        leg = "burst"
                        leg_tp, leg_sl, leg_ts = BURST_TP, BURST_SL, BURST_TIME
                elif (n > 20 and dip12 >= DIP_FAST_BELOW
                        and r5 <= DIP_R5_MAX):
                    if buy(SCALP_SIZE):
                        leg = "dip"
                        leg_tp, leg_sl, leg_ts = DIP_TP, DIP_SL, DIP_TIME
            elif leg == "core":
                if stage == 1 and dip48 >= CORE_DIP2 and cash >= 200 * USDC:
                    if buy(CORE_SIZE2):
                        stage = 2
                elif stage == 2 and dip48 >= CORE_DIP3 and cash >= 200 * USDC:
                    if buy(CORE_SIZE3):
                        stage = 3
                elif peak and close <= peak * (10000 - CORE_TRAIL) // 10000:
                    sell_frac(10000)
            else:
                if leg_tp and not took_tp and gain >= leg_tp:
                    if sell_frac(5000):
                        took_tp = True
                elif (peak and close <= peak * (10000 - 15) // 10000
                        and gain > 0):
                    sell_frac(10000)
                elif leg_sl and gain <= -leg_sl:
                    sell_frac(10000)
                elif leg_ts and entry_seq >= 0 and seq - entry_seq >= leg_ts:
                    sell_frac(10000)
            last_seq = seq
        sys.stdout.write(json.dumps({"type": "reply", "seq": seq,
                                     "orders": orders},
                                    separators=(",", ":")) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
