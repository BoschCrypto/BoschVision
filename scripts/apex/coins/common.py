"""Shared helpers for the unseen-coins test. Archive files are read in memory, never extracted."""
import io, time, zipfile, urllib.request, urllib.error, urllib.parse
BASE = "https://data.binance.vision/"
S3 = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"

def get(url, tries=5):
    """Bytes, or None for a 404. Anything else that keeps failing raises: a silent hole would bias the test."""
    for k in range(tries):
        try:
            req = urllib.request.Request(urllib.parse.quote(url, safe=':/?&=%'), headers={"User-Agent": "research-client"})
            with urllib.request.urlopen(req, timeout=60) as r: return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            if k == tries - 1: raise
        except Exception:
            if k == tries - 1: raise
        time.sleep(1.5 * (k + 1))

def rows(url):
    b = get(url)
    if b is None: return None
    z = zipfile.ZipFile(io.BytesIO(b)); assert len(z.namelist()) == 1
    return [l.split(",") for l in z.read(z.namelist()[0]).decode().splitlines() if l and l[0].isdigit()]

def to_s(ts):
    ts = int(ts)                      # the archive switched from ms to microseconds in 2025
    return ts // 1_000_000 if ts > 10**14 else ts // 1000

def months(a, b):
    y, m = map(int, a.split("-")); out = []
    while f"{y}-{m:02d}" <= b:
        out.append(f"{y}-{m:02d}"); m += 1
        if m == 13: y, m = y + 1, 1
    return out
