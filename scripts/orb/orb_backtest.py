"""
Vanilla 15-minute Opening-Range Breakout, exactly as the post describes it:
  mark the 09:30-09:45 ET range, trade the break, flat by the close.

Deliberately NO filter search. The post says the edge is in "what it refuses
to trade" and keeps that private. With 60 sessions of data, searching for a
filter would manufacture one -- that is the overfitting trap, not a test.
We measure the public version and report what it is.
"""
import csv, math, statistics as st
from collections import defaultdict
import numpy as np

OR_END     = 9*60 + 45     # opening range covers bars starting 09:30,09:35,09:40
SESS_START = 9*60 + 30
RISK_FRAC  = 0.0040        # 0.40% per trade, as stated
ACCOUNT    = 100_000.0

def load(sym):
    days = defaultdict(list)
    with open(f"data/orb/{sym}_5m.csv") as f:
        for r in csv.DictReader(f):
            days[r["date"]].append((int(r["min_of_day"]), float(r["o"]),
                                    float(r["h"]), float(r["l"]), float(r["c"])))
    for d in days: days[d].sort()
    return days

def run(sym, cost_bps):
    days = load(sym)
    trades = []
    for d, bars in sorted(days.items()):
        orb = [b for b in bars if SESS_START <= b[0] < OR_END]
        rest = [b for b in bars if b[0] >= OR_END]
        if len(orb) < 3 or len(rest) < 2:
            continue
        hi = max(b[2] for b in orb); lo = min(b[3] for b in orb)
        rng = hi - lo
        if rng <= 0: continue

        side = entry = None
        for i, b in enumerate(rest):
            up, dn = b[2] >= hi, b[3] <= lo
            if up and dn:        # ambiguous bar: skip the day
                side = None; break
            if up:   side, entry, idx = +1, hi, i; break
            if dn:   side, entry, idx = -1, lo, i; break
        if side is None:
            continue

        stop = lo if side > 0 else hi
        risk_per_sh = abs(entry - stop)
        if risk_per_sh <= 0: continue

        exit_px, reason = rest[-1][4], "close"
        for b in rest[idx:]:
            if side > 0 and b[3] <= stop: exit_px, reason = stop, "stop"; break
            if side < 0 and b[2] >= stop: exit_px, reason = stop, "stop"; break

        gross_r = side * (exit_px - entry) / risk_per_sh
        cost_r  = (cost_bps/10_000.0) * entry / risk_per_sh    # round-trip, in R
        trades.append(dict(date=d, sym=sym, side=side, R=gross_r - cost_r,
                           reason=reason, or_pct=rng/entry))
    return trades

def stats(trades, label, n_days):
    if not trades: return
    R = np.array([t["R"] for t in trades])
    wins = R[R > 0]; losses = R[R <= 0]
    # equity at fixed fractional risk, trades grouped by day
    byday = defaultdict(float)
    for t in trades: byday[t["date"]] += t["R"]
    daily_R = np.array([byday[d] for d in sorted(byday)])
    daily_ret = daily_R * RISK_FRAC
    eq = np.cumprod(1 + daily_ret)
    tot = eq[-1] - 1
    ann = (1 + tot) ** (252 / len(daily_ret)) - 1
    vol = daily_ret.std(ddof=1) * math.sqrt(252)
    sharpe = (daily_ret.mean() / daily_ret.std(ddof=1)) * math.sqrt(252) if daily_ret.std(ddof=1) > 0 else float('nan')
    peak = np.maximum.accumulate(eq); mdd = (eq/peak - 1).min()
    # bootstrap CI on Sharpe
    rng = np.random.default_rng(0)
    bs = []
    for _ in range(20_000):
        s = rng.choice(daily_ret, len(daily_ret), replace=True)
        if s.std(ddof=1) > 0: bs.append(s.mean()/s.std(ddof=1)*math.sqrt(252))
    lo, hi = np.percentile(bs, [2.5, 97.5])
    print(f"\n--- {label} ---")
    print(f"  trades {len(R)} over {n_days} sessions | stops {sum(1 for t in trades if t['reason']=='stop')}"
          f" ({sum(1 for t in trades if t['reason']=='stop')/len(trades):.0%})")
    print(f"  win rate {len(wins)/len(R):>6.1%} | avg win {wins.mean() if len(wins) else 0:+.2f}R"
          f" | avg loss {losses.mean() if len(losses) else 0:+.2f}R")
    pf = wins.sum()/abs(losses.sum()) if len(losses) and losses.sum() != 0 else float('inf')
    print(f"  expectancy {R.mean():+.4f}R/trade | profit factor {pf:.2f} | total {R.sum():+.1f}R")
    print(f"  at {RISK_FRAC:.2%} risk: total {tot:+.2%} over {len(daily_ret)} days -> annualised {ann:+.1%}")
    print(f"  vol {vol:.1%} | maxDD {mdd:.1%} | SHARPE {sharpe:.2f}  (95% CI {lo:.2f} to {hi:.2f})")
    return sharpe, lo, hi

SYMS = ["SPY", "QQQ", "IWM", "DIA"]
for cost in [0.0, 1.0, 2.0, 4.0]:
    allt = []
    print(f"\n{'='*74}\nROUND-TRIP COST = {cost:.0f} bps of notional")
    for s in SYMS:
        t = run(s, cost); allt += t
        stats(t, f"{s}  (cost {cost:.0f}bp)", 60)
    stats(allt, f"ALL FOUR POOLED  (cost {cost:.0f}bp)", 60)
