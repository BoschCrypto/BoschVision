"""Alerts, the kill switch and the clock, end to end over real HTTP."""
import os
import subprocess
import sys

import pytest

from hf_trading_bot.apex_exec import ENGINES, Bar, Executor
from hf_trading_bot.apex_exec.ledger import Ledger
from hf_trading_bot.apex_exec.phone import DAILY_CAP, SILENT_AFTER, Ntfy, Phone
from hf_trading_bot.apex_exec.runner import POLL, Runner
from hf_trading_bot.apex_exec.signals import HOUR
from tests.apex_fake_exchange import Crash, FakeExchange
from tests.fake_ntfy import FakeNtfy
from tests.test_apex_signals import trending

BARS = trending(-1)
T = BARS[-1].t + HOUR + 90


class World:
    def __init__(self, tmp_path):
        self.net = FakeNtfy(); self.path = str(tmp_path / "l.db"); self.t = self.net.now = T
        self.ex = FakeExchange(prices={"BTC": BARS[-1].c, "ETH": BARS[-1].c / 30}); self.live = True; self.boot()

    def feed(self, symbol):
        bars, last = [b for b in BARS if b.t + HOUR <= self.t], BARS[-1]                                    # the downtrend goes flat and time moves on
        while bars[-1].t + 2 * HOUR <= self.t: bars.append(last._replace(t=bars[-1].t + HOUR, o=last.c))
        return bars

    def boot(self):
        led = Ledger(self.path); led.db.execute("PRAGMA synchronous=OFF")
        self.x = Executor(self.ex, led, [e for e, _ in ENGINES.values()])
        self.r = Runner(self.x, self.feed, Phone(led, Ntfy("alerts", "cmd", self.net.url, timeout=2)))

    def go(self, seconds=0):
        end = self.t + seconds
        while True:
            self.net.now = self.ex.now = self.t
            if self.live: self.r.step(self.t)
            if self.t >= end: return self
            self.t += POLL

    def tap(self, text): self.net.add(topic="cmd", message=text)
    def titles(self): return [m["title"] for m in self.net.on_phone()]
    def flat(self): return not any(self.ex.net.values()) and not self.ex_open()
    def ex_open(self): return [c for c, (_, v) in self.ex.orders.items() if v.status == "OPEN"]


@pytest.fixture
def w(tmp_path): return World(tmp_path)


def test_trades_reach_the_phone_with_buttons(w):
    w.go(); assert w.ex.net["BTC"] < 0
    m = next(m for m in w.net.on_phone() if m["title"].startswith("Opened short: btc_8h_ls"))
    assert [a["label"] for a in m["actions"]] == ["Close everything", "Status"]


def test_kill_word_closes_everything_within_seconds(w):
    w.go(120); w.tap("Kill "); w.go(POLL)
    assert w.flat() and "Everything is closed" in w.titles()
    n = len(w.ex.orders); w.go(4 * HOUR); assert w.flat() and len(w.ex.orders) == n      # and it stays off


def test_button_asks_first_so_a_stray_tap_does_nothing(w):
    w.go(60); w.tap("kill?"); w.go(300); assert not w.flat() and "Close everything?" in w.titles()
    yes = next(m for m in w.net.on_phone() if m["title"] == "Close everything?")["actions"]
    assert len(yes) == 1; w.tap(yes[0]["body"]); w.go(POLL); assert w.flat()


def test_kill_pressed_while_the_engine_was_down(w):
    w.go(60); w.live = False; w.go(60); w.tap("kill"); w.go(3 * HOUR); assert not w.flat()
    w.live = True; w.boot(); w.go(); assert w.flat()


def test_kill_survives_a_crash_halfway(w):
    w.go(60); w.tap("kill"); w.ex.faults = [("submit", "crash_before")]
    with pytest.raises(Crash): w.go(POLL)
    w.boot(); w.go(); assert w.flat()


def test_kill_heard_but_crashed_before_acting(w):
    w.go(60); w.tap("kill")
    def die(*_): raise Crash("kill")
    w.x.kill = die
    with pytest.raises(Crash): w.go(POLL)
    w.boot(); w.go(); assert w.flat()


def test_kill_while_the_exchange_is_down_never_claims_success(w):
    w.go(60); w.ex.online = False; w.tap("kill"); w.go(120)
    assert "NOT closed yet" in w.titles() and "Everything is closed" not in w.titles()
    w.ex.online = True; w.go(60); assert w.flat() and "Everything is closed" in w.titles()


def test_kill_reports_a_position_the_engine_does_not_own(w):
    w.go(60); w.ex.net["ETH"] += 7; w.tap("kill"); w.go(POLL)
    assert "Everything is closed" not in w.titles()
    assert "7" in next(m for m in w.net.on_phone() if m["title"] == "NOT closed yet")["message"]


def test_phone_can_never_switch_it_back_on(w):
    w.go(60); w.tap("kill"); w.go(POLL)
    for c in ("resume", "start", "on", "unkill", ""): w.tap(c)
    w.go(HOUR); assert w.flat() and w.x.led.get("halted")


def test_old_commands_are_ignored_on_first_start_and_not_replayed(w):
    w.net.now = T - 600; w.net.add(topic="cmd", message="kill"); w.go(60); assert not w.flat()
    w.tap("kill"); w.go(POLL); assert w.flat(); w.x.resume(); w.boot(); w.go(60); assert not w.x.led.get("halted")


def test_no_new_trades_while_the_kill_switch_cannot_be_heard(w):
    w.t = T - 45 * 60; w.r.next_run = T; w.net.down = True; w.go(60 * 60)      # deaf for 45 min when a fresh signal arrives
    assert not w.ex.orders; w.net.down = False; w.go(60); assert "Lost contact with your phone" in w.titles()


def test_the_same_signal_is_traded_when_the_kill_switch_works(w):
    w.t = T - 45 * 60; w.r.next_run = T; w.go(60 * 60); assert w.ex.net["BTC"] < 0


def test_alerts_wait_for_the_network_and_are_not_lost(w):
    w.net.down = True; w.go(20 * 60); assert not w.titles() and w.ex.net["BTC"] < 0 and w.x._uncovered("btc_8h_ls") == 0
    w.net.down = False; w.go(POLL)
    m = [m for m in w.net.on_phone() if m["title"].startswith("Opened short")]; assert len(m) == 2 and "min ago" in m[0]["message"]


def test_silence_alarm_goes_off_only_if_the_engine_dies(w):
    w.go(3 * HOUR); assert "ENGINE IS SILENT" not in w.titles()
    w.live = False; w.go(SILENT_AFTER + 900); assert w.titles().count("ENGINE IS SILENT") == 1


def test_a_run_that_never_succeeds_also_sets_off_the_silence_alarm(w):
    w.go(60); w.ex.online = False; w.go(SILENT_AFTER + 900); assert "ENGINE IS SILENT" in w.titles()


def test_a_bug_in_the_engine_is_reported_and_retried(w):
    real = w.x.tick
    def broken(*a): raise ZeroDivisionError("oops")
    w.x.tick = broken; w.go(); assert "Engine error" in w.titles(); w.x.tick = real; w.go(60); assert w.ex.net["BTC"] < 0


def test_a_bad_day_does_not_use_up_the_message_allowance(w):
    w.go(); w.x._uncovered = lambda k: 3; w.x._new_order = lambda *a, **k: None      # unprotected all day, retried every minute
    w.go(8 * HOUR); sent = len([m for m in w.net.msgs if m["topic"] == "alerts"])
    assert 20 < w.titles().count("Position without a stop") < 40 and sent < 250 / 3


def test_flood_is_summarised(w):
    for i in range(40): w.x.alert("warning", "order_rejected", f"order {i}")
    w.go(); assert len(w.titles()) < 12 and "More alerts" in w.titles()


def test_critical_still_gets_through_when_the_daily_cap_is_reached(w):
    w.x.led.set("phone:budget", [T // 86400, DAILY_CAP]); w.x.alert("warning", "stale_data", "a"); w.x.alert("critical", "mismatch", "b"); w.go()
    assert "Records don't match the exchange" in w.titles() and "Prices are old" not in w.titles()


def test_the_35_percent_limit_is_confirmed_too(w):
    w.go(60); w.ex.cash -= 5_000; w.go(15 * 60); assert w.flat() and "Engine stopped" in w.titles() and "Everything is closed" in w.titles()


def test_status_and_morning_message(w):
    w.go(60); w.tap("status"); w.go(POLL); s = [m for m in w.net.on_phone() if m["title"] == "Status"][-1]["message"]
    assert "Engine on" in s and "btc_8h_ls: short" in s and "stop in place" in s and "Account $" in s
    w.go(24 * HOUR); assert w.titles().count("Good morning") in (1, 2)


def test_status_admits_a_missing_stop(w):
    w.go(60); w.x.led.db.execute("update orders set status='CANCELED' where role='stop'"); assert "WITHOUT A STOP" in w.r.status()


def test_used_up_allowance_pauses_new_trades_and_kill_still_works(w):
    w.t = T - 45 * 60; w.r.next_run = w.t; w.net.full = True; w.go(60 * 60)       # found on the real service 2026-12-31
    assert not w.ex.orders and "cannot send" in w.x.led.get("no_entries")
    w.net.full = False; w.go(16 * 60); assert not w.x.led.get("no_entries") and "Lost contact with your phone" in w.titles()


def test_kill_works_while_alerts_are_refused(w):
    w.go(60); w.net.full = True; w.tap("kill"); w.go(POLL); assert w.flat()
    w.net.full = False; w.go(120); assert "Everything is closed" in w.titles()


def test_a_question_is_answered_later_if_the_reply_was_refused(w):
    w.go(60); w.net.full = True; w.tap("kill?"); w.tap("status"); w.go(60); w.net.full = False; w.go(120)
    assert w.titles().count("Close everything?") == 1 and w.titles().count("Status") == 1 and not w.flat()


def test_five_impatient_taps_get_one_answer(w):
    w.go(60)
    for _ in range(5): w.tap("status")
    w.go(60); assert w.titles().count("Status") == 1


def test_starts_on_windows_which_has_no_time_zone_list():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    code = f"import sys; sys.path.insert(0, {root!r}); import hf_trading_bot.apex_exec.runner as r; print(r.ET)"
    out = subprocess.run([sys.executable, "-S", "-c", code], env=dict(os.environ, PYTHONTZPATH=""), capture_output=True, text=True)
    assert out.returncode == 0 and "UTC-05:00" in out.stdout, out.stderr


def test_a_stop_that_did_not_fill_is_closed_within_a_minute(w):
    w.go(60); w.ex.stop_width = 0.05; w.ex.move("BTC", w.ex.prices["BTC"] * 1.4); assert w.ex.net["BTC"]
    w.go(75); assert not w.ex.net["BTC"] and "Stop did not fill completely" in w.titles()


def test_a_look_that_leaves_something_open_is_repeated_within_a_minute(w):
    """The rescue closes the position but another stop cannot be cancelled: with no position left, only the retry looks again."""
    w.go(60); assert w.ex.net["BTC"]; real, calls = w.r.x.tick, []
    def tick(signals, now, data_time):
        calls.append((now, data_time)); ok = real(signals, now, data_time)
        if data_time is None and len([c for c in calls if c[1] is None]) == 1: w.r.x._want_exit("btc_8h_ls", "test"); real(signals, now, None); return False
        return ok
    w.r.x.tick = tick; w.go(150); looks = [n for n, d in calls if d is None]; runs = [n for n, d in calls if d is not None]
    assert looks and runs and runs[0] - looks[0] <= 75
