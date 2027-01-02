"""The live program against the pretend Coinbase: what it does while off, how it is switched on, and that it can always close."""
import json
import os
import subprocess
import sys

import pytest

from hf_trading_bot.apex_exec import live
from hf_trading_bot.apex_exec.phone import Ntfy
from hf_trading_bot.apex_exec.runner import POLL
from tests.apex_fake_exchange import Crash, FakeExchange
from tests.fake_coinbase import FakeCoinbase
from tests.fake_ntfy import FakeNtfy
from tests.test_apex_phone import T, World


class Reader:
    def __init__(self, w): self.w, self.why = w, None
    def feed(self, s): return self.w.feed(s)
    def contract(self, s): return type("C", (), dict(mid=self.w.ex.prices[s]))
    def problem(self, s, c): return self.why


class L(World):
    def __init__(self, tmp_path, monkeypatch):
        self.home = tmp_path; monkeypatch.setattr(live, "HOME", str(tmp_path)); self.limit(1e6); (tmp_path / "key.json").write_text("k1"); os.chmod(tmp_path / "key.json", 0o600)
        self.net = FakeNtfy(); self.t = self.net.now = T; self.live = True
        from tests.test_apex_phone import BARS
        self.ex = FakeExchange(prices={"BTC": BARS[-1].c, "ETH": BARS[-1].c / 30}); self.cb = FakeCoinbase(self.ex); self.reader = Reader(self); self.boot()

    def limit(self, usd): (self.home / "live.json").write_text(json.dumps(dict(key_file="key.json", max_order_usd=usd)))
    def boot(self):
        self.r = live.build(self.cb, self.reader, live.LiveNtfy("alerts", "cmd", self.net.url, timeout=2), clock=lambda: self.t, uid=lambda c: c, sleep=lambda s: None); self.x = self.r.x
    def check(self, off=0): self.ex.now = self.t; return live.check(self.r, lambda: self.t + off)
    def arm(self, *answers): a = iter(answers or ["yes"] * len(live.GATES) + [live.PHRASE]); return live.arm(self.r, self.check(), lambda q: next(a))
    def bad(self, **k): return [t for ok, t in self.check(**k) if not ok]
    def held(self): return {k: v for k, v in self.ex.net.items() if v}
    def protected(self): return all(self.ex.engine_stops(k) == abs(self.ex.engine_position(k)) for k in self.x.engines)


@pytest.fixture
def w(tmp_path, monkeypatch): return L(tmp_path, monkeypatch)


# ---- off
def test_off_reads_everything_and_sends_nothing(w):
    w.go(3 * 8 * 3600); assert not w.ex.orders and not w.cb.posts; assert "positions" in w.ex.log and "open_orders" in w.ex.log
    assert w.titles() and all(t.startswith("[REHEARSAL]") for t in w.titles()) and live.OFF in w.r.status()


def test_on_trades_and_protects_and_says_real_money(w):
    assert "ON" in w.arm(); w.go(120); assert w.held() and w.protected() and any(t.startswith("[REAL MONEY] Opened short") for t in w.titles()); assert "Slippage on" in live.report(w.r)


def test_still_on_after_a_restart(w): w.arm(); w.boot(); assert w.r.on; w.go(60); assert w.held()


@pytest.mark.parametrize("change", ["limit", "key"])
def test_other_limit_or_key_must_be_switched_on_again(w, change):
    w.arm(); w.limit(5e5) if change == "limit" else (w.home / "key.json").write_text("k2"); w.boot(); assert not w.r.on; w.go(60); assert not w.held()


def test_dollar_limit_holds_for_every_new_position(w):
    w.limit(50); w.boot(); w.arm(); w.go(120); assert not w.held() and not w.cb.posts


# ---- switching off and closing
def test_switched_off_with_positions_open_keeps_protecting_and_opens_nothing(w):
    w.arm(); w.go(60); held = w.held(); assert held; assert "stay protected" in live.disarm(w.r); n = len(w.cb.posts); w.go(600); assert w.held() == held and len(w.cb.posts) == n and w.protected()
    w.ex.move("BTC", w.ex.prices["BTC"] * 1.5); w.ex.move("ETH", w.ex.prices["ETH"] * 1.5); w.go(1200); assert not w.held() and not w.ex_open()
    assert not w.r.x.ex.armed; w.go(9 * 3600); assert not w.held()


def test_each_lock_refuses_a_new_position_by_itself(w):
    """With a position open the adapter must be able to send, so its own entry switch is the only lock left there."""
    from hf_trading_bot.apex_exec import OrderRejected, OrderRequest
    w.arm(); w.go(60); live.disarm(w.r); assert w.r.x.ex.armed and w.held(); n = len(w.cb.posts)
    with pytest.raises(OrderRejected, match="new positions"): w.r.x.ex.submit(OrderRequest("btc_8h_ls:1", "BTC", 1, 1))
    assert len(w.cb.posts) == n and w.r.led.get("no_entries") == live.OFF


def test_switched_off_can_still_close_everything(w):
    w.arm(); w.go(60); live.disarm(w.r); w.boot(); w.tap("kill"); w.go(120); assert w.flat() and any("Everything is closed" in t for t in w.titles())


def test_kill_at_the_computer_without_the_engine_running(w):
    w.arm(); w.go(60); assert w.held(); w.boot(); assert "Everything is closed" in live.kill(w.r, False, clock=lambda: w.t, sleep=lambda s: w.go(POLL) and None); assert w.flat()


def test_kill_admits_when_it_cannot_confirm(w):
    w.arm(); w.go(60); w.ex.online = False
    def later(s): w.t += s; w.ex.now = w.net.now = w.t
    assert "NOT confirmed" in live.kill(w.r, False, clock=lambda: w.t, sleep=later)


def test_kill_while_running_is_picked_up_by_the_running_engine(w):
    w.arm(); w.go(60); assert "running engine" in live.kill(w.r, True); w.go(150); assert w.flat()


def test_crash_right_after_an_order_then_switched_off(w):
    w.arm(); w.ex.faults = [("submit", "crash_after")]
    with pytest.raises(Crash): w.go()
    live.disarm(w.r); w.boot(); w.go(300); assert w.held() and w.protected()


# ---- the switch itself
@pytest.mark.parametrize("answers", [["no"], ["yes", "yes", "no"], ["yes"] * 5 + ["trade real money"], ["yes"] * 5 + [""], [""]])
def test_one_wrong_answer_keeps_it_off(w, answers): assert "NOT switched on" in w.arm(*answers); assert not w.r.on; w.go(60); assert not w.held()


def test_not_on_while_stopped(w): w.x.kill("x"); assert "resume" in w.arm() and not w.r.on


def spoil(w, what):
    if what == "transfer": w.cb.rights["can_transfer"] = True
    if what == "transfer unknown": del w.cb.rights["can_transfer"]
    if what == "no trade": w.cb.rights["can_trade"] = False
    if what == "empty": w.ex.cash = 0
    if what == "other position": w.ex.net["SOL"] = 1
    if what == "refused": w.cb.objections = ["PREVIEW_NOT_ENABLED"]
    if what == "no stop": w.cb.band = 0.001
    if what == "market": w.reader.why = "market not open"
    if what == "offline": w.ex.online = False
    if what == "key open to others": os.chmod(w.home / "key.json", 0o644)


@pytest.mark.parametrize("what,word", [("transfer", "move money"), ("transfer unknown", "move money"), ("no trade", "trade False"), ("empty", "Account"), ("other position", "Close them first"), ("refused", "PREVIEW_NOT_ENABLED"),
                                       ("no stop", "stop"), ("market", "market not open"), ("offline", "no answer"), ("key open to others", "chmod")])
def test_any_problem_blocks_the_switch(w, what, word):
    assert not w.bad(); spoil(w, what); bad = w.bad(); assert bad and any(word in b for b in bad); assert "Fix the problems" in w.arm() and not w.r.on and not w.cb.posts


def test_a_refused_order_is_reported_even_if_stops_are_fine(w):
    w.cb.objections = ["PREVIEW_X"]; bad = w.bad(); assert [b.split(":")[0] for b in bad] == ["BTC order", "BTC stop", "ETH order", "ETH stop"]


def test_wrong_clock_blocks_the_switch(w): assert "Computer clock" in w.bad(off=45)[0]


def test_check_finds_the_widest_stop_coinbase_accepts_and_uses_it(w):
    w.cb.band = 0.035; assert "3.0%" in "".join(t for _, t in w.check()); w.arm(); w.go(60); assert w.protected() and w.held()
    s = [p["order_configuration"]["stop_limit_stop_limit_gtc"] for p in w.cb.posts if "stop_limit_stop_limit_gtc" in p["order_configuration"]]; assert len(s) == len(w.x.engines) - 1 and all(abs(float(c["limit_price"]) / float(c["stop_price"]) - 1) < .031 for c in s)


# ---- money in and out
@pytest.mark.parametrize("factor", [0.5, 3])
def test_deposit_or_withdrawal_with_nothing_open_is_not_profit_or_loss(w, factor):
    w.go(60); w.led = w.r.led; w.led.set("peak", 12_500.0); w.ex.cash *= factor; w.go(1800)          # was 20% below the high, and still is
    assert w.led.get("peak") == pytest.approx(12_500 * factor) and not w.led.get("halted") and any("Deposit or withdrawal" in t for t in w.titles())


def test_a_real_loss_is_never_mistaken_for_a_withdrawal(w):
    w.arm(); w.go(60); assert w.held(); peak = w.r.led.get("peak")
    w.ex.move("BTC", w.ex.prices["BTC"] * 1.5); w.ex.move("ETH", w.ex.prices["ETH"] * 1.5); w.ex.cash -= 300; w.go(3600); assert not w.held() and w.r.led.get("peak") == peak


# ---- chaos: faults, crashes, price jumps and the switch thrown at random moments
@pytest.mark.parametrize("seed", [int(os.environ.get("APEX_LIVE_BASE", 0)) + i for i in range(int(os.environ.get("APEX_LIVE_SEEDS", 12)))])
def test_random_trouble_never_leaves_a_position_alone_or_opens_one_while_off(w, seed):
    import random
    rng = random.Random(seed); w.arm(); w.ex.rng = random.Random(seed + 1); opened_off = []
    def entries(): return {p["client_order_id"] for p in w.cb.posts if p["client_order_id"].count(":") == 1}
    for _ in range(30):
        w.ex.rate = rng.choice([0, .05, .25]); before, on = entries(), w.r.on
        try: w.go(rng.choice([15, 60, 900, 3600]))
        except Crash: w.boot()
        if not on and entries() - before: opened_off.append(entries() - before)
        if rng.random() < .25: live.disarm(w.r)
        elif rng.random() < .3: w.r.led.set("armed", dict(settings=w.r.fingerprint, at=w.t)); w.r.sync()
        if rng.random() < .15: w.boot()
        for s in w.ex.prices: w.ex.move(s, w.ex.prices[s] * rng.uniform(.97, 1.03))
        if rng.random() < .4:
            keep, w.ex.rng, w.ex.rate = w.ex.rng, None, 0; w.ex.deliver(); w.go(600)
            assert w.protected(), f"seed {seed}: position without the right stop"
            for k in w.x.engines: assert w.r.led.position(k) == w.ex.engine_position(k)
            w.ex.rng = keep
    assert not opened_off
    w.ex.rng, w.ex.rate = None, 0; w.ex.deliver(); live.disarm(w.r); w.tap("kill"); w.go(900); assert w.flat() and not w.x.ex.armed


# ---- files and command line
def test_setup_makes_separate_phone_names_and_never_overwrites(tmp_path, monkeypatch):
    monkeypatch.setattr(live, "HOME", str(tmp_path)); assert "apex-real-" in live.setup(); a = (tmp_path / "apex_phone_live.json").read_text(); assert "Nothing changed" in live.setup() and (tmp_path / "apex_phone_live.json").read_text() == a
    with pytest.raises(live.Problem, match="max_order_usd"): live.settings()
    (tmp_path / "apex_phone.json").write_text(a)
    with pytest.raises(live.Problem, match="same phone names"): live._not_the_trials(json.loads(a))


@pytest.mark.parametrize("limit", [None, 0, -5, "600", True])
def test_no_sensible_limit_no_engine(w, limit):
    w.limit(limit)
    with pytest.raises(live.Problem, match="max_order_usd"): w.boot()


def cli(home, *a): return subprocess.run([sys.executable, "-m", "hf_trading_bot.apex_exec.live", *a], env={**os.environ, "APEX_HOME": str(home)}, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)


def test_command_line_refuses_plainly(tmp_path):
    r = cli(tmp_path, "run"); assert r.returncode == 1 and "setup" in r.stdout and "Traceback" not in r.stderr; cli(tmp_path, "setup")
    (tmp_path / "live.json").write_text(json.dumps(dict(key_file="k.json", max_order_usd=600))); assert "key file not found" in cli(tmp_path, "check").stdout
    (tmp_path / "k.json").write_text("{}"); r = cli(tmp_path, "arm"); assert "not in the format" in r.stdout and "Traceback" not in r.stderr
    (tmp_path / "k.json").write_text(json.dumps(dict(name="n", privateKey="x"))); assert "person at the keyboard" in cli(tmp_path, "arm").stdout
