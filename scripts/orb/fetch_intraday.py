"""Download 5-minute RTH bars from Yahoo for index ETFs (proxies for CME micros).
SPY~MES, QQQ~MNQ, IWM~M2K, DIA~MYM. Yahoo caps 5m history at 60 days."""
import json, urllib.request, sys, os, csv, datetime
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
OUT = "data/orb"
os.makedirs(OUT, exist_ok=True)

def fetch(sym):
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
           f"?interval=5m&range=60d&includePrePost=false")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.load(r)
    res = d["chart"]["result"][0]
    ts = res["timestamp"]
    q = res["indicators"]["quote"][0]
    rows = []
    for i, t in enumerate(ts):
        o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
        v = q["volume"][i]
        if None in (o, h, l, c):
            continue
        dt = datetime.datetime.fromtimestamp(t, ET)
        rows.append((dt.isoformat(), dt.date().isoformat(),
                     dt.hour * 60 + dt.minute, o, h, l, c, v or 0))
    return rows

for sym in sys.argv[1:]:
    rows = fetch(sym)
    path = f"{OUT}/{sym}_5m.csv"
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["dt_et", "date", "min_of_day", "o", "h", "l", "c", "v"])
        w.writerows(rows)
    days = len({r[1] for r in rows})
    mins = sorted({r[2] for r in rows})
    print(f"{sym}: {len(rows)} bars, {days} sessions, "
          f"first bar {mins[0]//60:02d}:{mins[0]%60:02d}, last {mins[-1]//60:02d}:{mins[-1]%60:02d}")
