"""Pick the coins by a rule that uses only information available on 2021-11-01. No strategy code here."""
import sys, os, re, json, urllib.parse
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
TOP = 30
# not free-floating coins: stablecoins, fiat, wrapped/pegged, plus BTC and ETH, which the rules were designed on
EXCLUDE = {"BTC","ETH","USDC","BUSD","TUSD","PAX","USDP","USDS","USDSB","DAI","SUSD","UST","FDUSD","EUR","GBP","AUD","TRY","BRL",
           "RUB","NGN","UAH","BIDR","IDRT","BVND","PAXG","WBTC","BETH","BTCST","WNXM"}

def listing(prefix):
    out, marker = [], ""
    while True:
        x = get(f"{S3}?delimiter=/&prefix={prefix}&marker={urllib.parse.quote(marker)}").decode()
        p = re.findall(r"<CommonPrefixes><Prefix>([^<]+)</Prefix>", x); out += [s.rstrip("/").split("/")[-1] for s in p]
        if "<IsTruncated>true" not in x or not p: return out
        marker = p[-1]

syms = [s for s in listing("data/spot/monthly/klines/") if s.endswith("USDT")]
cand = [s for s in syms if s[:-4] not in EXCLUDE and not re.search(r"(UP|DOWN|BULL|BEAR)$", s[:-4])]  # leveraged tokens
def look(s):
    k = "data/spot/monthly/klines/"
    if rows(f"{BASE}{k}{s}/1d/{s}-1d-2021-04.zip") is None: return None          # needs ~200 days of warm-up history
    if rows(f"{BASE}data/futures/um/monthly/klines/{s}/1d/{s}-1d-2021-10.zip") is None: return None  # must have been shortable
    v = 0.0
    for m in ("2021-08","2021-09","2021-10"):
        r = rows(f"{BASE}{k}{s}/1d/{s}-1d-{m}.zip")
        if r is None: return None
        v += sum(float(x[7]) for x in r)
    return s, v
with ThreadPoolExecutor(24) as ex: got = [g for g in ex.map(look, cand) if g]
got.sort(key=lambda g: -g[1])
json.dump(dict(rule="top 30 by Binance spot USDT volume Aug-Oct 2021, listed by April 2021, with a perpetual by Oct 2021",
               pairs_ever_listed=len(syms), eligible=len(got), coins=[g[0] for g in got[:TOP]]), open(sys.argv[1], "w"), indent=1)
print("USDT pairs ever listed", len(syms), "| candidates", len(cand), "| eligible", len(got))
for i, (s, v) in enumerate(got[:TOP+5]): print(f"{i+1:3} {s:12} ${v/1e9:8.1f}bn", "" if i < TOP else "(not selected)")
