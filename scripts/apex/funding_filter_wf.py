"""Would a funding filter raise the Sharpe ratio? Fitted in-sample, then walk-forwarded.

Two candidate rules:
  A (the playbook's Rule 1, "crowding"): don't take the crowded side.
       block a SHORT when funding < -T ; block a LONG when funding > +T
  B (what the in-sample quintiles suggested): don't trade when funding is rich.
       block ANY entry when funding > T
"""
import sys, csv, math, statistics as st
sys.path.insert(0, "/home/user/BoschVision/scripts/apex")
from simport import run, ms, day

BARS = "/tmp/claude-0/-home-user-BoschVision/559afb0d-07df-51ed-8406-ebaf94ed0db2/scratchpad/apexfund/bars"
FUND = "/tmp/claude-0/-home-user-BoschVision/559afb0d-07df-51ed-8406-ebaf94ed0db2/scratchpad/apexfund/funding"

def loadbars(a):
    return [dict(t=int(r[0])*1000, o=float(r[1]), h=float(r[2]), l=float(r[3]), c=float(r[4]))
            for r in csv.reader(open(f"{BARS}/{a}_1h.csv"))]
def loadfund(a):
    out = []
    for r in csv.DictReader(open(f"{FUND}/{a}_funding.csv")):
        ivl = int(r["interval_h"]) or 8
        out.append((int(r["ts"])*1000, float(r["rate"])*(24/ivl)*365*100))
    out.sort(); return out

hours = {a: loadbars(a) for a in ("BTC","ETH")}
FD = {a: loadfund(a) for a in ("BTC","ETH")}

def fund_at(a, t):
    s = FD[a]; lo, hi = 0, len(s)-1; best = None
    while lo <= hi:
        mid = (lo+hi)//2
        if s[mid][0] <= t: best = s[mid][1]; lo = mid+1
        else: hi = mid-1
    return best

def mk_filter(rule, T):
    if T is None: return None
    def f(asset, side, t):
        v = fund_at(asset, t)
        if v is None: return True
        if rule == "A":
            if side == -1 and v < -T: return False
            if side == 1 and v > T: return False
        else:
            if v > T: return False
        return True
    return f

def stats(hours, start, end, rule=None, T=None):
    sub = {a: [h for h in hours[a] if h["t"] <= ms(end)] for a in hours}
    r = run(sub, ms(start), entry_filter=mk_filter(rule, T))
    eqd = {}
    for t, e in r["curve"]: eqd[day(t)] = e
    ks = sorted(eqd); eq = [eqd[k] for k in ks]
    rets = [eq[i]/eq[i-1]-1 for i in range(1, len(eq))]
    sd = st.pstdev(rets)
    sharpe = st.mean(rets)/sd*math.sqrt(365) if sd > 0 else float('nan')
    yrs = max(1e-9, (ms(ks[-1]+"T00:00:00Z") - ms(ks[0]+"T00:00:00Z"))/(365.25*86_400_000))
    cagr = (eq[-1]/eq[0])**(1/yrs)-1
    peak = -1e18; mdd = 0
    for e in eq:
        peak = max(peak, e); mdd = min(mdd, e/peak-1)
    return dict(sharpe=sharpe, cagr=cagr, mdd=mdd, n=len(r["trades"]), eq=eq[-1]/eq[0])

GRID = [5, 8, 10, 12, 15, 20, 30, 50]
FULL = ("2021-11-10T00:30:00Z", "2026-11-10T00:00:00Z")

print("="*86)
print("IN-SAMPLE: fit the threshold on the whole five years (this is the overfitting trap)")
print("="*86)
base = stats(hours, *FULL)
print(f"  no filter          Sharpe {base['sharpe']:.2f}  CAGR {base['cagr']*100:+.1f}%  maxDD {base['mdd']*100:.1f}%  trades {base['n']}")
best = {}
for rule in ("A","B"):
    rows = []
    for T in GRID:
        s = stats(hours, *FULL, rule=rule, T=T)
        rows.append((T, s))
    rows.sort(key=lambda r: -r[1]["sharpe"])
    best[rule] = rows[0][0]
    print(f"  rule {rule}: best in-sample T={rows[0][0]}  Sharpe {rows[0][1]['sharpe']:.2f} "
          f"(vs {base['sharpe']:.2f})  CAGR {rows[0][1]['cagr']*100:+.1f}%  trades {rows[0][1]['n']}")
    for T, s in sorted(rows, key=lambda r: r[0]):
        print(f"      T={T:>3}  Sharpe {s['sharpe']:.2f}  CAGR {s['cagr']*100:+6.1f}%  maxDD {s['mdd']*100:6.1f}%  trades {s['n']:4}")

FOLDS = [("2021-11-10T00:30:00Z","2023-11-10T00:00:00Z","2024-11-10T00:00:00Z"),
         ("2021-11-10T00:30:00Z","2024-11-10T00:00:00Z","2025-11-10T00:00:00Z"),
         ("2021-11-10T00:30:00Z","2025-11-10T00:00:00Z","2026-11-10T00:00:00Z")]

print()
print("="*86)
print("WALK-FORWARD: fit T on the training years only, freeze it, run the next year")
print("="*86)
for rule in ("A","B"):
    print(f"\n  RULE {rule}")
    print(f"    {'test year':<26}{'T fitted':>9}{'OOS Sharpe':>12}{'no filter':>11}{'delta':>8}{'OOS CAGR':>11}{'no filter':>11}")
    deltas = []
    for tr_start, split, test_end in FOLDS:
        scored = []
        for T in GRID:
            s = stats(hours, tr_start, split, rule=rule, T=T)
            scored.append((s["sharpe"], T))
        scored.sort(reverse=True)
        Tf = scored[0][1]
        oos  = stats(hours, split, test_end, rule=rule, T=Tf)
        oos0 = stats(hours, split, test_end)
        deltas.append(oos["sharpe"] - oos0["sharpe"])
        print(f"    {split[:10]}->{test_end[:10]:<15}{Tf:>9}{oos['sharpe']:>12.2f}{oos0['sharpe']:>11.2f}"
              f"{oos['sharpe']-oos0['sharpe']:>+8.2f}{oos['cagr']*100:>+10.1f}%{oos0['cagr']*100:>+10.1f}%")
    print(f"    mean out-of-sample Sharpe change: {st.mean(deltas):+.2f}"
          f"   ({sum(1 for d in deltas if d > 0)} of {len(deltas)} folds improved)")
