"""
Walk-forward test of the post's central claim:
   "The edge is entirely in what it refuses to trade."

Method: fit a filter IN-SAMPLE, freeze it, measure OUT-OF-SAMPLE.
Pre-specified filter family (no peeking): opening-range width band,
trade direction, break-time cutoff, overnight-gap size, prior-day trend
alignment. 648 combinations.

The question is NOT "can a filter look good in-sample" -- one always can.
It is "does choosing a filter in-sample buy you anything out-of-sample".
"""
import sys, itertools, math
import numpy as np
sys.path.insert(0, "scripts/orb")
from orb_features import all_trades

MIN_IS_TRADES = 20

WIDTH_BANDS = [(0,100),(0,33),(33,67),(67,100),(0,50),(50,100)]
SIDES       = ["both","long","short"]
CUTOFFS     = [None, 11*60, 12*60, 14*60]
GAPS        = ["all","small","large"]
TRENDS      = ["all","with","against"]

def apply_filter(ts, band, side, cutoff, gapf, trendf, w_lo, w_hi, g_thr):
    out = []
    for t in ts:
        if not (w_lo <= t["or_pct"] <= w_hi):           continue
        if side == "long"  and t["side"] != 1:          continue
        if side == "short" and t["side"] != -1:         continue
        if cutoff is not None and t["break_min"] > cutoff: continue
        ag = abs(t["gap"])
        if gapf == "small" and ag > g_thr:              continue
        if gapf == "large" and ag <= g_thr:             continue
        if trendf == "with"    and t["with_trend"] != 1: continue
        if trendf == "against" and t["with_trend"] != 0: continue
        out.append(t)
    return out

def score(ts):
    if len(ts) < 5: return None
    R = np.array([t["R"] for t in ts])
    sd = R.std(ddof=1)
    return dict(n=len(R), mean=R.mean(), total=R.sum(),
                t=R.mean()/(sd/math.sqrt(len(R))) if sd > 0 else 0.0)

def run_split(trades_is, trades_oos, label):
    # thresholds fit on IS only -- no OOS information used
    w = np.array([t["or_pct"] for t in trades_is])
    g = np.array([abs(t["gap"]) for t in trades_is])
    g_thr = np.median(g)
    pct = lambda p: float(np.percentile(w, p))

    rows = []
    for band, side, cutoff, gapf, trendf in itertools.product(
            WIDTH_BANDS, SIDES, CUTOFFS, GAPS, TRENDS):
        w_lo, w_hi = pct(band[0]), pct(band[1])
        s_is  = score(apply_filter(trades_is,  band, side, cutoff, gapf, trendf, w_lo, w_hi, g_thr))
        if not s_is or s_is["n"] < MIN_IS_TRADES: continue
        s_oos = score(apply_filter(trades_oos, band, side, cutoff, gapf, trendf, w_lo, w_hi, g_thr))
        if not s_oos: continue
        rows.append(dict(cfg=(band, side, cutoff, gapf, trendf),
                         is_mean=s_is["mean"], is_t=s_is["t"], is_n=s_is["n"],
                         oos_mean=s_oos["mean"], oos_t=s_oos["t"], oos_n=s_oos["n"]))
    if not rows:
        print(f"{label}: no eligible filters"); return

    rows.sort(key=lambda r: -r["is_mean"])
    best = rows[0]
    oos_all = np.array([r["oos_mean"] for r in rows])
    is_all  = np.array([r["is_mean"]  for r in rows])

    base_is  = score(trades_is); base_oos = score(trades_oos)
    print(f"\n=== {label} ===")
    print(f"  unfiltered baseline : IS {base_is['mean']:+.3f}R (n={base_is['n']})"
          f" | OOS {base_oos['mean']:+.3f}R (n={base_oos['n']})")
    print(f"  filters evaluated   : {len(rows)}")
    b, s, c, gf, tf = best["cfg"]
    print(f"  BEST IN-SAMPLE      : width{b} {s} cutoff={c} gap={gf} trend={tf}")
    print(f"      in-sample  {best['is_mean']:+.3f}R  t={best['is_t']:+.2f}  n={best['is_n']}")
    print(f"      OUT-OF-SAMPLE {best['oos_mean']:+.3f}R  t={best['oos_t']:+.2f}  n={best['oos_n']}")
    pr = (oos_all < best["oos_mean"]).mean()
    print(f"      -> ranks at the {pr:.0%} percentile of all filters OOS"
          f" (50% = picking at random did just as well)")
    # does IS performance predict OOS performance at all?
    if len(rows) > 10:
        ri = np.argsort(np.argsort(is_all)); ro = np.argsort(np.argsort(oos_all))
        rho = np.corrcoef(ri, ro)[0,1]
        print(f"  IS->OOS rank correlation across all filters: rho = {rho:+.3f}")
    print(f"  OOS mean across all filters {oos_all.mean():+.3f}R |"
          f" share of filters profitable OOS {(oos_all>0).mean():.0%}")
    return best, rows

ALL = all_trades()
sessions = sorted({t["date"] for t in ALL})
print(f"{len(ALL)} trades over {len(sessions)} sessions "
      f"({sessions[0]} to {sessions[-1]})")

# ---- single chronological split -------------------------------------
mid = len(sessions)//2
is_d, oos_d = set(sessions[:mid]), set(sessions[mid:])
run_split([t for t in ALL if t["date"] in is_d],
          [t for t in ALL if t["date"] in oos_d],
          f"SPLIT 50/50  (IS {sessions[0]}..{sessions[mid-1]}, OOS {sessions[mid]}..{sessions[-1]})")

# ---- anchored walk-forward, 3 folds ---------------------------------
print("\n\n########## ANCHORED WALK-FORWARD (expanding window) ##########")
n_folds = 3
step = len(sessions)//(n_folds+1)
for k in range(1, n_folds+1):
    tr = set(sessions[:step*k]); te = set(sessions[step*k:step*(k+1)])
    run_split([t for t in ALL if t["date"] in tr],
              [t for t in ALL if t["date"] in te],
              f"fold {k}: train {step*k} sessions -> test {len(te)} sessions")
