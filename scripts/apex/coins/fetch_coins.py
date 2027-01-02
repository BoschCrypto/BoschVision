"""Hourly bars from the archive. usage: fetch_coins.py universe.json outdir"""
import sys, os, json
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
uni, out = json.load(open(sys.argv[1]))["coins"], sys.argv[2]
if "--majors-only" in sys.argv: uni = []
jobs = [(s, m) for s in uni for m in months("2021-02", "2026-11")] + [(s, m) for s in ("BTCUSDT","ETHUSDT") for m in months("2017-08", "2026-11")]
def one(j):
    s, m = j; r = rows(f"{BASE}data/spot/monthly/klines/{s}/1h/{s}-1h-{m}.zip")
    return j, None if r is None else [(to_s(x[0]), *x[1:5]) for x in r]
with ThreadPoolExecutor(32) as ex: res = dict(ex.map(one, jobs))
for s in uni + ["BTCUSDT","ETHUSDT"]:
    ms_ = sorted(m for (q, m) in res if q == s); have = [m for m in ms_ if res[(s, m)] is not None]
    hole = [m for m in ms_ if have[0] < m < have[-1] and res[(s, m)] is None]
    d = {b[0]: b[1:] for m in have for b in res[(s, m)]}; ks = sorted(d)
    odd = [k for k in ks if k % 3600]                       # bars opened off the hour after an exchange outage
    if odd: print(f"   {s}: {len(odd)} off-hour bars, first {odd[0]}, last {odd[-1]}, moved to the start of their hour")
    for k in odd: d.setdefault(k - k % 3600, d[k]); del d[k]
    ks = sorted(d)
    with open(f"{out}/{s}.csv", "w") as f: f.writelines(f"{k},{','.join(d[k])}\n" for k in ks)
    gap = max(b - a for a, b in zip(ks, ks[1:])) / 3600
    print(f"{s:11} {have[0]} -> {have[-1]}  bars {len(ks):6}  missing hours {(ks[-1]-ks[0])//3600+1-len(ks):5}  longest gap {gap:.0f}h", "HOLES "+str(hole) if hole else "")
