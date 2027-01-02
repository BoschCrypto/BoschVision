"""SOL on paper: replay the locked rules from the locked start date. Reads public prices, trades nothing.
Do not edit START, SPECS or COSTS: see knowledge/process/apex-sol-paper-PREREGISTRATION.md"""
import sys, os, json, math, time, statistics as st, urllib.request
from datetime import datetime, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from simport import run, ms, day, iso
START, WARMUP = "2027-01-01T00:30:00Z", "2026-03-01T00:00:00Z"
COSTS = dict(fee_pct=0.10, slip_pct=0.10, carry_yr=10.0, weight=50.0, risk=2.0, cap=3.0, cash0=10_000.0)
SPECS = [dict(key="sol_8h_ls", asset="SOL", barHours=8, lookback=90, trendLen=50, dailyLen=20, stopAtr=2, shorts=True, cs=0.001),
         dict(key="sol_1h_long", asset="SOL", barHours=1, lookback=48, trendLen=400, dailyLen=50, stopAtr=3, shorts=False, cs=0.001)]
def bars():
    H, out, s, end = 3600, {}, ms(WARMUP)//1000, int(time.time())//3600*3600
    f = lambda t: datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    while s < end:
        e = min(s + 300*H, end); u = f"https://api.exchange.coinbase.com/products/SOL-USD/candles?granularity=3600&start={f(s)}&end={f(e-1)}"
        for k in range(5):
            try: rows = json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "research-client"}), timeout=30)); break
            except Exception:
                if k == 4: raise
                time.sleep(1.5*(k+1))
        for r in rows: out[int(r[0])] = dict(t=int(r[0])*1000, o=r[3], h=r[2], l=r[1], c=r[4])
        s = e; time.sleep(0.12)
    miss = (max(out)-min(out))//H + 1 - len(out)
    return [out[k] for k in sorted(out)], miss
if __name__ == "__main__":
    b, miss = bars(); print(f"SOL-USD hourly bars {len(b)}, to {iso(b[-1]['t'])} UTC, missing hours {miss}, last price {b[-1]['c']}")
    if b[-1]["t"] <= ms(START) + 3_600_000: sys.exit(f"Paper test starts {START[:10]}. Nothing to report yet.")
    r = run({"SOL": b}, ms(START), spec_list=SPECS, **COSTS); d = {}
    for t, e in r["curve"]: d[day(t)] = e
    v = [10_000.0] + [d[k] for k in sorted(d)]; x = [q/p-1 for p, q in zip(v, v[1:])]; pk = dd = 0
    for e in v: pk = max(pk, e); dd = min(dd, e/pk-1)
    print(f"since {START[:10]}: equity ${r['equity']:,.2f} ({r['equity']/100-100:+.2f}%), max drawdown {dd*100:.1f}%, {len(r['trades'])} closed trades, realised ${sum(t['net'] for t in r['trades']):+,.2f}")
    for o in r["open"]: print(f"  open {o['engine']} {'long' if o['side']==1 else 'short'} from {o['entry']:.2f}, {o['unreal']:+,.2f}")
