"""The frozen Apex rules as live signals. Must stay identical to the simulator; the tests replay both side by side."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, NamedTuple, Optional, Sequence

from .types import EngineSpec, Signal

HOUR, DAY, SETTLE, ATR_LEN = 3600, 86400, 60, 14


class Bar(NamedTuple):
    t: int          # start of the hour, unix seconds
    o: float
    h: float
    l: float
    c: float


@dataclass(frozen=True)
class Rules:
    hours: int
    lookback: int
    trend: int
    daily: int
    shorts: bool


_8H, _1H = Rules(8, 90, 50, 20, True), Rules(1, 48, 400, 50, False)

# SOL is on paper only (decision of 2026-12-31). See apex-sol-paper-PREREGISTRATION.md before changing that.
ENGINES: dict[str, tuple[EngineSpec, Rules]] = {e.key: (e, r) for e, r in [
    (EngineSpec("btc_8h_ls", "BTC", 0.01, 2.0, tick=5.0), _8H),
    (EngineSpec("sysa_1h_long", "BTC", 0.01, 3.0, tick=5.0), _1H),
    (EngineSpec("eth_8h_ls", "ETH", 0.1, 2.0, tick=0.5), _8H),
    (EngineSpec("sol_8h_ls", "SOL", 1.0, 2.0, paper_only=True), _8H),
    (EngineSpec("sol_1h_long", "SOL", 1.0, 3.0, paper_only=True), _1H),
]}


def _ema(v: Sequence[float], n: int) -> float:
    a, e = 2 / (n + 1), v[0]
    for x in v[1:]:
        e = a * x + (1 - a) * e
    return e


def _group(bars: Sequence[Bar], hours: int, now: int) -> list[tuple[int, float, float, float]]:
    """Completed bars as (start, high, low, close), under the simulator's completeness rules."""
    size, out = hours * HOUR, []
    for b in bars:
        st = b.t - b.t % size
        if not out or out[-1][0] != st:
            out.append([st, b.h, b.l, b.c, 1, b.t])
        else:
            g = out[-1]; g[1] = max(g[1], b.h); g[2] = min(g[2], b.l); g[3] = b.c; g[4] += 1; g[5] = b.t
    need = max(1, math.ceil(hours * 0.75))
    return [tuple(g[:4]) for g in out if now >= g[0] + size + SETTLE and g[4] >= need
            and (g[5] == g[0] + size - HOUR or now >= g[0] + size + 45 * 60)]


def check(bars: Sequence[Bar], now: int) -> Optional[str]:
    """A reason not to trust these prices, or None."""
    if not bars:
        return "no prices"
    if any(b.t % HOUR or not all(math.isfinite(x) and x > 0 for x in b[1:]) or b.l > min(b.o, b.c) or b.h < max(b.o, b.c) for b in bars):
        return "impossible bar"
    if any(y.t <= x.t for x, y in zip(bars, bars[1:])):
        return "bars out of order or repeated"
    if bars[-1].t > now:
        return "bar from the future"
    recent = bars[-2400:]
    if any(y.t - x.t > 12 * HOUR for x, y in zip(recent, recent[1:])):
        return "gap of more than 12 hours"
    return None


def decide(key: str, bars: Sequence[Bar], now: int, side: int) -> Optional[Signal]:
    """What this engine wants after its latest completed bar, given the side it holds now (0 = flat)."""
    spec, r = ENGINES[key]
    g = _group(bars, r.hours, now)
    i = len(g) - 1
    if i < max(r.lookback, r.trend):
        return None
    closes = [x[3] for x in g]
    cl, back, trend = closes[i], closes[i - r.lookback], _ema(closes, r.trend)
    up, down, end = cl > back and cl > trend, cl < back and cl < trend, g[i][0] + r.hours * HOUR
    if side:
        return Signal(key, "exit", end) if (side == 1 and down) or (side == -1 and up) else None
    if not up and not (down and r.shorts):
        return None
    yesterday, days = g[i][0] // DAY - 1, {}
    for b in bars:
        if b.t // DAY <= yesterday:
            days[b.t // DAY] = b.c
    if yesterday not in days:
        return None
    if (days[yesterday] > _ema([days[d] for d in sorted(days)], r.daily)) != up:
        return None
    atr = g[0][1] - g[0][2]
    for p, x in zip(g, g[1:]):
        atr += (max(x[1] - x[2], abs(x[1] - p[3]), abs(x[2] - p[3])) - atr) / ATR_LEN
    return Signal(key, "enter", end, 1 if up else -1, atr, bars[-1].c)


def run_once(executor, feed: Callable[[str], Sequence[Bar]], now: int) -> bool:
    """One scheduled pass. Bad or missing prices mean no signals, but the stops are still looked after."""
    signals, data_time, prices = [], now, {}
    for key, spec in executor.engines.items():
        if spec.paper_only:
            continue
        if spec.symbol not in prices:
            try:
                bars = list(feed(spec.symbol)); why = check(bars, now)
            except Exception as e:                      # any feed failure at all is just "no prices"
                bars, why = [], f"feed failed: {e}"
            executor.now = now
            executor._edge(f"prices:{spec.symbol}", bool(why), "warning", f"{spec.symbol} prices not usable ({why}). No signals for it.")
            prices[spec.symbol] = None if why else bars
        bars = prices[spec.symbol]
        if bars is None:
            continue
        if now - (bars[-1].t + HOUR) > executor.cfg.max_data_age:
            data_time = min(data_time, bars[-1].t + HOUR); continue
        held = executor.led.position(key)
        s = decide(key, bars, now, (held > 0) - (held < 0))
        if s:
            signals.append(s)
    return executor.tick(signals, now, data_time)
