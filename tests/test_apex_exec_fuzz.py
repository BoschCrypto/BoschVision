"""Random faults, crashes and price jumps at any moment; then the truth is checked against the exchange.

APEX_FUZZ_SEEDS / APEX_FUZZ_BASE widen or move the search. The default is a quick sample.
"""
import os
import random

import pytest

from hf_trading_bot.apex_exec import EngineSpec, Executor, Signal
from hf_trading_bot.apex_exec.ledger import Ledger
from tests.apex_fake_exchange import Crash, FakeExchange

SPECS = [EngineSpec("btc8", "BTC", 0.01, 2.0, tick=5.0), EngineSpec("btc1", "BTC", 0.01, 3.0, tick=5.0), EngineSpec("eth8", "ETH", 0.1, 2.0, tick=0.5)]
SEEDS, BASE, BLOCKS = int(os.environ.get("APEX_FUZZ_SEEDS", 160)), int(os.environ.get("APEX_FUZZ_BASE", 0)), 8


def episode(seed, path, wrap=lambda ex, path: ex):
    rng = random.Random(seed); ex = FakeExchange(rng=rng, stop_width=[None, .01, .03][seed % 3]); alerts = []

    def boot():
        led = Ledger(path); led.db.execute("PRAGMA synchronous=OFF")
        return Executor(wrap(ex, path), led, SPECS, alert=lambda *a: alerts.append(a[1]))
    x, t, sent, killed = boot(), 1_800_000_000, [], False
    stats = dict(crash=0, entries=0, clean=0)

    def check(where):
        net = {}
        for s in SPECS:
            p = ex.engine_position(s.key); net[s.symbol] = net.get(s.symbol, 0) + p
            assert x.led.position(s.key) == p, f"seed {seed} {where}: {s.key} ledger {x.led.position(s.key)} exchange {p}"
            assert ex.engine_stops(s.key) == abs(p), f"seed {seed} {where}: {s.key} holds {p}, stops {ex.engine_stops(s.key)}"
        assert net == {**dict.fromkeys(net, 0), **ex.net}
        stats["clean"] += 1

    for step in range(40):
        t += rng.choice([1, 60, 900, 900, 900, 7200])
        ex.deliver()
        for s in ex.prices: ex.move(s, ex.prices[s] * rng.uniform(0.97, 1.03))
        for s in SPECS:
            if rng.random() < 0.35:
                sent.append(Signal(s.key, rng.choice(["enter", "enter", "exit"]), t, rng.choice([1, -1]), ex.prices[s.symbol] * rng.uniform(.01, .03), ex.prices[s.symbol]))
        if step == 33 and seed % 3 == 0: x.kill(); killed = True
        ex.rate = rng.choice([0, .05, .3]); done = False; mark = len(alerts)
        ex.now = t; batch = sent[-6:]                                                   # old signals are repeated on purpose
        try: done = x.tick(batch, t, t)
        except Crash: stats["crash"] += 1; x = boot()
        if done and "unprotected" not in alerts[mark:]:                     # a run that says all is well must be right
            for s in SPECS:
                held, stops = x.led.position(s.key), sum(o["qty"] - o["filled"] for o in x.led.orders(engine=s.key, role="stop") if o["status"] == "OPEN")
                assert stops >= abs(held), f"seed {seed} step {step}: silent exposure on {s.key}"
        if rng.random() < .5:                                               # calm: within 200 quiet seconds everything must be right
            ex.rate, rng_, ex.rng = 0, ex.rng, None; ex.deliver()
            ex.now = t + 60; x.tick([], t + 60, t + 60); ex.now = t = t + 200
            assert x.tick([], t, t), f"seed {seed} step {step}: not settled"; check(step); ex.rng = rng_
            if killed: assert not any(ex.net.values()), f"seed {seed}: still open after kill"
    seen = [c for c, (rq, _) in ex.orders.items() if c.count(":") == 1]
    asked = {f"{s.engine}:{s.bar_end}" for s in sent if s.action == "enter"}
    assert set(seen) <= asked and len(seen) == len(set(seen))
    stats["entries"] = len(seen); return stats


def _via_coinbase(ex, path):
    from tests.fake_coinbase import adapter
    return adapter(ex, path)


def _via_coinbase_refusing(ex, path):
    from tests.fake_coinbase import adapter
    return adapter(ex, path, dup="refuse")


@pytest.mark.parametrize("wrap", [lambda ex, path: ex, _via_coinbase, _via_coinbase_refusing], ids=["direct", "coinbase", "coinbase-refusing"])
@pytest.mark.parametrize("block", range(BLOCKS))
def test_random_failures(block, wrap, tmp_path):
    tot = dict(crash=0, entries=0, clean=0)
    for i in range(SEEDS // BLOCKS):
        for k, v in episode(BASE + block * 1_000_000 + i, str(tmp_path / f"{i}.db"), wrap).items(): tot[k] += v
    print(tot); assert tot["crash"] and tot["entries"] and tot["clean"]     # the test must actually exercise things
