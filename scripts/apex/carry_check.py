"""The sim charges a flat 10%/yr carry on EVERY position, both sides.
Real funding is paid by longs and RECEIVED by shorts when it is positive.
How wrong is that, and which way?"""
import sys, csv, math, statistics as st
sys.path.insert(0, "/home/user/BoschVision/scripts/apex")
from simport import run, ms, day, SPECS

BARS="/tmp/claude-0/-home-user-BoschVision/559afb0d-07df-51ed-8406-ebaf94ed0db2/scratchpad/apexfund/bars"
FUND="/tmp/claude-0/-home-user-BoschVision/559afb0d-07df-51ed-8406-ebaf94ed0db2/scratchpad/apexfund/funding"
H=3_600_000
loadbars=lambda a:[dict(t=int(r[0])*1000,o=float(r[1]),h=float(r[2]),l=float(r[3]),c=float(r[4])) for r in csv.reader(open(f"{BARS}/{a}_1h.csv"))]
def loadfund(a):
    o=[]
    for r in csv.DictReader(open(f"{FUND}/{a}_funding.csv")):
        iv=int(r["interval_h"]) or 8
        o.append((int(r["ts"])*1000, float(r["rate"])*(24/iv)*365*100))
    o.sort(); return o
hours={a:loadbars(a) for a in ("BTC","ETH")}
FD={a:loadfund(a) for a in ("BTC","ETH")}
CS={"btc_8h_ls":0.01,"sysa_1h_long":0.01,"eth_8h_ls":0.1}
AS={"btc_8h_ls":"BTC","sysa_1h_long":"BTC","eth_8h_ls":"ETH"}

for a in ("BTC","ETH"):
    v=[r for _,r in FD[a]]
    v5=[r for t,r in FD[a] if t>=ms("2021-11-10T00:00:00Z")]
    print(f"{a} funding over 5y: mean {st.mean(v5):+.1f}%/yr  median {st.median(v5):+.1f}%  "
          f"share positive {sum(1 for x in v5 if x>0)/len(v5)*100:.0f}%  min {min(v5):+.0f}  max {max(v5):+.0f}")

def fmean(a,t0,t1):
    v=[r for ts,r in FD[a] if t0<=ts<=t1]
    return st.mean(v) if v else 0.0

r=run(hours, ms("2021-11-10T00:30:00Z"))
tot_model=0.0; tot_real=0.0; by_side={1:[0.0,0.0,0],-1:[0.0,0.0,0]}
for t in r["trades"]:
    a=AS[t["engine"]]; q=t["contracts"]*CS[t["engine"]]
    hrs=max(0,(t["xtime"]-t["etime"])/H); notional=q*t["entry"]
    model = notional*(10.0/100/8760)*hrs                  # what the sim charged
    f = fmean(a,t["etime"],t["xtime"])
    real  = notional*(f/100/8760)*hrs*t["side"]           # +ve = the position PAYS
    tot_model+=model; tot_real+=real
    s=by_side[t["side"]]; s[0]+=model; s[1]+=real; s[2]+=1

print(f"\nover the 332 backtest trades:")
print(f"  carry the sim charged (flat 10%/yr, both sides) : ${tot_model:>9,.0f}")
print(f"  carry real funding would have charged (signed)  : ${tot_real:>9,.0f}")
print(f"  the sim over-charges by                          : ${tot_model-tot_real:>9,.0f}")
for side,nm in [(1,"longs "),(-1,"shorts")]:
    m,rl,n=by_side[side]
    print(f"    {nm} n={n:4}  sim charged ${m:>8,.0f}   real would be ${rl:>+8,.0f}   difference ${m-rl:>+8,.0f}")
print(f"\n  final equity as modelled: ${r['equity']:,.0f}")
print(f"  adding back the over-charge: ${r['equity']+(tot_model-tot_real):,.0f}  "
      f"({(tot_model-tot_real)/r['equity']*100:+.1f}% of final equity)")
