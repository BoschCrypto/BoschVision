"""The live signals must make the same decisions as the simulator, bar for bar."""
import math
import os
import random
import sys

import pytest

from hf_trading_bot.apex_exec import ENGINES, Bar, Executor, Signal, decide, run_once
from hf_trading_bot.apex_exec.ledger import Ledger
from hf_trading_bot.apex_exec.signals import HOUR, check
from tests.apex_fake_exchange import FakeExchange

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts", "apex"))
import simport  # noqa: E402

T0 = 1_790_000_000 // 86400 * 86400


def walk(seed, n, px, holes=0.0):
    r, out, drift = random.Random(seed), [], 0.0
    for i in range(n):
        if i % 150 == 0: drift = r.uniform(-.0025, .0025)
        o = px; c = o * math.exp(r.gauss(drift, .006))
        out.append(Bar(T0 + i * HOUR, o, max(o, c) * (1 + r.random() * .004), min(o, c) * (1 - r.random() * .004), c)); px = c
    return [b for b in out if r.random() >= holes]


@pytest.mark.parametrize("seed,holes", [(1, 0), (2, 0), (3, .02)])
@pytest.mark.parametrize("key,n", [("btc_8h_ls", 4000), ("eth_8h_ls", 4000), ("sysa_1h_long", 3600)])
def test_same_trades_as_the_simulator(key, n, seed, holes):
    spec, rules = ENGINES[key]; px = {"BTC": 60_000, "ETH": 2_000}[spec.symbol]
    bars = walk(seed * 10 + len(key), n, px, holes)
    warm = 780 if rules.hours == 8 else 1250
    start = T0 + warm * HOUR + 1800
    old = simport.run({spec.symbol: [dict(t=b.t * 1000, o=b.o, h=b.h, l=b.l, c=b.c) for b in bars]}, start * 1000, keys=[key], cash0=1e8)        # large, so no trade is lost to rounding
    want = [(t["etime"] // 1000, t["side"], t["reason"], t["xtime"] // 1000) for t in old["trades"]]
    got, side, stop, ent = [], 0, 0.0, 0                        # the simulator's own fills, driven by our signals
    last_end, pend = -1, None
    for i, b in enumerate(bars[:-1]):
        if b.t < start - HOUR: continue
        if b.t >= start:
            if pend and pend.action == "exit" and side: got.append((ent, side, "signal", b.t)); side = 0
            elif pend and pend.action == "enter" and not side:
                side, ent = pend.side, b.t; stop = b.o - side * spec.stop_atr * pend.atr
            pend = None
            if side and ((b.l <= stop) if side > 0 else (b.h >= stop)): got.append((ent, side, "stop", b.t)); side = 0
        now = b.t + HOUR + 61
        if rules.hours == 1 or (b.t // HOUR + 1) % rules.hours == 0:
            s = decide(key, bars[:i + 1], now, side)
            if s and s.bar_end > last_end and s.bar_end == b.t + HOUR: pend, last_end = s, s.bar_end
    assert len(want) >= 2
    if holes: assert len(set(want) & set(got)) >= .8 * len(want)  # after a missing hour the simulator, seeing the future, bars differently
    else: assert got == want


def live(tmp_path, bars, engines=None):
    ex = FakeExchange(prices={"BTC": bars[-1].c, "ETH": bars[-1].c / 30, "SOL": bars[-1].c}, size={"BTC": .01, "ETH": .1, "SOL": 1.0})
    x = Executor(ex, Ledger(str(tmp_path / "l.db")), engines or [e for e, _ in ENGINES.values()])
    return ex, x


def trending(sign=1, px=50_000.0, n=2400):
    return [Bar(T0 + i * HOUR, p, p * 1.002, p * .998, p) for i in range(n) for p in [px * math.exp(sign * i * .0004)]]


def test_a_downtrend_opens_protected_shorts_but_never_sol(tmp_path):
    bars = trending(-1); ex, x = live(tmp_path, bars); now = bars[-1].t + HOUR + 61
    assert run_once(x, lambda s: bars, now)
    assert ex.net["BTC"] < 0 and ex.net["ETH"] < 0 and "SOL" not in ex.net
    for k in ("btc_8h_ls", "eth_8h_ls"): assert ex.engine_stops(k) == abs(ex.engine_position(k)) > 0


def test_sol_is_refused_even_if_a_signal_reaches_the_executor(tmp_path):
    bars = trending(); ex, x = live(tmp_path, bars, [e for e, _ in ENGINES.values() if e.symbol == "SOL"]); x.now = now = bars[-1].t + HOUR
    assert x.tick([Signal(k, "enter", now, 1, 100.0, 5000.0) for k in ("sol_8h_ls", "sol_1h_long")], now, now)
    assert not ex.orders


def test_only_sol_is_paper_only(): assert {k for k, (e, _) in ENGINES.items() if e.paper_only} == {"sol_8h_ls", "sol_1h_long"}


@pytest.mark.parametrize("break_it,word", [
    (lambda b: [], "no prices"), (lambda b: b[:-1] + [b[-1]._replace(h=1.0)], "impossible"), (lambda b: b[:-1] + [b[-1]._replace(c=float("nan"))], "impossible"),
    (lambda b: b + [b[-1]], "order"), (lambda b: b[:-40] + b[-20:], "gap"), (lambda b: b + [b[-1]._replace(t=b[-1].t + 9 * HOUR)], "future")])
def test_bad_prices_give_no_signals(tmp_path, break_it, word):
    bars = trending(-1); bad = break_it(bars); now = bars[-1].t + HOUR + 61
    assert word in check(bad, now); ex, x = live(tmp_path, bars); run_once(x, lambda s: bad, now); assert not ex.orders


def test_feed_failure_on_one_coin_does_not_stop_the_other(tmp_path):
    bars = trending(-1); ex, x = live(tmp_path, bars)
    def feed(s):
        if s == "BTC": raise TimeoutError("no answer")
        return bars
    run_once(x, feed, bars[-1].t + HOUR + 61); assert ex.net.get("ETH") and "BTC" not in ex.net


def test_old_prices_give_no_entries(tmp_path):
    bars = trending(-1); ex, x = live(tmp_path, bars); run_once(x, lambda s: bars, bars[-1].t + 6 * HOUR); assert not ex.orders
