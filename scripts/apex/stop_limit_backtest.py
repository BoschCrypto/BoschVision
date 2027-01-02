"""What do stop-LIMIT orders and the engine's one-minute rescue cost? Five years, frozen rules, Coinbase one-minute prices.

usage: stop_limit_backtest.py DATADIR      (downloads into DATADIR once, then reads from there)

Assumptions, fixed before the first run:
  exact        the old backtest: every stop fills at its trigger
  normal       fills at the trigger, or at the minute's open if that is already past it, 0.05% worse
  pessimistic  fills at the WORST price of the minute in which the trigger was touched
Stop-limit, both cases: if that price is past the limit the stop is stuck and the engine closes at market one minute later
(normal: next minute's open 0.05% worse; pessimistic: the worst price of the next minute).
Not modelled: the engine's computer being off, and futures trading at a different price than spot in a crash.
"""
import csv, json, math, os, statistics as st, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from simport import run, ms, day, iso
D = sys.argv[1]; T0, T1 = 1609459200, ms("2026-11-10T16:00:00Z")//1000; START = ms("2021-11-10T00:30:00Z"); SLIP = .0005


def candles(a, gran, t0, t1):
    """[t0, t1) -> {start: (o, h, l, c)}"""
    url = f"https://api.coinbase.com/api/v3/brokerage/market/products/{a}-USD/candles?granularity={gran}&start={t0}&end={t1-1}&limit=350"
    for k in range(6):
        try: rows = json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "research-client", "Cache-Control": "no-cache"}), timeout=20))["candles"]; break
        except Exception:
            if k == 5: raise
            time.sleep(1 + k)
    return {int(r["start"]): tuple(float(r[x]) for x in ("open", "high", "low", "close")) for r in rows if t0 <= int(r["start"]) < t1}


def hourly(a):
    f = f"{D}/{a}_1h.csv"
    if not os.path.exists(f):
        with ThreadPoolExecutor(5) as ex: parts = list(ex.map(lambda t: candles(a, "ONE_HOUR", t, min(t+300*3600, T1)), range(T0, T1, 300*3600)))
        rows = sorted((t, *v) for p in parts for t, v in p.items())
        with open(f, "w", newline="") as o: csv.writer(o).writerows(rows)
    return [dict(t=int(r[0])*1000, o=float(r[1]), h=float(r[2]), l=float(r[3]), c=float(r[4])) for r in csv.reader(open(f))]


H = {a: hourly(a) for a in ("BTC", "ETH")}
_f = f"{D}/minutes.json"; M = json.load(open(_f)) if os.path.exists(_f) else {}


def minutes(a, t):
    k = f"{a}:{t}"
    if k not in M: M[k] = sorted((x, *v) for x, v in candles(a, "ONE_MINUTE", t, t+3900).items())
    return M[k]


def model(kind, width, log):
    """width None = a stop that always fills"""
    def fill(a, side, stop, hour):
        m = minutes(a, hour["t"]//1000); i = next((i for i, b in enumerate(m) if (b[3] <= stop if side == 1 else b[2] >= stop)), None)
        if i is None: log.append((None, a, hour["t"], 0)); return stop                  # hourly and minute data disagree
        worse = min if side == 1 else max; bad = lambda b: b[3] if side == 1 else b[2]
        px = bad(m[i]) if kind == "pessimistic" else worse(stop, m[i][1])*(1 - side*SLIP)
        stuck = width is not None and (stop*(1 - side*width) - px)*side > 0
        if stuck: n = m[min(i+1, len(m)-1)]; px = bad(n) if kind == "pessimistic" else n[1]*(1 - side*SLIP)
        log.append((stuck, a, hour["t"], (stop/px - 1)*side*100)); return px
    return fill


def line(tag, r, log):
    q = {}
    for t, e in r["curve"]: q[day(t)] = e
    v = [q[k] for k in sorted(q)]; x = [b/a-1 for a, b in zip(v, v[1:])]; pk = dd = 0
    for e in v: pk = max(pk, e); dd = min(dd, e/pk-1)
    past = [l[3] for l in log if l[0] is not None]
    print(f"{tag:38} {((v[-1]/1e4)**(365.25/len(v))-1)*100:+5.1f}%/yr  Sharpe {st.mean(x)/st.pstdev(x)*365**.5:.2f}  worst drop {dd*100:.1f}%"
          + (f"  past the trigger: average {st.mean(past):.2f}%, worst {max(past):.2f}%  stuck {sum(bool(l[0]) for l in log)}" if past else ""))


stops = {(t["engine"][:3] == "eth" and "ETH" or "BTC", t["xtime"]//1000) for t in run(H, START)["trades"] if t["reason"] == "stop"}
with ThreadPoolExecutor(5) as ex: list(ex.map(lambda k: minutes(*k), sorted(stops)))
json.dump(M, open(_f, "w"))
print({a: (len(H[a]), iso(H[a][0]["t"]), iso(H[a][-1]["t"])) for a in H}, "stops:", len(stops), "minutes loaded:", {len(M[f"{a}:{t}"]) for a, t in stops} and min(len(M[f"{a}:{t}"]) for a, t in stops), "at least")
for name, c in (("simulator costs (0.06%)", dict(fee_pct=.06)), ("Coinbase fee 0.10%, slippage 0.10%", dict(fee_pct=.10, slip_pct=.10))):
    print(f"\n== {name}"); r = run(H, START, **c); line("exact (old backtest)", r, [])
    for kind in ("normal", "pessimistic"):
        for w in (None, .05, .03, .015):
            log = []; r = run(H, START, stop_fill=model(kind, w, log), **c); line(f"{kind}, " + ("always fills" if w is None else f"limit {w:.1%}"), r, log)
            if c["fee_pct"] == .06 and w == .05:
                print("      no minute found:", sum(l[0] is None for l in log), "| worst five:", [(l[1], iso(l[2]), f"{l[3]:.2f}%") for l in sorted((l for l in log if l[0] is not None), key=lambda l: -l[3])[:5]])

# What history did not contain: the wildest minute since 2021 (Binance: BTC 8.8%, ETH 12.4%) landing exactly on a stop.
print("\n== if the wildest minute had landed on a stop: extra loss, share of the account")
r = run(H, START, fee_pct=.10, slip_pct=.10); eq = dict(r["curve"]); ts = sorted(eq); size = dict(BTC=[], ETH=[])
for t in r["trades"]:
    a = "ETH" if t["engine"].startswith("eth") else "BTC"; before = max((x for x in ts[:1] + [t["etime"] - 3_600_000] if x in eq), default=ts[0])
    size[a].append(t["contracts"] * dict(BTC=.01, ETH=.1)[a] * t["entry"] / eq[before] * 100)
for a, jump in (("BTC", .088), ("ETH", .124)):
    v = sorted(size[a]); print(f"{a}: one position is typically {st.median(v):.0f}% of the account, largest {v[-1]:.0f}%  ->  {st.median(v)*jump:.1f}% typical, {v[-1]*jump:.1f}% largest")
print(f"all engines together, largest exposure: {r['max_gross']*100:.0f}% of the account")
