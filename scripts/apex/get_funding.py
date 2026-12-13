import urllib.request, zipfile, io, csv, sys, os
OUT = sys.argv[1]
rows = {"BTC": [], "ETH": []}
for sym, a in [("BTCUSDT","BTC"), ("ETHUSDT","ETH")]:
    for y in range(2021, 2027):
        for mo in range(1, 13):
            if (y, mo) > (2026, 12): break
            m = f"{y}-{mo:02d}"
            url = f"https://data.binance.vision/data/futures/um/monthly/fundingRate/{sym}/{sym}-fundingRate-{m}.zip"
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "research-client"})
                b = urllib.request.urlopen(req, timeout=40).read()
            except Exception:
                continue
            try:
                z = zipfile.ZipFile(io.BytesIO(b))
            except Exception:
                continue
            txt = z.read(z.namelist()[0]).decode().splitlines()
            for line in txt[1:]:
                p = line.split(",")
                if len(p) < 3: continue
                try:
                    rows[a].append((int(p[0]) // 1000, int(p[1]), float(p[2])))
                except ValueError:
                    continue
for a, rr in rows.items():
    rr.sort()
    seen = set(); clean = []
    for t, iv, r in rr:
        if t in seen: continue
        seen.add(t); clean.append((t, iv, r))
    with open(os.path.join(OUT, f"{a}_funding.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(["ts","interval_h","rate"]); w.writerows(clean)
    print(a, len(clean), "funding prints")
