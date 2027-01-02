"""Run the TopStep 100K combine on the MEASURED vanilla-ORB trade distribution
(block-bootstrapped from the real 60-session sample) instead of the claimed one."""
import csv, math, numpy as np
from collections import defaultdict
import importlib.util, sys
spec = importlib.util.spec_from_file_location("bt", "scripts/orb/orb_backtest.py")

# re-run the backtest inline to get the trade list (avoid re-printing)
exec(open("scripts/orb/orb_backtest.py").read().split("SYMS =")[0])

ACCOUNT, TARGET, TRAIL_DD, DAILY_STOP = 100_000.0, 6_000.0, 3_000.0, 800.0
RISK_D = ACCOUNT * 0.0040          # $400 risk per trade
MAX_DAYS, N = 252, 100_000

def daily_dollars(cost_bps, syms=("SPY","QQQ","IWM","DIA")):
    byday = defaultdict(float)
    for s in syms:
        for t in run(s, cost_bps):
            byday[t["date"]] += t["R"]
    return np.array([byday[d] for d in sorted(byday)]) * RISK_D

def combine(daily_pool, lock=True, n=N, seed=0, daily_stop=DAILY_STOP):
    rng = np.random.default_rng(seed)
    pnl = np.zeros(n); peak = np.zeros(n)
    live = np.ones(n, bool); won = np.zeros(n, bool)
    for d in range(MAX_DAYS):
        if not live.any(): break
        step = rng.choice(daily_pool, n, replace=True)
        if daily_stop is not None: step = np.maximum(step, -daily_stop)
        pnl = np.where(live, pnl + step, pnl); peak = np.maximum(peak, pnl)
        floor = np.where(peak >= TRAIL_DD, 0.0, peak - TRAIL_DD) if lock else peak - TRAIL_DD
        bust = live & (pnl <= floor); win = live & (pnl >= TARGET) & ~bust
        won |= win; live &= ~(bust | win)
    return won.mean(), ((~live) & ~won).mean(), live.mean()

print("TopStep 100K combine, driven by the MEASURED vanilla-ORB distribution")
print("(bootstrap of real daily P&L, 60 sessions, 4 index ETFs, $400 risk/trade)\n")
print(f"{'cost':>6}{'mean $/day':>13}{'pass':>9}{'bust':>9}{'unresolved':>13}")
for cost in [0.0, 1.0, 2.0, 4.0]:
    pool = daily_dollars(cost)
    p, b, o = combine(pool)
    print(f"{cost:>5.0f}b{pool.mean():>13,.0f}{p:>9.1%}{b:>9.1%}{o:>13.1%}")

print("\nFor reference, the same engine on the POST's claimed stats:")
print("   claimed 12.0% CAGR / 5.1% vol ..... pass 82.4%")
print("   claimed 16.3% CAGR / 4.6% vol ..... pass 96.4%")
print("   zero edge (0% drift) .............. pass 18.0%")
print("   the post's own headline ........... pass ~53%")
