"""The legitimate Sharpe levers: costs (mechanical) and sizing (is it even a lever?)."""
import sys, csv, math, statistics as st
sys.path.insert(0, "/home/user/BoschVision/scripts/apex")
from simport import run, ms, day
B="/tmp/claude-0/-home-user-BoschVision/559afb0d-07df-51ed-8406-ebaf94ed0db2/scratchpad/apexfund/bars"
lb=lambda a:[dict(t=int(r[0])*1000,o=float(r[1]),h=float(r[2]),l=float(r[3]),c=float(r[4])) for r in csv.reader(open(f"{B}/{a}_1h.csv"))]
hours={a:lb(a) for a in ("BTC","ETH")}
START="2021-11-10T00:30:00Z"
YRS=(ms("2026-12-13T00:00:00Z")-ms(START))/(365.25*86_400_000)

def stats(**kw):
    r=run(hours, ms(START), **kw)
    d={}
    for t,e in r["curve"]: d[day(t)]=e
    ks=sorted(d); eq=[d[k] for k in ks]
    rt=[eq[i]/eq[i-1]-1 for i in range(1,len(eq))]
    sd=st.pstdev(rt); sh=st.mean(rt)/sd*math.sqrt(365) if sd>0 else float('nan')
    pk=-1e18; mdd=0
    for e in eq: pk=max(pk,e); mdd=min(mdd,e/pk-1)
    return sh,(r["equity"]/10000)**(1/YRS)-1,mdd,r["equity"],sd*math.sqrt(365)

print("="*84)
print("3. COSTS — the only lever that is arithmetic rather than prediction")
print("="*84)
print("   modelled: 0.06%/side of notional + flat 10%/yr carry.")
print("   measured (apex-kraken-us-perps-2026-11-11.md): Kraken $0.0113/contract/side,")
print("   which on a 0.01 BTC contract near $50k is about 0.002% of notional.\n")
print(f"  {'fee %/side':>11}{'carry %/yr':>12}{'Sharpe':>9}{'CAGR':>10}{'maxDD':>9}{'equity':>12}")
base=None
for fee,carry,lab in [(0.06,10.0,"as modelled"),(0.06,6.4,"real avg funding, unsigned"),
                      (0.03,10.0,""),(0.01,10.0,""),(0.005,10.0,"~Kraken fee, carry unchanged"),
                      (0.005,6.4,"~Kraken fee + real avg funding"),(0.005,0.0,"~Kraken fee, carry netted to ~0")]:
    s,c,m,e,v=stats(fee_pct=fee,carry_yr=carry)
    if base is None: base=s
    print(f"  {fee:>11.3f}{carry:>12.1f}{s:>9.2f}{c*100:>+9.1f}%{m*100:>8.1f}%{e:>12,.0f}   {lab}")
print(f"\n  Sharpe gain from costs alone: {stats(fee_pct=0.005,carry_yr=0.0)[0]-base:+.2f}  (no change to any rule)")

print()
print("="*84)
print("4. SIZING — is taking more or less risk a Sharpe lever? (it should not be)")
print("="*84)
print(f"  {'risk %/trade':>13}{'cap x':>7}{'Sharpe':>9}{'CAGR':>10}{'maxDD':>9}{'ann vol':>10}")
for risk,cap in [(1.0,3.0),(2.0,3.0),(3.0,3.0),(4.0,3.0),(2.0,2.0),(2.0,5.0),(2.0,10.0)]:
    s,c,m,e,v=stats(risk=risk,cap=cap)
    print(f"  {risk:>13.1f}{cap:>7.1f}{s:>9.2f}{c*100:>+9.1f}%{m*100:>8.1f}%{v*100:>9.1f}%")
