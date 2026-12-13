"""Does a trailing stop raise the Sharpe ratio? Fitted in-sample, then walk-forwarded.

trail_atr = K: the stop ratchets to (extreme since entry -/+ K * ATR-at-entry),
tightening only. The initial stop is untouched, so a very large K reproduces the
frozen system exactly (verified to the cent).
"""
import sys, csv, math, statistics as st
sys.path.insert(0, "/home/user/BoschVision/scripts/apex")
from simport import run, ms, day
B="/tmp/claude-0/-home-user-BoschVision/559afb0d-07df-51ed-8406-ebaf94ed0db2/scratchpad/apexfund/bars"
lb=lambda a:[dict(t=int(r[0])*1000,o=float(r[1]),h=float(r[2]),l=float(r[3]),c=float(r[4])) for r in csv.reader(open(f"{B}/{a}_1h.csv"))]
hours={a:lb(a) for a in ("BTC","ETH")}
NO_TRAIL = 1e9
GRID=[0.5,1.0,1.5,2.0,2.5,3.0,4.0,6.0]

def stats(start, end, K):
    sub={a:[h for h in hours[a] if h["t"]<=ms(end)] for a in hours}
    r=run(sub, ms(start), trail_atr=K)
    d={}
    for t,e in r["curve"]: d[day(t)]=e
    ks=sorted(d); eq=[d[k] for k in ks]
    rt=[eq[i]/eq[i-1]-1 for i in range(1,len(eq))]
    sd=st.pstdev(rt); sh=st.mean(rt)/sd*math.sqrt(365) if sd>0 else float('nan')
    yrs=max(1e-9,(ms(ks[-1]+"T00:00:00Z")-ms(ks[0]+"T00:00:00Z"))/(365.25*86_400_000))
    pk=-1e18; mdd=0
    for e in eq: pk=max(pk,e); mdd=min(mdd,e/pk-1)
    tr=r["trades"]; w=[t for t in tr if t["net"]>0]
    gp=sum(t["net"] for t in w); gl=-sum(t["net"] for t in tr if t["net"]<=0)
    top10=sum(t["net"] for t in sorted(tr,key=lambda t:-t["net"])[:10])
    return dict(sh=sh, cagr=(eq[-1]/eq[0])**(1/yrs)-1, mdd=mdd, n=len(tr),
                win=len(w)/len(tr)*100 if tr else 0, pf=gp/gl if gl>0 else float('inf'),
                avgw=gp/len(w) if w else 0, top10=top10, eq=eq[-1]/eq[0],
                stopped=sum(1 for t in tr if t["reason"]=="stop")/len(tr)*100 if tr else 0)

FULL=("2021-11-10T00:30:00Z","2026-11-10T00:00:00Z")
print("="*94)
print("IN-SAMPLE over the whole five years (the overfitting view)")
print("="*94)
b=stats(*FULL, NO_TRAIL)
print(f"  {'trail':<12}{'Sharpe':>8}{'CAGR':>9}{'maxDD':>8}{'trades':>8}{'win%':>7}{'PF':>7}{'avg win':>10}{'top10 $':>11}{'stopped%':>10}")
print(f"  {'none (live)':<12}{b['sh']:>8.2f}{b['cagr']*100:>+8.1f}%{b['mdd']*100:>7.1f}%{b['n']:>8}{b['win']:>6.0f}%{b['pf']:>7.2f}{b['avgw']:>+10,.0f}{b['top10']:>+11,.0f}{b['stopped']:>9.0f}%")
rows=[]
for K in GRID:
    s=stats(*FULL, K); rows.append((K,s))
    print(f"  {('K='+str(K)+' ATR'):<12}{s['sh']:>8.2f}{s['cagr']*100:>+8.1f}%{s['mdd']*100:>7.1f}%{s['n']:>8}{s['win']:>6.0f}%{s['pf']:>7.2f}{s['avgw']:>+10,.0f}{s['top10']:>+11,.0f}{s['stopped']:>9.0f}%")
best=max(rows,key=lambda r:r[1]['sh'])
print(f"\n  best in-sample: K={best[0]}  Sharpe {best[1]['sh']:.2f} vs {b['sh']:.2f} frozen  ({best[1]['sh']-b['sh']:+.2f})")

FOLDS=[("2021-11-10T00:30:00Z","2023-11-10T00:00:00Z","2024-11-10T00:00:00Z"),
       ("2021-11-10T00:30:00Z","2024-11-10T00:00:00Z","2025-11-10T00:00:00Z"),
       ("2021-11-10T00:30:00Z","2025-11-10T00:00:00Z","2026-11-10T00:00:00Z")]
print()
print("="*94)
print("ANCHORED WALK-FORWARD: fit K on the training years only, freeze it, run the next year")
print("="*94)
print(f"    {'test year':<26}{'K fitted':>9}{'OOS Sharpe':>12}{'frozen':>9}{'delta':>8}{'OOS CAGR':>11}{'frozen':>10}{'OOS maxDD':>11}")
deltas=[]; cds=[]
for tr_s, split, te in FOLDS:
    scored=sorted(((stats(tr_s,split,K)['sh'],K) for K in GRID), reverse=True)
    Kf=scored[0][1]
    oos=stats(split,te,Kf); oos0=stats(split,te,NO_TRAIL)
    deltas.append(oos['sh']-oos0['sh']); cds.append(oos['cagr']-oos0['cagr'])
    print(f"    {split[:10]}->{te[:10]:<15}{Kf:>9}{oos['sh']:>12.2f}{oos0['sh']:>9.2f}{oos['sh']-oos0['sh']:>+8.2f}"
          f"{oos['cagr']*100:>+10.1f}%{oos0['cagr']*100:>+9.1f}%{oos['mdd']*100:>10.1f}%")
m=st.mean(deltas); sd=st.stdev(deltas) if len(deltas)>1 else 0
tstat=m/(sd/math.sqrt(len(deltas))) if sd>0 else float('nan')
print(f"\n    mean OOS Sharpe change {m:+.2f}  (t={tstat:+.2f}, {sum(1 for d in deltas if d>0)} of {len(deltas)} folds improved)")
print(f"    mean OOS CAGR change   {st.mean(cds)*100:+.1f} percentage points")
