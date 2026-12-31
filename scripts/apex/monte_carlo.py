"""Monte Carlo on the frozen three-engine Apex setup. usage: monte_carlo.py DATADIR luck | shuffle SEED_FROM SEED_TO OUT.csv | verdict OUT.csv...

DATADIR is the one filled by stop_limit_backtest.py. Everything below was fixed before the first run:
  costs     fee 0.10% a side, 0.10% slippage a fill, 10%/yr funding, $10,000, 2021-11-10 to 2026-11-10
  luck      daily returns of the backtest, resampled in 30-day blocks, 20,000 paths of 1 and 5 years, in three worlds:
            as backtested / real edge as planned (shifted to 15% a year) / no edge (shifted to 0% a year)
            plus: the backtest without its best 5 and best 10 trades
  shuffle   whole days of the test period put in random order (same order for BTC and ETH, so they stay linked). Same start, same end,
            same wild days, but no trends. Score = Sharpe. Run with the live lookback AND with the best of the walk-forward's five
            lookbacks, because we also picked ours.
            p = share of shuffled histories scoring at least as high as the real one.
            Read as: below 1% strong, 1-5% decent, above 5% not distinguishable from luck.
  It cannot see: engines, coins and entry rule chosen with hindsight beyond those five lookbacks.
"""
import csv, os, random, statistics as st, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import simport
from functools import lru_cache
simport.day, simport.ms = lru_cache(None)(simport.day), lru_cache(None)(simport.ms)      # same answers, much faster
from simport import run, ms, day, iso, SPECS
START = ms("2021-11-10T00:30:00Z"); D0 = ms("2021-11-10T00:00:00Z"); DAY = 86_400_000; COST = dict(fee_pct=.10, slip_pct=.10); LOOKS = (1.0, .67, .85, 1.2, 1.5)


def load(d): return {a: [dict(t=int(r[0])*1000, o=float(r[1]), h=float(r[2]), l=float(r[3]), c=float(r[4])) for r in csv.reader(open(f"{d}/{a}_1h.csv"))] for a in ("BTC", "ETH")}


def daily(r):
    q = {}
    for t, e in r["curve"]: q[day(t)] = e
    v = [1e4] + [q[k] for k in sorted(q)]; return [b/a-1 for a, b in zip(v, v[1:])]


def score(H, look=1.0):
    r = run(H, START, spec_list=[dict(s, lookback=round(s["lookback"]*look)) for s in SPECS], **COST); x = daily(r)
    return st.mean(x)/st.pstdev(x)*365**.5, ((max(r["equity"], 1)/1e4)**(365.25/len(x))-1)*100


def shuffled(H, seed):
    n = (min(H[a][-1]["t"] for a in H) - D0)//DAY; order = list(range(n)); random.Random(seed).shuffle(order); out = {}   # whole days only
    for a in H:
        rows = [b for b in H[a] if b["t"] < D0]; prev = rows[-1]["c"]; days = {}; last = prev
        for b in H[a]:
            if b["t"] >= D0: days.setdefault((b["t"]-D0)//DAY, []).append((b["t"] % DAY, *(b[k]/last for k in "ohlc")))
            last = b["c"]
        for slot, d in enumerate(order):
            for off, o, h, l, c in days.get(d, []): rows.append(dict(t=D0+slot*DAY+off, o=prev*o, h=prev*h, l=prev*l, c=prev*c)); prev = rows[-1]["c"]
        out[a] = rows
    return out


def one(a):
    H = load(a[0]); H = H if a[1] < 0 else shuffled(H, a[1]); return [a[1]] + [v for k in LOOKS for v in score(H, k)]


def luck(d):
    import numpy as np
    H = load(d); r = run(H, START, **COST); x = np.array(daily(r)); rng = np.random.default_rng(1); n = len(x)
    def cagr_shift(target):                 # constant added to every day so the average path grows at `target` a year
        lo, hi = -.01, .01
        for _ in range(60):
            m = (lo+hi)/2; lo, hi = (m, hi) if np.log1p(x+m).mean()*365.25 < np.log1p(target) else (lo, m)
        return lo
    def paths(shift, days, N=20_000):
        s = rng.integers(0, n, (N, days//30+1)); i = (s[:, :, None] + np.arange(30)).reshape(N, -1)[:, :days] % n
        eq = np.cumprod(1+x[i]+shift, 1); eq = np.concatenate([np.ones((N, 1)), eq], 1); return eq[:, -1], (eq/np.maximum.accumulate(eq, 1)-1).min(1)
    print(f"backtest: {(np.exp(np.log1p(x).mean()*365.25)-1)*100:+.1f}%/yr, Sharpe {x.mean()/x.std()*365**.5:.2f}, trades {len(r['trades'])}")
    for name, sh in (("as backtested", 0), ("planned, 15%/yr", cagr_shift(.15)), ("no edge, 0%/yr", cagr_shift(0))):
        e1, d1 = paths(sh, 365); e5, d5 = paths(sh, 1826); p = lambda v: f"{v*100:.0f}%"
        print(f"\n{name}\n  one year : middle {e1.mean()*0+np.median(e1)*100-100:+.0f}%  worst 1 in 20 {np.quantile(e1,.05)*100-100:+.0f}%  best 1 in 20 {np.quantile(e1,.95)*100-100:+.0f}%  losing year {p((e1<1).mean())}  drop past -25% {p((d1<-.25).mean())}  past -35% {p((d1<-.35).mean())}"
              f"\n  five year: middle {(np.median(e5)**.2-1)*100:+.0f}%/yr  worst 1 in 20 {(np.quantile(e5,.05)**.2-1)*100:+.0f}%/yr  ends in loss {p((e5<1).mean())}  deepest drop: middle {np.median(d5)*100:.0f}%, 1 in 20 {np.quantile(d5,.05)*100:.0f}%  past -25% {p((d5<-.25).mean())}  past -35% {p((d5<-.35).mean())}")
    print()
    top = sorted(r["trades"], key=lambda t: -t["net"])
    ts = np.array([t for t, _ in r["curve"]]); eqs = np.array([e for _, e in r["curve"]])
    for k in (5, 10):
        share = [t["net"]/eqs[max(np.searchsorted(ts, t["etime"])-1, 0)] for t in top[:k]]     # what each added, as a share of the account then
        print(f"best {k} trades never happen: {((r['equity']/1e4/np.prod(1+np.array(share)))**(365.25/n)-1)*100:+.1f}%/yr")
    print("the same trades entered one signal later instead (blocked at the first entry; the signal is still there at the next bar):")
    for k in (5, 10):
        gone = {(t["engine"][:3] == "eth", t["etime"]) for t in top[:k]}; q = run(H, START, entry_filter=lambda a, s, t: ((a == "ETH"), t) not in gone, **COST); y = daily(q); late = [min((t["etime"]-e for t in q["trades"] if (t["engine"][:3] == "eth") == a and t["etime"] > e), default=0)/3.6e6 for a, e in gone]
        print(f"  best {k}: {((q['equity']/1e4)**(365.25/len(y))-1)*100:+.1f}%/yr, next entry {st.median(late):.0f} h later (longest {max(late):.0f} h)")


if __name__ == "__main__":
    if sys.argv[2] == "luck": luck(sys.argv[1])
    elif sys.argv[2] == "shuffle":
        with open(sys.argv[5], "a") as f:
            for s in range(int(sys.argv[3]), int(sys.argv[4])): f.write(",".join(map(str, one((sys.argv[1], s)))) + "\n"); f.flush()
    else:
        R = [list(map(float, l)) for p in sys.argv[3:] for l in csv.reader(open(p))]; real = next(r for r in R if r[0] < 0); F = [r for r in R if r[0] >= 0]; assert len({r[0] for r in F}) == len(F)
        q = lambda v, p: sorted(v)[int(p*len(v))]
        for name, g in (("live lookback", lambda r: r[1]), ("best of five lookbacks", lambda r: max(r[1::2]))):
            v = [g(r) for r in F]; print(f"{name}: real {g(real):.2f} | {len(v)} shuffled: middle {st.median(v):.2f}, best 1 in 20 {q(v,.95):.2f}, max {max(v):.2f} | as good or better: {sum(z >= g(real) for z in v)} -> p = {(1+sum(z >= g(real) for z in v))/(1+len(v)):.3f}")
        c = [r[2] for r in F]; print(f"return a year, live lookback: real {real[2]:+.1f}% | shuffled middle {st.median(c):+.1f}%, best 1 in 20 {q(c,.95):+.1f}%, losing {sum(z<0 for z in c)/len(c):.0%}")
