"""Where is this system's Sharpe actually lost? Diagnose before optimising."""
import sys, csv, math, statistics as st
sys.path.insert(0, "/home/user/BoschVision/scripts/apex")
from simport import run, ms, day, SPECS

B="/tmp/claude-0/-home-user-BoschVision/559afb0d-07df-51ed-8406-ebaf94ed0db2/scratchpad/apexfund/bars"
lb=lambda a:[dict(t=int(r[0])*1000,o=float(r[1]),h=float(r[2]),l=float(r[3]),c=float(r[4])) for r in csv.reader(open(f"{B}/{a}_1h.csv"))]
hours={a:lb(a) for a in ("BTC","ETH")}
START="2021-11-10T00:30:00Z"

def curve_rets(r):
    d={}
    for t,e in r["curve"]: d[day(t)]=e
    ks=sorted(d); eq=[d[k] for k in ks]
    return ks[1:], [eq[i]/eq[i-1]-1 for i in range(1,len(eq))]

def sharpe(rets):
    sd=st.pstdev(rets)
    return st.mean(rets)/sd*math.sqrt(365) if sd>0 else float('nan')

def corr(x,y):
    n=min(len(x),len(y)); x,y=x[:n],y[:n]
    mx,my=st.mean(x),st.mean(y); sx,sy=st.pstdev(x),st.pstdev(y)
    if sx==0 or sy==0: return float('nan')
    return sum((a-mx)*(b-my) for a,b in zip(x,y))/(n*sx*sy)

print("="*80); print("1. WHERE DOES THE RISK COME FROM? Per-engine return streams"); print("="*80)
KEYS=["btc_8h_ls","sysa_1h_long","eth_8h_ls"]
streams={}
for k in KEYS:
    r=run(hours, ms(START), keys=[k], weight=100.0)
    ks,rt=curve_rets(r); streams[k]=dict(days=ks, rets=rt, sh=sharpe(rt), eq=r["equity"], n=len(r["trades"]))
    print(f"  {k:14} standalone Sharpe {streams[k]['sh']:.2f}   equity ${r['equity']:>9,.0f}   trades {len(r['trades']):4}")

full=run(hours, ms(START)); fks,frt=curve_rets(full)
print(f"\n  portfolio of all three: Sharpe {sharpe(frt):.2f}   equity ${full['equity']:,.0f}")

print("\n  Correlation of the three daily return streams:")
idx={k:{d:v for d,v in zip(streams[k]['days'],streams[k]['rets'])} for k in KEYS}
common=sorted(set(idx[KEYS[0]])&set(idx[KEYS[1]])&set(idx[KEYS[2]]))
print(f"    {'':16}" + "".join(f"{k:>16}" for k in KEYS))
for a in KEYS:
    row=f"    {a:16}"
    for b in KEYS:
        row+=f"{corr([idx[a][d] for d in common],[idx[b][d] for d in common]):>16.2f}"
    print(row)

avg_sh=st.mean([streams[k]['sh'] for k in KEYS])
avg_corr=st.mean([abs(corr([idx[a][d] for d in common],[idx[b][d] for d in common]))
                  for i,a in enumerate(KEYS) for b in KEYS[i+1:]])
N=len(KEYS)
theo=avg_sh*math.sqrt(N/(1+(N-1)*avg_corr))
print(f"\n    mean standalone Sharpe {avg_sh:.2f}, mean pairwise correlation {avg_corr:.2f}")
print(f"    => diversification ceiling for {N} streams: Sharpe ~{theo:.2f}; actual {sharpe(frt):.2f}")
for n in (4,6,10,20):
    print(f"    at the same correlation, {n:2} such streams would give ~{avg_sh*math.sqrt(n/(1+(n-1)*avg_corr)):.2f}")

print()
print("="*80); print("2. IS THE SHARPE AT A PEAK OR A PLATEAU? (stress grid, Sharpe not just CAGR)"); print("="*80)
def variant(**kw):
    sl=[dict(s) for s in SPECS]
    for s in sl:
        if "lookback_m" in kw: s["lookback"]=max(2,int(round(s["lookback"]*kw["lookback_m"])))
        if "trend_m" in kw: s["trendLen"]=max(2,int(round(s["trendLen"]*kw["trend_m"])))
        if "stop_m" in kw: s["stopAtr"]=s["stopAtr"]*kw["stop_m"]
        if "daily_m" in kw: s["dailyLen"]=max(2,int(round(s["dailyLen"]*kw["daily_m"])))
    r=run(hours, ms(START), spec_list=sl)
    ks,rt=curve_rets(r)
    eq=r["equity"]; yrs=(ms("2026-12-13T00:00:00Z")-ms(START))/(365.25*86_400_000)
    d={}
    for t,e in r["curve"]: d[day(t)]=e
    v=[d[k] for k in sorted(d)]; pk=-1e18; mdd=0
    for e in v: pk=max(pk,e); mdd=min(mdd,e/pk-1)
    return sharpe(rt), (eq/10000)**(1/yrs)-1, mdd, len(r["trades"])

base=variant()
print(f"  {'variant':<22}{'Sharpe':>9}{'CAGR':>10}{'maxDD':>9}{'trades':>8}")
print(f"  {'live settings':<22}{base[0]:>9.2f}{base[1]*100:>+9.1f}%{base[2]*100:>8.1f}%{base[3]:>8}")
for nm,kw in [("lookback x0.67",{"lookback_m":0.67}),("lookback x1.33",{"lookback_m":1.33}),
              ("trend EMA x0.6",{"trend_m":0.6}),("trend EMA x1.6",{"trend_m":1.6}),
              ("stop x0.75",{"stop_m":0.75}),("stop x1.25",{"stop_m":1.25}),("stop x1.5",{"stop_m":1.5}),
              ("daily EMA x0.5",{"daily_m":0.5}),("daily EMA x2",{"daily_m":2.0})]:
    s,c,m,n=variant(**kw)
    print(f"  {nm:<22}{s:>9.2f}{c*100:>+9.1f}%{m*100:>8.1f}%{n:>8}   Sharpe {s-base[0]:+.2f}")
