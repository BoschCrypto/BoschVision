"""Does funding rate predict Apex strategy returns, and would a funding filter raise Sharpe?

Rule 1 in the project playbook: funding beyond +/-20%/yr means that side is crowded.
It has always been "a candidate under test, not active". This tests it.
"""
import sys, csv, math, statistics as st
sys.path.insert(0, "/home/user/BoschVision/scripts/apex")
from simport import run, ms, day, iso

BARS = "/tmp/claude-0/-home-user-BoschVision/559afb0d-07df-51ed-8406-ebaf94ed0db2/scratchpad/apexfund/bars"
FUND = "/tmp/claude-0/-home-user-BoschVision/559afb0d-07df-51ed-8406-ebaf94ed0db2/scratchpad/apexfund/funding"

def loadbars(a):
    return [dict(t=int(r[0])*1000, o=float(r[1]), h=float(r[2]), l=float(r[3]), c=float(r[4]))
            for r in csv.reader(open(f"{BARS}/{a}_1h.csv"))]

def loadfund(a):
    """-> sorted [(ts_ms, annualised_pct)]  (rate is per 8h funding interval)"""
    out = []
    with open(f"{FUND}/{a}_funding.csv") as f:
        for r in csv.DictReader(f):
            ivl = int(r["interval_h"]) or 8
            per_yr = float(r["rate"]) * (24 / ivl) * 365 * 100
            out.append((int(r["ts"]) * 1000, per_yr))
    out.sort()
    return out

hours = {a: loadbars(a) for a in ("BTC", "ETH")}
fund = {a: loadfund(a) for a in ("BTC", "ETH")}

def fund_at(a, t_ms):
    """Most recent funding print at or before t (no look-ahead)."""
    s = fund[a]; lo, hi = 0, len(s) - 1; best = None
    while lo <= hi:
        mid = (lo + hi) // 2
        if s[mid][0] <= t_ms: best = s[mid][1]; lo = mid + 1
        else: hi = mid - 1
    return best

def fund_mean(a, t0, t1):
    vals = [r for ts, r in fund[a] if t0 <= ts <= t1]
    return st.mean(vals) if vals else None

def daily_fund(a):
    d = {}
    for ts, r in fund[a]:
        d.setdefault(day(ts), []).append(r)
    return {k: st.mean(v) for k, v in d.items()}

ASSET = {"btc_8h_ls": "BTC", "sysa_1h_long": "BTC", "eth_8h_ls": "ETH"}

def pearson(x, y):
    n = len(x)
    if n < 3: return float('nan'), float('nan')
    mx, my = st.mean(x), st.mean(y)
    sx, sy = st.pstdev(x), st.pstdev(y)
    if sx == 0 or sy == 0: return float('nan'), float('nan')
    r = sum((a-mx)*(b-my) for a, b in zip(x, y)) / (n*sx*sy)
    t = r * math.sqrt(max(n-2, 1) / max(1e-12, 1 - r*r))
    return r, t

def spearman(x, y):
    rx = [i for i, _ in sorted(enumerate(x), key=lambda p: p[1])]
    ry = [i for i, _ in sorted(enumerate(y), key=lambda p: p[1])]
    ax = [0]*len(x); ay = [0]*len(y)
    for rank, i in enumerate(rx): ax[i] = rank
    for rank, i in enumerate(ry): ay[i] = rank
    return pearson(ax, ay)

START = "2021-11-10T00:30:00Z"
res = run(hours, ms(START))
trades = res["trades"]
print(f"backtest: {len(trades)} trades, final ${res['equity']:,.0f}")

# ---------- 1. TRADE LEVEL ----------
rows = []
for t in trades:
    a = ASSET[t["engine"]]
    f_entry = fund_at(a, t["etime"])
    f_hold = fund_mean(a, t["etime"], t["xtime"])
    if f_entry is None or f_hold is None: continue
    ret_pct = (t["exit"] / t["entry"] - 1) * 100 * t["side"]      # % move, signed by direction
    carry_entry = -t["side"] * f_entry      # +ve = the position is PAID funding
    rows.append(dict(side=t["side"], eng=t["engine"], ret=ret_pct,
                     f_entry=f_entry, f_hold=f_hold, carry=carry_entry,
                     net=t["net"], etime=t["etime"], day=day(t["etime"])))

print(f"\n{'='*78}\n1. TRADE LEVEL  (n={len(rows)})  dependent variable = signed % move, entry to exit\n{'='*78}")
R = [r["ret"] for r in rows]
for label, key in [("funding at entry (annualised %)", "f_entry"),
                   ("mean funding while held", "f_hold"),
                   ("carry TO the position at entry", "carry")]:
    X = [r[key] for r in rows]
    p, tp = pearson(X, R); s, ts_ = spearman(X, R)
    print(f"  {label:34} pearson {p:+.3f} (t={tp:+.2f})   spearman {s:+.3f} (t={ts_:+.2f})")

print("\n  By side:")
for side, nm in [(1, "longs "), (-1, "shorts")]:
    sub = [r for r in rows if r["side"] == side]
    if len(sub) < 5: continue
    X = [r["f_entry"] for r in sub]; Y = [r["ret"] for r in sub]
    p, tp = pearson(X, Y)
    print(f"    {nm} n={len(sub):4}  mean ret {st.mean(Y):+6.2f}%  corr(funding@entry, ret) {p:+.3f} (t={tp:+.2f})")

print("\n  Trades bucketed by funding at entry (quintiles of the funding distribution):")
srt = sorted(rows, key=lambda r: r["f_entry"]); q = len(srt)//5
print(f"    {'bucket':<22}{'n':>5}{'mean ret':>11}{'median':>10}{'win%':>8}{'tot net $':>12}")
for i in range(5):
    b = srt[i*q:(i+1)*q] if i < 4 else srt[4*q:]
    Y = [r["ret"] for r in b]
    lo, hi = b[0]["f_entry"], b[-1]["f_entry"]
    print(f"    {lo:+7.1f}%/yr..{hi:+7.1f}{len(b):>5}{st.mean(Y):>+10.2f}%{st.median(Y):>+9.2f}%"
          f"{sum(1 for y in Y if y>0)/len(Y)*100:>7.0f}%{sum(r['net'] for r in b):>+12,.0f}")

print("\n  The playbook's own Rule 1 threshold (+/-20%/yr = that side crowded):")
for nm, sel in [("shorts taken when funding < -20%/yr (crowded short)",
                 lambda r: r["side"] == -1 and r["f_entry"] < -20),
                ("shorts taken otherwise", lambda r: r["side"] == -1 and r["f_entry"] >= -20),
                ("longs taken when funding > +20%/yr (crowded long)",
                 lambda r: r["side"] == 1 and r["f_entry"] > 20),
                ("longs taken otherwise", lambda r: r["side"] == 1 and r["f_entry"] <= 20)]:
    b = [r for r in rows if sel(r)]
    if not b: print(f"    {nm:52} n=0"); continue
    Y = [r["ret"] for r in b]
    print(f"    {nm:52} n={len(b):4}  mean {st.mean(Y):+6.2f}%  net {sum(r['net'] for r in b):+9,.0f}")

# ---------- 2. DAY LEVEL ----------
curve = res["curve"]
eqd = {}
for t, e in curve: eqd[day(t)] = e
days = sorted(eqd)
dret = {days[i]: eqd[days[i]]/eqd[days[i-1]] - 1 for i in range(1, len(days))}
dfund = {a: daily_fund(a) for a in ("BTC", "ETH")}

print(f"\n{'='*78}\n2. DAY LEVEL  (n={len(dret)} days)  does funding PREDICT the next days?\n{'='*78}")
dl = sorted(dret)
for a in ("BTC", "ETH"):
    print(f"  funding on {a}:")
    for horizon in (1, 5, 20):
        X, Y = [], []
        for i in range(len(dl) - horizon):
            f = dfund[a].get(dl[i])
            if f is None: continue
            fwd = 1.0
            for j in range(1, horizon+1): fwd *= (1 + dret[dl[i+j]])
            X.append(f); Y.append((fwd - 1) * 100)
        p, tp = pearson(X, Y)
        print(f"    funding(d) -> strategy return over next {horizon:2} day(s):  r {p:+.3f} (t={tp:+.2f}, n={len(X)})")
