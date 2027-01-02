"""
Does the post's claimed ~53% TopStep pass rate follow from its OWN claimed
strategy statistics? No market data needed.

Screenshots (two frames of one animation):
  frame A (244 attempts): CAGR 12.0%, MaxDD -5.2%, Vol63 5.1%, Sharpe 1.44, EV/mo $1,129
  frame B ( 31 attempts): CAGR 16.3%, MaxDD -5.2%, Vol63 4.6%, Sharpe 1.75, EV/mo $1,460
Rules: $100k, +$6,000 target, $3,000 trailing DD, 0.40% risk/trade, $800 daily stop.

NOTE ON DRIFT: a funded account's P&L is GROSS trading P&L, so the combine is
driven by total return (CAGR), not the excess return implied by Sharpe. We
report both, because which one the author used changes the answer.
"""
import numpy as np

ACCOUNT, TARGET, TRAIL_DD, DAILY_STOP = 100_000.0, 6_000.0, 3_000.0, 800.0
TD, MAX_DAYS, N = 252, 252, 200_000

def simulate(ann_ret, ann_vol, lock=True, daily_stop=DAILY_STOP, n=N, seed=0):
    rng = np.random.default_rng(seed)
    sig = ACCOUNT * ann_vol / np.sqrt(TD)
    mu  = ACCOUNT * ann_ret / TD
    pnl = np.zeros(n); peak = np.zeros(n)
    live = np.ones(n, bool); won = np.zeros(n, bool)
    days = np.full(n, MAX_DAYS, float)
    for d in range(MAX_DAYS):
        if not live.any(): break
        step = rng.normal(mu, sig, n)
        if daily_stop is not None:
            step = np.maximum(step, -daily_stop)
        pnl = np.where(live, pnl + step, pnl)
        peak = np.maximum(peak, pnl)
        floor = np.where(peak >= TRAIL_DD, 0.0, peak - TRAIL_DD) if lock else peak - TRAIL_DD
        bust = live & (pnl <= floor)
        win  = live & (pnl >= TARGET) & ~bust
        days = np.where((bust | win) & (days == MAX_DAYS), d + 1, days)
        won |= win; live &= ~(bust | win)
    return dict(p=won.mean(), b=((~live) & ~won).mean(), o=live.mean(),
                med=float(np.median(days[won]))/21 if won.any() else float('nan'))

RF = 0.046  # implied by frame A: (12.0 - rf)/5.1 = 1.44

print("A) Drift = TOTAL return (CAGR). The correct model for funded-account P&L.")
print(f"{'frame':<10}{'CAGR':>7}{'vol':>7}{'DD rule':<18}{'pass':>8}{'bust':>8}{'open':>7}{'med mo':>8}")
for name, cagr, vol in [("A", 0.120, 0.051), ("B", 0.163, 0.046)]:
    for lock, ln in [(False, "pure trailing"), (True, "locks at +$3k")]:
        r = simulate(cagr, vol, lock=lock)
        print(f"{name:<10}{cagr:>7.1%}{vol:>7.1%}{ln:<18}{r['p']:>8.1%}{r['b']:>8.1%}{r['o']:>7.1%}{r['med']:>8.1f}")

print("\nB) Drift = EXCESS return (Sharpe x vol). Understates a real funded account.")
for name, sh, vol in [("A", 1.44, 0.051), ("B", 1.75, 0.046)]:
    for lock, ln in [(False, "pure trailing"), (True, "locks at +$3k")]:
        r = simulate(sh * vol, vol, lock=lock)
        print(f"{name:<10}{sh*vol:>7.1%}{vol:>7.1%}{ln:<18}{r['p']:>8.1%}{r['b']:>8.1%}{r['o']:>7.1%}{r['med']:>8.1f}")

print("\nC) THE REAL QUESTION: pass rate vs the strategy's true edge (vol fixed 5.1%)")
print(f"{'Sharpe':>7}{'implied CAGR':>14}{'pass (trailing)':>18}{'pass (locked)':>16}")
for sh in [0.0, 0.25, 0.5, 0.75, 1.0, 1.25, 1.44, 1.75, 2.5]:
    cagr = sh * 0.051 + RF
    a = simulate(cagr, 0.051, lock=False, seed=7)
    b = simulate(cagr, 0.051, lock=True,  seed=7)
    print(f"{sh:>7.2f}{cagr:>14.1%}{a['p']:>18.1%}{b['p']:>16.1%}")
