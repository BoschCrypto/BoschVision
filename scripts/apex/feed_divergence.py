"""How exposed is the engine to a phantom stop-out?

Compares the engine's own bars (Alpaca, from sim_bars) against the reference
feed (Coinbase) hour by hour, and asks: at a stop X% away, how often does the
engine's bar go through it while the reference feed does not?
"""
import json, csv, sys, statistics as st

ALP = "/root/.claude/projects/-home-user-BoschVision/559afb0d-07df-51ed-8406-ebaf94ed0db2/tool-results/mcp-Lovable-query_database-inihrkbkezsh.txt"
CB  = "/tmp/claude-0/s/869039943553/scratchpad/review/bars"

raw = open(ALP).read(); raw = raw[raw.index("{"):raw.rindex("}")+1]
alp = {}
for r in json.loads(raw)["rows"]:
    d = {}
    for rec in r["bars"].split(";"):
        p = rec.split(",")
        d[int(p[0])] = (float(p[1]), float(p[2]), float(p[3]))   # h,l,c
    alp[r["asset"]] = d

cb = {}
for a in ("BTC","ETH"):
    d = {}
    for row in csv.reader(open(f"{CB}/{a}_1h.csv")):
        d[int(row[0])] = (float(row[2]), float(row[3]), float(row[4]))
    cb[a] = d

DIST = [0.01, 0.02, 0.03, 0.05, 0.07]
print(f"{'':6}{'hours':>8}{'wick >50bp':>12}{'>100bp':>9}{'>200bp':>9}{'worst':>9}")
rows = {}
for a in ("BTC","ETH"):
    common = sorted(set(alp[a]) & set(cb[a]))
    div = []
    for t in common:
        ah, al, _ = alp[a][t]; ch, cl, _ = cb[a][t]
        div.append(max(abs(ah/ch-1), abs(al/cl-1)))
    rows[a] = (common, div)
    n = len(div)
    print(f"{a:6}{n:>8}{sum(1 for d in div if d>0.005)/n*100:>11.2f}%"
          f"{sum(1 for d in div if d>0.01)/n*100:>8.2f}%"
          f"{sum(1 for d in div if d>0.02)/n*100:>8.2f}%{max(div)*100:>8.1f}%")

print("\nPHANTOM STOP-THROUGH: engine's bar goes through the stop, reference does not")
print("(stop placed that far from the PREVIOUS hour's close, both sides tested)")
print(f"{'':6}{'stop away':>11}{'engine-only hits':>18}{'per year':>10}{'both hit':>10}")
for a in ("BTC","ETH"):
    common, _ = rows[a]
    yrs = (common[-1]-common[0])/(365.25*86400)
    for dist in DIST:
        only = both = 0
        for i in range(1, len(common)):
            t0, t = common[i-1], common[i]
            prev = alp[a][t0][2]
            ah, al, _ = alp[a][t]; ch, cl, _ = cb[a][t]
            up, dn = prev*(1+dist), prev*(1-dist)
            a_hit = ah >= up or al <= dn
            c_hit = ch >= up or cl <= dn
            if a_hit and not c_hit: only += 1
            elif a_hit and c_hit: both += 1
        print(f"{a if dist==DIST[0] else '':6}{dist*100:>10.0f}%{only:>18}{only/yrs:>10.1f}{both:>10}")
print(f"\n  window: {len(rows['BTC'][0])} overlapping hours "
      f"({(rows['BTC'][0][-1]-rows['BTC'][0][0])/86400:.0f} days)")
