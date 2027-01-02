"""Vanilla ORB with per-trade features, for walk-forward filter testing."""
import csv
from collections import defaultdict

OR_END, SESS_START = 9*60+45, 9*60+30

def load(sym):
    days = defaultdict(list)
    with open(f"data/orb/{sym}_5m.csv") as f:
        for r in csv.DictReader(f):
            days[r["date"]].append((int(r["min_of_day"]), float(r["o"]),
                                    float(r["h"]), float(r["l"]), float(r["c"])))
    for d in days: days[d].sort()
    return days

def trades(sym, cost_bps=2.0):
    days = load(sym)
    dates = sorted(days)
    out = []
    prev_close = None
    prev_dir = 0
    for di, d in enumerate(dates):
        bars = days[d]
        orb  = [b for b in bars if SESS_START <= b[0] < OR_END]
        rest = [b for b in bars if b[0] >= OR_END]
        sess_close = bars[-1][4]
        if len(orb) < 3 or len(rest) < 2:
            prev_close, prev_dir = sess_close, prev_dir
            continue
        hi, lo = max(b[2] for b in orb), min(b[3] for b in orb)
        rng = hi - lo
        day_open = orb[0][1]
        gap = (day_open / prev_close - 1) if prev_close else 0.0

        side = None
        for i, b in enumerate(rest):
            up, dn = b[2] >= hi, b[3] <= lo
            if up and dn: side = None; break
            if up: side, entry, idx = +1, hi, i; break
            if dn: side, entry, idx = -1, lo, i; break

        if side is not None and rng > 0:
            stop = lo if side > 0 else hi
            rps = abs(entry - stop)
            exit_px = rest[-1][4]
            for b in rest[idx:]:
                if side > 0 and b[3] <= stop: exit_px = stop; break
                if side < 0 and b[2] >= stop: exit_px = stop; break
            R = side*(exit_px-entry)/rps - (cost_bps/1e4)*entry/rps
            out.append(dict(date=d, sym=sym, di=di, side=side, R=R,
                            or_pct=rng/entry, break_min=rest[idx][0],
                            gap=gap, prev_dir=prev_dir,
                            with_trend=1 if side == prev_dir else 0))
        prev_dir = 1 if sess_close >= (prev_close or sess_close) else -1
        prev_close = sess_close
    return out

def all_trades(syms=("SPY","QQQ","IWM","DIA"), cost_bps=2.0):
    t = []
    for s in syms: t += trades(s, cost_bps)
    return sorted(t, key=lambda x: (x["date"], x["sym"]))
