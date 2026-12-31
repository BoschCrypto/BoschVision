"""The clock: looks for a kill command every few seconds, trades every quarter hour, retries within a minute when unsure."""
from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Callable
from zoneinfo import ZoneInfo

from .executor import Executor
from .phone import KILL_WORDS, Phone
from .signals import run_once

log = logging.getLogger(__name__)
QUARTER, AFTER, RETRY, POLL = 900, 90, 60, 15      # run 90s past each quarter, once the bar has settled
DEAF_AFTER = 30 * 60
ET = ZoneInfo("America/New_York")


class Runner:
    def __init__(self, executor: Executor, feed: Callable, phone: Phone):
        self.x, self.feed, self.phone, self.led = executor, feed, phone, executor.led
        self.next_run = 0                           # run at once when started
        self.heard = None

    def step(self, now: int) -> None:
        """Call every POLL seconds. Nothing that goes wrong in here may end the loop."""
        self._listen(now)
        if now >= self.next_run:
            try:
                ok = run_once(self.x, self.feed, now)
            except Exception as e:                  # a bug must not leave the engine dead and silent
                log.exception("run failed"); ok = False
                self._quiet(self.x.alert, "critical", "engine_error", f"{type(e).__name__}: {e}")
            self.next_run = (now // QUARTER + 1) * QUARTER + AFTER if ok else now + RETRY
            self._quiet(self._news)
            self._quiet(self._kill_report, now)
            self._quiet(self._daily, now)
            if ok:
                self._quiet(self.phone.ntfy.silence_alarm)
        self._quiet(self.phone.flush, now)

    def forever(self) -> None:                      # pragma: no cover
        while True:
            self.step(int(time.time())); time.sleep(POLL)

    def _quiet(self, f: Callable, *a) -> None:
        try:
            f(*a)
        except Exception as e:
            log.warning("%s failed: %s", getattr(f, "__name__", f), e)

    # ---------------------------------------------------------------- phone -> engine
    def _listen(self, now: int) -> None:
        self.x.now = now
        try:
            cmds = self.phone.commands(now)
        except Exception as e:
            log.warning("cannot reach the command topic: %s", e)
            self.heard = self.heard if self.heard is not None else now
            if now - self.heard >= DEAF_AFTER and not self.led.get("no_entries"):
                self.led.set("no_entries", "kill switch unreachable")
                self.x.alert("critical", "deaf", "The engine cannot hear the kill switch. No new trades until it can.")
            cmds = self.led.get("phone:pending", [])
        else:
            self.heard = now
            if self.led.get("no_entries") == "kill switch unreachable":
                self.led.set("no_entries", None)
        for c in cmds:
            if c in KILL_WORDS:
                if not self.led.get("halted"):
                    self.x.kill("kill button on your phone")
                self.led.set("kill:report", True); self.next_run = now      # act now, not at the next quarter
        for c in cmds:
            if c == "kill?" and not KILL_WORDS & set(cmds):
                self._quiet(lambda: self.phone.ntfy.send("Close everything?", "This closes every position at the market price and turns the engine off.", "critical", confirm=True))
            elif c == "status":
                self._quiet(lambda: self.phone.ntfy.send("Status", self.status()))
            elif c not in KILL_WORDS | {"kill?", "status"}:
                self._quiet(lambda: self.phone.ntfy.send("Didn't understand that", "Send  kill  or  status.", "warning"))
        if cmds:
            self.phone.done()

    # ---------------------------------------------------------------- engine -> phone
    def status(self) -> str:
        out = [f"ENGINE OFF: {self.led.get('halted')}" if self.led.get("halted") else "Engine on."]
        try:
            out.append(f"Account ${self.x.ex.equity():,.2f}")
        except Exception:
            out.append("Account value: exchange not answering")
        for k in self.x.engines:
            p = self.led.position(k)
            if p:
                bare = self.x._uncovered(k)
                out.append(f"{k}: {'long' if p > 0 else 'short'} {abs(p)}, " + (f"{bare} WITHOUT A STOP" if bare else "stop in place"))
        if not any(self.led.position(k) for k in self.x.engines):
            out.append("No open positions.")
        if self.led.get("no_entries"):
            out.append(f"New trades paused: {self.led.get('no_entries')}")
        return "\n".join(out)

    def _news(self) -> None:
        for k in self.x.engines:
            p, old = self.led.position(k), self.led.get(f"news:{k}", 0)
            if p == old:
                continue
            if p and not old:
                e = self.led.orders(engine=k, role="entry")[-1]
                msg = f"Opened {'long' if p > 0 else 'short'}: {k}\n{abs(p)} contracts at {e['avg_price']:,.2f}"
            elif not p:
                last = [o for o in self.led.orders(engine=k) if o["filled"] and o["role"] != "entry"][-1]
                msg = f"Closed: {k}\n{'Stop hit' if last['role'] == 'stop' else 'Exit'} at {last['avg_price']:,.2f}"
            else:
                msg = f"Position changed: {k}\nfrom {old} to {p} contracts"
            self.led.set(f"news:{k}", p)
            self.x.alert("info", "trade", msg)

    def _kill_report(self, now: int) -> None:
        """Say 'closed' only when the exchange itself says there is nothing left."""
        halted = self.led.get("halted")
        if halted != self.led.get("halt:seen"):         # any stop, including the 35% limit, gets a confirmation
            self.led.set("halt:seen", halted); self.led.set("kill:report", bool(halted))
        if not self.led.get("kill:report"):
            return
        try:
            left = {k: v for k, v in self.x.ex.positions().items() if v}; orders = len(self.x.ex.open_orders())
        except Exception:
            left, orders = {"unknown": "exchange not answering"}, 0
        if not left and not orders:
            self.phone.ntfy.send("Everything is closed", "Checked with the exchange: no positions, no orders. The engine stays off until "
                                 "you turn it back on at the computer.", "critical", buttons=False)
            self.led.set("kill:report", False)
        elif now - self.led.get("kill:last", 0) >= 300:
            self.led.set("kill:last", now)
            self.phone.ntfy.send("NOT closed yet", f"Still open: {left or 'no positions'}, {orders} orders. Retrying every minute. "
                                 "To be certain, close it in the exchange app.", "critical")

    def _daily(self, now: int) -> None:
        """A morning message, so the buttons are always at hand and a quiet phone is never a guess."""
        t = datetime.fromtimestamp(now, ET)
        if t.hour >= 8 and self.led.get("daily") != t.date().isoformat():
            self.phone.ntfy.send("Good morning", self.status()); self.led.set("daily", t.date().isoformat())
