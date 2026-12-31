"""The clock: looks for a kill command every few seconds, trades every quarter hour, retries within a minute when unsure."""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .executor import Executor
from .phone import KILL_WORDS, Phone
from .signals import run_once

log = logging.getLogger(__name__)
QUARTER, AFTER, RETRY, LOOK, POLL = 900, 90, 60, 60, 15      # run 90s past each quarter, once the bar has settled
DEAF_AFTER = 30 * 60
DEAF, MUTE = "the engine cannot hear your phone", "the engine cannot send alerts to your phone"
try:
    ET = ZoneInfo("America/New_York")
except ZoneInfoNotFoundError:                       # Windows without the tzdata package
    ET = timezone(timedelta(hours=-5))              # only the morning message uses this; an hour late in summer


class Runner:
    def __init__(self, executor: Executor, feed: Callable, phone: Phone):
        self.x, self.feed, self.phone, self.led = executor, feed, phone, executor.led
        self.next_run = 0                           # run at once when started
        self.next_look = 0
        self.heard = None
        self.reply_after = self.report_at = 0

    def step(self, now: int) -> None:
        """Call every POLL seconds. Nothing that goes wrong in here may end the loop."""
        self._listen(now)
        if now >= self.next_run:
            try:
                ok = run_once(self.x, self.feed, now)
            except Exception as e:                  # a bug must not leave the engine dead and silent
                log.exception("run failed"); ok = False
                self._quiet(self.x.alert, "critical", "engine_error", f"{type(e).__name__}: {e}")
            self._quiet(self._count, now, ok)
            self.next_run = (now // QUARTER + 1) * QUARTER + AFTER if ok else now + RETRY
            self._quiet(self._news)
            self.report_at = now
            self._quiet(self._daily, now)
            if ok:
                if self._quiet(self.phone.ntfy.silence_alarm):
                    self.led.set("phone:mute", None)
                else:
                    self._cannot_send(now)
            self.next_look = now + LOOK
        elif now >= self.next_look and any(self.led.position(k) for k in self.x.engines):
            self.next_look = now + LOOK
            try:                                    # a stop that went off without filling cannot wait a quarter hour
                fine = self.x.tick([], now, None)
            except Exception as e:
                log.exception("look failed"); fine = False
                self._quiet(self.x.alert, "critical", "engine_error", f"{type(e).__name__}: {e}")
            if not fine:
                self.next_run = min(self.next_run, now + RETRY)
            self._quiet(self._news)
        if now >= self.report_at:                   # every minute until the phone has been told it is closed
            self._quiet(self._kill_report, now); self.report_at = now + RETRY
        if not self._quiet(self.phone.flush, now):
            self._cannot_send(now)

    def forever(self) -> None:                      # pragma: no cover
        while True:
            self.step(int(time.time())); time.sleep(POLL)

    def _quiet(self, f: Callable, *a) -> bool:
        try:
            f(*a); return True
        except Exception as e:
            log.warning("%s failed: %s", getattr(f, "__name__", f), e); return False

    def _cannot_send(self, now: int) -> None:
        """Reading can work while sending is refused (ntfy's daily limit does exactly that), so watch both."""
        if self.led.get("phone:mute") is None:
            self.led.set("phone:mute", now)

    def _pause_if_cut_off(self, now: int, deaf: bool) -> None:
        mute = self.led.get("phone:mute")
        why = DEAF if deaf else MUTE if mute is not None and now - mute >= DEAF_AFTER else None
        was = self.led.get("no_entries")
        if why and not was:
            self.led.set("no_entries", why)
            self.x.alert("critical", "deaf", f"No new trades: {why}.")
        elif not why and was in (DEAF, MUTE):
            self.led.set("no_entries", None)

    # ---------------------------------------------------------------- phone -> engine
    def _listen(self, now: int) -> None:
        self.x.now = now
        try:
            cmds = self.phone.commands(now)
        except Exception as e:
            log.warning("cannot reach the command topic: %s", e)
            self.heard = self.heard if self.heard is not None else now
            cmds = self.led.get("phone:pending", [])
        else:
            self.heard = now
        self._pause_if_cut_off(now, now - self.heard >= DEAF_AFTER)
        cmds = list(dict.fromkeys(cmds))                # five impatient taps get one answer
        for c in cmds:
            if c in KILL_WORDS:
                if not self.led.get("halted"):
                    self.x.kill("kill button on your phone")
                self.led.set("kill:report", True); self.next_run = now      # act now, not at the next quarter
        if cmds:                                        # kills are recorded above; only unanswered questions stay pending
            self.phone.keep([c for c in cmds if c not in KILL_WORDS])
        if now < self.reply_after:
            return
        unanswered = []
        for c in cmds:
            sent = True
            if c == "kill?" and not KILL_WORDS & set(cmds):
                sent = self._quiet(lambda: self.phone.ntfy.send("Close everything?", "This closes every position at the market price and turns the engine off.", "critical", confirm=True))
            elif c == "status":
                sent = self._quiet(lambda: self.phone.ntfy.send("Status", self.status()))
            elif c not in KILL_WORDS | {"kill?", "status"}:
                self._quiet(lambda: self.phone.ntfy.send("Didn't understand that", "Send  kill  or  status.", "warning"))
            if not sent:
                unanswered.append(c)
        if cmds:
            self.phone.keep(unanswered)
        if unanswered:
            self.reply_after = now + RETRY; self._cannot_send(now)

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

    def _count(self, now: int, ok: bool) -> None:
        """Uptime, for judging a trial: healthy runs, retries, and the longest stretch without a healthy run."""
        s = self.led.get("runs") or dict(ok=0, bad=0, first=now, last=now, gap=0)
        if ok:
            s.update(ok=s["ok"] + 1, gap=max(s["gap"], now - s["last"]), last=now)
        else:
            s["bad"] += 1
        self.led.set("runs", s)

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
