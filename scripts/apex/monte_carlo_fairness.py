"""Added AFTER seeing the shuffle result: is it unfairly hard on Apex? usage: monte_carlo_fairness.py DATADIR"""
import os, random, statistics as st, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from multiprocessing import Pool
import monte_carlo as m
def blocks(H, seed, size):
    n=(min(H[a][-1]["t"] for a in H)-m.D0)//m.DAY; b=[list(range(i,min(i+size,n))) for i in range(0,n,size)]; random.Random(seed).shuffle(b); order=[d for x in b for d in x]
    class R(random.Random):
        def shuffle(self,o): o[:]=order
    old=m.random.Random; m.random.Random=lambda s:R(s)
    try: return m.shuffled(H,seed)
    finally: m.random.Random=old
def sc(H,cost):
    r=m.run(H,m.START,**cost); x=m.daily(r); return st.mean(x)/st.pstdev(x)*365**.5, ((max(r["equity"],1)/1e4)**(365.25/len(x))-1)*100, len(r["trades"])
FREE=dict(fee_pct=0,slip_pct=0,carry_yr=0)
H=m.load(sys.argv[1])
def job(a):
    s,size=a; h=H if s<0 else blocks(H,s,size); return size,s,sc(h,FREE),sc(h,m.COST)
if __name__=="__main__":
    N=45
    with Pool(4) as p: R=p.map(job,[(-1,0)]+[(9000+s,z) for z in (1,5) for s in range(N)],chunksize=1)
    print("real  free",[round(x,2) for x in R[0][2]]," with costs",[round(x,2) for x in R[0][3]])
    for z in (1,5):
        for i,n in ((2,"no costs"),(3,"costs   ")):
            q=[r[i] for r in R[1:] if r[0]==z]; v=[x[0] for x in q]; print(f"{z}-day blocks {n}: Sharpe mean {st.mean(v):+.2f} sd {st.stdev(v):.2f} max {max(v):.2f} | return {st.median(x[1] for x in q):+.1f}% | trades {st.median(x[2] for x in q):.0f} | real is {(R[0][i][0]-st.mean(v))/st.stdev(v):.1f} sd above")
