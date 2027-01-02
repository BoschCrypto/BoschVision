"""The pre-registered unseen-coins test. usage: run_coins.py universe.json bardir"""
import sys, os, json, math, csv, statistics as st
from multiprocessing import Pool
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
from simport import run, ms, day
UNI, BARS = json.load(open(sys.argv[1]))["coins"], sys.argv[2]
START, END = "2021-11-10T00:30:00Z", "2026-12-01T00:00:00Z"
HARSH, SIM = dict(fee_pct=0.10, slip_pct=0.10), dict(fee_pct=0.06, slip_pct=0.0)

def bars(sym, end, begin=None):
    out = []
    for r in csv.reader(open(f"{BARS}/{sym}.csv")):
        t = int(r[0])*1000
        if t >= ms(end): break
        if begin and t < ms(begin): continue
        if out and t - out[-1]["t"] > 7*86_400_000: break      # dead coin / reused ticker
        out.append(dict(t=t, o=float(r[1]), h=float(r[2]), l=float(r[3]), c=float(r[4])))
    return out
def specs(sym, px):
    cs = 0.10/px                                               # ~10-cent contracts: rounding is irrelevant
    return [dict(key="8h", asset=sym, barHours=8, lookback=90, trendLen=50, dailyLen=20, stopAtr=2, shorts=True, cs=cs),
            dict(key="1h", asset=sym, barHours=1, lookback=48, trendLen=400, dailyLen=50, stopAtr=3, shorts=False, cs=cs)]
def one(job):
    sym, start, end, keys, weight, cost, begin = job
    h = bars(sym, end, begin); px = next(b["c"] for b in h if b["t"] >= ms(start))
    r = run({sym: h}, ms(start), weight=weight, keys=keys, spec_list=specs(sym, px), **cost)
    d = {}
    for t, e in r["curve"]: d[day(t)] = e
    ks = sorted(d); prev = 10_000.0; rets = {}
    for k in ks: rets[k] = d[k]/prev - 1; prev = d[k]
    hd = {}
    for b in h:
        if b["t"] >= ms(start): hd[day(b["t"])] = b["c"]
    hold = {}; p = px
    for k in sorted(hd): hold[k] = hd[k]/p - 1; p = hd[k]
    tr = r["trades"]
    return dict(sym=sym, rets=rets, hold=hold, tot=d[ks[-1]]/10_000-1, holdtot=hd[max(hd)]/px-1, last=ks[-1], n=len(tr),
                wins=sum(t["net"] > 0 for t in tr), L=sum(t["net"] for t in tr if t["side"] == 1), S=sum(t["net"] for t in tr if t["side"] == -1),
                net=sorted((t["net"] for t in tr), reverse=True))
def port(res, key="rets"):
    days = sorted({k for r in res for k in r[key]}); return days, [sum(r[key].get(k, 0.0) for r in res)/len(res) for k in days]
def stats(x):
    sd = st.pstdev(x); eq = pk = 1.0; dd = 0.0
    for v in x: eq *= 1+v; pk = max(pk, eq); dd = min(dd, eq/pk-1)
    return dict(sh=st.mean(x)/sd*math.sqrt(365) if sd else 0.0, cagr=eq**(365/len(x))-1, dd=dd)
def boot5(days, x, n=10_000):
    import random; rnd = random.Random(7); m = {}
    for d, v in zip(days, x): m.setdefault(d[:7], []).append(v)
    b = [(sum(v), len(v)) for v in m.values()]; o = []
    for _ in range(n):
        s = [b[rnd.randrange(len(b))] for _ in b]; o.append(sum(a for a, _ in s)/sum(c for _, c in s))
    o.sort(); return o[n//20], sum(v > 0 for v in o)/n
def line(tag, res):
    d, x = port(res); s = stats(x); pos = sum(r["tot"] > 0 for r in res)
    print(f"{tag:44} Sharpe {s['sh']:+.2f}  CAGR {s['cagr']*100:+6.1f}%  maxDD {s['dd']*100:6.1f}%  positive {pos}/{len(res)}  trades {sum(r['n'] for r in res)}"); return s

if __name__ == "__main__":
    J = lambda syms, keys=None, w=50.0, c=HARSH, s=START, e=END, b=None: [(q, s, e, keys, w, c, b) for q in syms]
    old = dict(s="2018-03-01T00:30:00Z", e="2021-07-01T00:00:00Z")
    sets = [("PRIMARY", J(UNI)), ("8h", J(UNI, ["8h"], 100.0)), ("1h", J(UNI, ["1h"], 100.0)), ("sim costs", J(UNI, c=SIM)),
            ("BTC+ETH", J(["BTCUSDT","ETHUSDT"])), ("BTC+ETH 2018-21", J(["BTCUSDT","ETHUSDT"], **old))]
    flat = [j for _, js in sets for j in js]
    with Pool() as p: done = p.map(one, flat, chunksize=1)
    R, i = {}, 0
    for t, js in sets: R[t] = done[i:i+len(js)]; i += len(js)
    P = R["PRIMARY"]; days, x = port(P); s = stats(x); lo, pp = boot5(days, x); pos = sum(r["tot"] > 0 for r in P)
    print("coin          system    hold   trades  win%    longs $   shorts $   last day")
    for r in sorted(P, key=lambda r: -r["tot"]):
        print(f"{r['sym'][:-4]:8} {r['tot']*100:+10.1f}% {r['holdtot']*100:+7.1f}% {r['n']:6} {100*r['wins']/max(1,r['n']):5.0f} {r['L']:+10,.0f} {r['S']:+10,.0f}   {r['last']}")
    v = "PASS" if s["sh"] >= .6 and pos >= 18 and lo > 0 else "FAIL" if s["sh"] <= .2 or pos < 15 else "INCONCLUSIVE"
    print(f"\nPRIMARY  Sharpe {s['sh']:.3f} | positive coins {pos}/30 | bootstrap 5th pct {lo*365*100:+.1f}%/yr, share above zero {pp:.3f} | CAGR {s['cagr']*100:+.1f}% | maxDD {s['dd']*100:.1f}%\nVERDICT: {v}\n")
    line("primary", P); line("8h engine alone", R["8h"]); line("1h engine alone", R["1h"]); line("simulator costs (0.06%, no slippage)", R["sim costs"])
    line("without LUNA", [r for r in P if r["sym"] != "LUNAUSDT"]); line("BTC+ETH, same window, same costs", R["BTC+ETH"]); line("BTC+ETH, Mar 2018 - Jun 2021", R["BTC+ETH 2018-21"])
    _, h = port(P, "hold"); hs = stats(h); print(f"{'equal-weight buy and hold':44} Sharpe {hs['sh']:+.2f}  CAGR {hs['cagr']*100:+6.1f}%  maxDD {hs['dd']*100:6.1f}%")
    mx, mh = st.mean(x), st.mean(h); beta = sum((a-mx)*(b-mh) for a, b in zip(x, h))/sum((b-mh)**2 for b in h)
    res = [a-beta*b for a, b in zip(x, h)]; al = st.mean(res); print(f"beta to the basket {beta:+.3f}, alpha {al*365*100:+.1f}%/yr, t = {al/(st.stdev(res)/math.sqrt(len(res))):.2f}")
    print("by year:", "  ".join(f"{y} {(math.prod(1+v for d, v in zip(days, x) if d[:4] == y)-1)*100:+.1f}%" for y in sorted({d[:4] for d in days})))
    print(f"longs ${sum(r['L'] for r in P):+,.0f}   shorts ${sum(r['S'] for r in P):+,.0f}   (closed trades, $10k per coin)")
