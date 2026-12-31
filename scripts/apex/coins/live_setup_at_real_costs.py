"""The real three-engine BTC/ETH setup, $10k, at different costs. usage: live_setup_at_real_costs.py bardir"""
import sys, os, csv, math, statistics as st
from multiprocessing import Pool
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from simport import run, ms, day
def one(a):
    d, fee, slip, tag = a
    H = {k: [dict(t=int(r[0])*1000, o=float(r[1]), h=float(r[2]), l=float(r[3]), c=float(r[4])) for r in csv.reader(open(f"{d}/{k}USDT.csv")) if int(r[0]) >= 1609459200] for k in ("BTC","ETH")}
    r = run(H, ms("2021-11-10T00:30:00Z"), fee_pct=fee, slip_pct=slip); q = {}
    for t, e in r["curve"]: q[day(t)] = e
    v = [q[k] for k in sorted(q)]; x = [b/a-1 for a, b in zip(v, v[1:])]; pk = dd = 0
    for e in v: pk = max(pk, e); dd = min(dd, e/pk-1)
    return f"{tag:44} CAGR {((v[-1]/1e4)**(365/len(v))-1)*100:+5.1f}%  Sharpe {st.mean(x)/st.pstdev(x)*math.sqrt(365):.2f}  maxDD {dd*100:.1f}%  trades {len(r['trades'])}"
if __name__ == "__main__":
    J = [(.06, 0, "simulator costs"), (.10, 0, "Coinbase fee, perfect fills"), (.10, .10, "Coinbase fee + 0.10% slippage"), (.10, .25, "Coinbase fee + 0.25% slippage")]
    with Pool(2) as p: print("\n".join(p.map(one, [(sys.argv[1], *j) for j in J])))
