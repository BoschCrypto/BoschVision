"""Failure tests for the Apex order logic. Every row of the failure table has at least one test here."""
import math

import pytest

from hf_trading_bot.apex_exec import Config, EngineSpec, Executor, Signal, size_contracts
from hf_trading_bot.apex_exec.ledger import Ledger
from tests.apex_fake_exchange import Crash, FakeExchange

T0 = 1_800_000_000
STEP = 900
A = EngineSpec("btc8", "BTC", 0.01, 2.0, tick=5.0)
B = EngineSpec("btc1", "BTC", 0.01, 3.0, tick=5.0)
C = EngineSpec("eth8", "ETH", 0.1, 2.0, tick=0.5)


class Rig:
    def __init__(self, tmp_path, **kw):
        self.path = str(tmp_path / "ledger.db"); self.ex = FakeExchange(**kw); self.alerts = []; self.t = T0; self.boot()

    def boot(self):
        """A fresh process on the same ledger file."""
        self.x = Executor(self.ex, Ledger(self.path), [A, B, C], alert=lambda *a: self.alerts.append(a))

    def tick(self, *signals, dt=STEP, data_age=0):
        self.t += dt; self.ex.now = self.t
        return self.x.tick(signals, self.t, self.t - data_age)

    def enter(self, engine="btc8", side=-1, atr=1000.0, **kw):
        e = self.x.engines[engine]; self.t += STEP; self.ex.now = self.t
        self.sig = Signal(engine, "enter", self.t, side, atr if e.symbol == "BTC" else atr / 30, self.ex.prices[e.symbol])
        return self.x.tick([self.sig], self.t, self.t)

    def codes(self): return [c for _, c, _ in self.alerts]

    def ok(self, *open_engines):
        """The exchange really holds what we think, and every contract has exactly one stop."""
        for k in ("btc8", "btc1", "eth8"):
            p = self.ex.engine_position(k)
            assert p == self.x.led.position(k), k
            assert self.ex.engine_stops(k) == abs(p), f"{k}: {p} held, {self.ex.engine_stops(k)} protected"
            assert bool(p) == (k in open_engines), k


@pytest.fixture
def rig(tmp_path): return Rig(tmp_path)


# ---- normal life
def test_entry_is_protected_in_the_same_run(rig):
    assert rig.enter(); rig.ok("btc8")
    stop = next(rq for rq, _ in rig.ex.orders.values() if rq.stop_price)
    assert stop.side == 1 and stop.stop_price == pytest.approx(52_000)      # short at 50k, 2 x 1000 ATR above


@pytest.mark.parametrize("engine,side", [("btc8", -1), ("btc8", 1), ("btc1", 1), ("eth8", -1), ("eth8", 1)])
def test_stop_lands_on_the_price_step_and_the_trade_stays_open(rig, engine, side):
    """Refused stops make the engine close the trade: safe, but every trade would be lost."""
    rig.ex.prices.update(BTC=50_923.02, ETH=1_641.37); assert rig.enter(engine, side, atr=1234.567); rig.ok(engine)
    assert not {"stop_refused", "order_rejected"} & set(rig.codes())


def test_exit_signal_closes_and_removes_the_stop(rig):
    rig.enter(); rig.tick(Signal("btc8", "exit", rig.t + 1)); rig.ok()


def test_exit_signal_older_than_the_position_is_ignored(rig):
    rig.enter(); rig.tick(Signal("btc8", "exit", rig.t - 10)); rig.ok("btc8")


def test_size_matches_the_simulator_formula():
    for eq, px, atr in [(10_000, 81_256.3, 1_100.15), (11_000, 2_357.595, 47.61), (5_000, 48_000, 1_600), (900, 90_000, 3_000)]:
        for s in (A, B, C):
            sleeve = eq * s.weight
            want = math.floor(min(3 * sleeve, .02 * sleeve / (s.stop_atr * atr / px)) / (s.contract_size * px) + .5)
            assert size_contracts(s, eq, px, atr) == want
    assert size_contracts(A, float("nan"), 1, 1) == size_contracts(A, 1e4, 1, 0) == size_contracts(A, -5, 1, 1) == 0


# ---- two engines, one net position (this happened in the simulator on its first day)
def test_opposite_engines_on_one_symbol_each_keep_their_own_stop(rig):
    rig.enter("btc8", -1); rig.enter("btc1", +1); rig.ok("btc8", "btc1")
    assert rig.ex.net["BTC"] == rig.x.led.position("btc8") + rig.x.led.position("btc1")
    rig.ex.move("BTC", 46_900)                                              # the long's stop, 3 x 1000 below
    rig.tick(); rig.ok("btc8"); assert "mismatch" not in rig.codes()


# ---- our server goes down
def test_stop_works_while_we_are_dead(rig):
    rig.enter(); before = len(rig.ex.log); rig.ex.move("BTC", 52_500)
    assert rig.ex.net["BTC"] == 0 and len(rig.ex.log) == before             # closed with no call from us
    rig.boot(); rig.tick(dt=2 * 3600); rig.ok()


@pytest.mark.parametrize("n", range(1, 5))
@pytest.mark.parametrize("kind", ["crash_before", "crash_after"])
def test_crash_around_every_order_we_send(rig, n, kind):
    rig.ex.faults = [("submit", None)] * (n - 1) + [("submit", kind)]
    crashed = False
    for step in (lambda: rig.enter(), lambda: rig.tick(Signal("btc8", "exit", rig.t + 1)), lambda: rig.enter()):
        try: step()
        except Crash: crashed = True; rig.boot()
        rig.tick(dt=60); rig.ok(*(["btc8"] if rig.ex.engine_position("btc8") else []))
    assert crashed


def test_a_dead_process_cannot_hold_the_lock_for_ever(rig):
    rig.enter(); rig.x.led.set("lease", dict(owner="dead", until=rig.t + 600))
    assert not rig.tick(dt=60); assert rig.tick(dt=600); rig.ok("btc8")


# ---- entry fills but the stop is refused
def test_refused_stop_is_retried(rig):
    rig.ex.faults = [("submit", None), ("submit", "reject")]; rig.enter(); rig.ok("btc8")


def test_position_is_closed_if_the_stop_keeps_being_refused(rig):
    rig.ex.faults = [("submit", None)] + [("submit", "reject")] * 3
    rig.enter(); rig.ok(); assert "stop_refused" in rig.codes()


def test_price_already_through_the_stop_closes_the_position(rig):
    fill = rig.ex._fill
    def gap(cid, q): fill(cid, q); rig.ex.prices["BTC"] = 53_000
    rig.ex._fill = lambda cid, q: (gap if len(rig.ex.orders) == 1 else fill)(cid, q)
    rig.enter(); rig.ok()


# ---- the same signal twice
def test_same_signal_never_trades_twice(rig):
    rig.enter(); s = rig.sig; pos = rig.ex.net["BTC"]
    for _ in range(3): rig.x.tick([s, s], rig.t, rig.t)
    assert rig.ex.net["BTC"] == pos
    rig.ex.move("BTC", 52_500); rig.x.tick([s], rig.t, rig.t); rig.ok()     # stopped out: the old signal must not re-enter


def test_second_runner_is_locked_out(rig):
    rig.enter(); rig.x.led.set("lease", dict(owner="other", until=rig.t + 600)); n = len(rig.ex.log)
    assert not rig.tick(dt=1) and len(rig.ex.log) == n


# ---- partial fills
def test_partial_entry_gets_a_matching_stop(rig):
    rig.ex.faults = [("submit", "partial")]; rig.enter(); got = abs(rig.ex.net["BTC"])
    rig.ok("btc8"); rig.tick(); rig.ok("btc8")
    assert abs(rig.ex.net["BTC"]) == got                                    # the unfilled rest is cancelled, not chased


def test_partial_exit_stays_protected_then_finishes(rig):
    rig.enter(); rig.ex.faults = [("submit", "partial")]; rig.tick(Signal("btc8", "exit", rig.t + 1))
    rig.ok("btc8"); rig.tick(); rig.ok()


# ---- connection drops mid-order
@pytest.mark.parametrize("kind", ["lost_reply", "lost_request"])
def test_lost_reply_never_doubles_or_drops_an_order(rig, kind):
    rig.ex.faults = [("submit", kind)]; rig.enter(); rig.ok("btc8")
    assert sum(c.startswith("btc8") and rq.stop_price is None for c, (rq, _) in rig.ex.orders.items()) == 1
    rig.ex.faults = [("submit", kind), ("cancel", kind)]; rig.tick(Signal("btc8", "exit", rig.t + 1)); rig.tick(); rig.ok()


def test_accepted_order_that_is_slow_to_appear(rig):
    rig.ex.faults = [("submit", "lost_reply")]; rig.ex.hidden = {f"btc8:{T0 + STEP}": T0 + STEP + 50}
    assert not rig.enter(); assert "order_unconfirmed" in rig.codes(); assert rig.tick(dt=60); rig.ok("btc8")


@pytest.mark.parametrize("kind", ["hidden", "late"])
@pytest.mark.parametrize("which", ["entry", "stop", "exit"])
def test_order_that_surfaces_later(rig, kind, which):
    """The exchange took it, but for a while says it has never heard of it."""
    if which == "exit": rig.enter()
    rig.ex.faults = [("submit", None)] * (which == "stop") + [("submit", kind)] + [("submit", "lost_request")] * 2 * (kind == "late")
    rig.tick(Signal("btc8", "exit", rig.t + 1)) if which == "exit" else rig.enter()
    rig.ex.deliver(); rig.tick(dt=60); rig.tick(dt=60)
    rig.ok(*([] if which == "exit" else ["btc8"])); assert "overshoot" not in rig.codes()


def test_duplicate_refusal_for_an_order_that_worked(rig):
    rig.ex.faults = [("submit", "echo"), ("submit", "echo")]; assert rig.enter(); rig.ok("btc8")


def test_order_invisible_for_longer_than_we_assume(rig):
    """Breaks our own assumption (visible_within). It must still end protected, not forgotten."""
    rig.ex.faults = [("submit", "lost_reply")]; rig.ex.hidden = {f"btc8:{T0 + STEP}": T0 + STEP + 600}
    rig.enter(); rig.tick(dt=200); rig.tick(dt=200); assert "mismatch" in rig.codes()
    rig.tick(dt=300); rig.tick(dt=60); rig.ok("btc8")


def test_unanswered_exit_is_not_sent_under_a_second_id(rig):
    rig.enter(); rig.ex.faults = [("submit", "late")] + [("submit", "lost_request")] * 5
    rig.tick(Signal("btc8", "exit", rig.t + 1)); rig.tick()
    rig.ex.deliver(); rig.tick(); rig.ok(); assert "overshoot" not in rig.codes()


def test_each_entry_gets_its_stop_before_the_next_entry_goes_out(rig):
    rig.ex.faults = [("submit", None), ("submit", None), ("submit", "crash_before")]; t = rig.t + STEP
    with pytest.raises(Crash): rig.tick(Signal("btc8", "enter", t, -1, 1000.0, 50_000.0), Signal("eth8", "enter", t, 1, 30.0, 1600.0))
    assert rig.ex.engine_position("btc8") and rig.ex.engine_stops("btc8") == abs(rig.ex.engine_position("btc8"))


def test_outage_right_after_the_entry_alerts_and_recovers(rig):
    rig.ex.faults = [("submit", None), ("submit", "down")]
    assert not rig.enter(); assert "unprotected" in rig.codes()
    rig.tick(); rig.ok("btc8")


def test_unknown_stop_with_price_already_past_it_closes(rig):
    rig.ex.faults = [("submit", None)] + [("submit", "lost_request")] * 3; assert not rig.enter()
    rig.ex.move("BTC", 53_000); assert not rig.tick(dt=60); assert rig.tick(dt=90); rig.ok()


def test_failed_exit_leaves_the_stop_in_place(rig):
    rig.enter(); rig.ex.faults = [("submit", "reject")]; rig.tick(Signal("btc8", "exit", rig.t + 1))
    rig.ok("btc8"); assert "exit_refused" in rig.codes(); rig.tick(); rig.ok()


def test_exit_and_stop_both_filling_is_put_right(rig):
    rig.enter(); real = rig.ex.cancel
    def race(cid): rig.ex.move("BTC", 52_500); return real(cid)
    rig.ex.cancel = race; rig.tick(Signal("btc8", "exit", rig.t + 1)); rig.ex.cancel = real
    rig.tick(); rig.ok(); assert "overshoot" in rig.codes()


def test_entry_that_never_arrives_is_dropped_not_sent_late(rig):
    rig.ex.faults = [("submit", "lost_request")] * 3; rig.enter()
    rig.ex.faults = [("submit", "lost_request")] * 3; rig.tick(); rig.tick(dt=3600); rig.ok(); assert "entry_lost" in rig.codes()


# ---- records and exchange disagree
def test_unexplained_position_blocks_entries_and_is_not_traded_away(rig):
    rig.ex.net["ETH"] = 4; rig.enter(); assert "mismatch" in rig.codes() and rig.ex.net == {"ETH": 4}
    rig.ex.net["ETH"] = 0; rig.enter(); rig.ok("btc8")


def test_unknown_open_order_blocks_entries(rig):
    from hf_trading_bot.apex_exec import OrderRequest
    rig.ex.submit(OrderRequest("typed-by-hand", "BTC", -1, 1, 40_000.0)); rig.enter()
    assert "mismatch" in rig.codes() and not rig.ex.net


# ---- bad data
def test_stale_prices_block_entries_but_keep_stops(rig):
    rig.enter(); s = Signal("eth8", "enter", rig.t, 1, 30.0, 1600.0)
    rig.tick(s, data_age=3 * 3600); rig.ok("btc8"); assert "stale_data" in rig.codes()


def test_late_signal_is_skipped(rig): rig.tick(Signal("btc8", "enter", rig.t - 7200, -1, 1000.0, 50_000.0)); rig.ok()


def test_absurd_size_is_blocked(rig):
    rig.tick(Signal("btc8", "enter", rig.t + STEP, -1, 0.5, 5.0)); rig.ok(); assert "size_blocked" in rig.codes()


# ---- loss limits and the kill switch
def test_half_risk_at_25_and_close_everything_at_35(rig):
    rig.tick(); full = size_contracts(A, 7_400, 50_000, 1000.0)
    rig.ex.cash = 7_400; rig.enter(); assert abs(rig.ex.net["BTC"]) == size_contracts(A, 7_400, 50_000, 1000.0, .5) < full
    rig.ex.cash -= 1_200; rig.tick(); rig.ok(); assert "halted" in rig.codes()
    rig.ex.cash = 20_000; rig.enter(); rig.ok()                             # stays off until a human says so
    rig.x.resume(); rig.enter(); rig.ok("btc8")


def test_one_bad_equity_reading_does_not_liquidate(rig):
    rig.enter(); rig.ex.fake_equity = [100.0]; rig.tick(); rig.ok("btc8"); assert "halted" not in rig.codes()


@pytest.mark.parametrize("junk", [0, -5, float("nan"), None])
def test_unreadable_equity_blocks_entries_not_exits(rig, junk):
    rig.enter(); rig.ex.fake_equity = [junk] * 4
    rig.tick(Signal("btc8", "exit", rig.t + 1), Signal("eth8", "enter", rig.t + STEP, 1, 30.0, 1600.0)); rig.ok()


def test_withdrawal_is_not_a_drawdown(rig):
    rig.enter(); rig.ex.cash -= 5_000; rig.x.record_transfer(-5_000); rig.tick(); rig.ok("btc8")


def test_kill_switch_closes_everything_and_stays_off(rig):
    rig.enter("btc8"); rig.enter("eth8", 1); rig.x.kill(); rig.boot(); rig.tick(); rig.ok()
    rig.enter(); rig.ok()


def test_kill_switch_works_when_the_exchange_comes_back(rig):
    rig.enter(); rig.x.kill(); rig.ex.online = False; assert not rig.tick()
    rig.ex.online = True; rig.tick(); rig.ok()


# ---- alerts
def test_broken_alert_channel_does_not_stop_trading(rig):
    def boom(*_): raise RuntimeError("phone is off")
    rig.x._sink = boom; rig.ex.faults = [("submit", None), ("submit", "reject")]; rig.enter(); rig.ok("btc8")


def test_long_outage_alerts_once(rig):
    rig.enter(); rig.ex.online = False
    for _ in range(8): rig.tick()
    assert rig.codes().count("exchange_unreachable") == 1; rig.ex.online = True; rig.tick(); rig.ok("btc8")


# ---- a stop that goes off but does not fill (Coinbase has only stop-limit orders)
@pytest.mark.parametrize("crash", [60_000, 60_001])         # 60,001: half of it fills on the way
def test_stop_jumped_over_is_closed_at_market(rig, crash):
    rig.ex.stop_width = 0.05; rig.enter(); rig.ex.move("BTC", crash); assert rig.ex.engine_position("btc8")
    rig.t += 60; rig.ex.now = rig.t; rig.x.tick([], rig.t, None); rig.ok(); assert "stop_stuck" in rig.codes()


def test_normal_stop_needs_no_rescue(rig):
    rig.ex.stop_width = 0.05; rig.enter(); rig.ex.move("BTC", 52_500); rig.tick(); rig.ok(); assert "stop_stuck" not in rig.codes()


def test_rescue_waits_until_the_stuck_stop_is_really_gone(rig):
    """Selling at market while the old stop may still fill would sell twice."""
    rig.ex.stop_width = 0.05; rig.enter(); rig.ex.move("BTC", 60_000); n = len(rig.ex.orders)
    rig.ex.faults = [("cancel", "lost_request")]; assert not rig.tick(); assert len(rig.ex.orders) == n
    rig.tick(dt=60); rig.ok(); assert rig.ex.net["BTC"] == 0


def test_stuck_stop_fills_just_before_the_rescue(rig):
    rig.ex.stop_width = 0.05; rig.enter(); rig.ex.move("BTC", 60_000); real = rig.ex.cancel
    def late(cid): rig.ex.move("BTC", 53_000); return real(cid)
    rig.ex.cancel = late; rig.tick(); rig.ok(); assert rig.ex.net["BTC"] == 0


def test_the_quick_look_takes_no_signals_and_raises_no_price_alarm(rig):
    rig.t += STEP; rig.ex.now = rig.t; rig.x.tick([Signal("btc8", "enter", rig.t, -1, 1000.0, 50_000.0)], rig.t, None)
    assert not rig.ex.orders and "stale_data" not in rig.codes()


def test_market_order_still_working_means_run_again_soon(rig):
    rig.ex.faults = [("submit", "partial")]; assert not rig.enter(); assert rig.tick(dt=60)


def test_leftover_stop_means_run_again_soon(rig):
    rig.enter(); rig.ex.faults = [("cancel", "lost_request")] * 9
    assert not rig.tick(Signal("btc8", "exit", rig.t + 1)); assert rig.ex.net["BTC"] == 0 and rig.ex.engine_stops("btc8")
    rig.ex.faults = []; assert rig.tick(dt=60); rig.ok()
