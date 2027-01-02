"""Phone alerts and the kill switch, over ntfy (https://ntfy.sh, a free phone app).

Two long random topic names act as passwords: one the engine writes alerts to, one it reads commands from.
Commands can only make things safer: "kill" and "status". Turning the engine back ON is not possible from
the phone, so the worst a stranger with the topic name could do is close the positions.

    python -m hf_trading_bot.apex_exec.phone setup     create the topics, print phone instructions
    python -m hf_trading_bot.apex_exec.phone test      send a real alert and wait for the button
"""
from __future__ import annotations

import json
import os
import secrets
import sys
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Optional

from .ledger import Ledger

CONFIG = os.path.expanduser("~/.apex_phone.json")
KILL_WORDS = {"kill", "stop", "close everything"}
PRIORITY = {"critical": 5, "warning": 3, "info": 2}
SILENT_AFTER = 40 * 60                 # no healthy run for this long and the phone raises the alarm by itself
REPEAT = {"critical": 15 * 60, "warning": 6 * 3600, "info": 0}
DAILY_CAP = 120                        # ntfy.sh allows 250 a day; about 96 go to the silence alarm

WORDS = {                              # code: (title, what to do)
    "unprotected": ("Position without a stop", "The engine retries every minute. If this repeats, open the exchange app and close it there."),
    "exchange_unreachable": ("Exchange not answering", "Stops already at the exchange still work. Nothing to do unless it lasts."),
    "mismatch": ("Records don't match the exchange", "No new trades until this is sorted. Look at your positions in the exchange app."),
    "halted": ("Engine stopped", "Everything is being closed. It stays off until you turn it back on at the computer."),
    "half_risk": ("Down 25% from the peak", "New trades are half size until a new high."),
    "stop_refused": ("Exchange refused the stop", "The position is being closed instead."),
    "stop_stuck": ("Stop did not fill completely", "The price jumped too fast. The engine is closing the rest at market."),
    "overshoot": ("Position flipped", "An exit and a stop both filled. The engine is closing the extra."),
    "exit_refused": ("Exit refused", "The stop is still in place. Retrying."),
    "order_unconfirmed": ("Order not confirmed", "Checking again in a minute."),
    "size_blocked": ("Trade blocked: size too big", "Nothing was sent. This should never happen, so tell Claude."),
    "equity_unreadable": ("Can't read the account value", "No new trades for now. Exits and stops still work."),
    "stale_data": ("Prices are old", "No new trades for now. Stops still work."),
    "engine_error": ("Engine error", "It keeps retrying every minute. If this repeats, press Close everything."),
    "money_moved": ("Deposit or withdrawal seen", ""),
    "deaf": ("Lost contact with your phone", "New trades are paused until alerts and the kill switch both work again."),
}


@dataclass
class Ntfy:
    alerts: str
    commands: str
    base: str = "https://ntfy.sh"
    token: Optional[str] = None
    timeout: float = 5.0

    def _open(self, req: urllib.request.Request) -> bytes:
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return r.read()

    def _button(self, label: str, command: str) -> dict:
        return dict(action="http", label=label, url=f"{self.base}/{self.commands}", method="POST", body=command, clear=False)

    def send(self, title: str, body: str, level: str = "info", confirm: bool = False, buttons: bool = True, **extra: Any) -> None:
        msg = dict(topic=self.alerts, title=title, message=body, priority=PRIORITY[level], **extra)
        if confirm:
            msg["actions"] = [self._button("YES, close everything", "kill")]
        elif buttons:
            msg["actions"] = [self._button("Close everything", "kill?"), self._button("Status", "status")]
        self._open(urllib.request.Request(self.base, data=json.dumps(msg).encode(), method="POST"))

    def silence_alarm(self) -> None:
        """Schedule 'the engine has gone silent' for later. Each healthy run pushes it back, so it only arrives if we die."""
        self.send("ENGINE IS SILENT", "No healthy run for 40 minutes: the engine, its computer or its connection is down. Stops already at "
                  "the exchange still work, but the phone kill switch may not. Use the exchange app if you want to close now.",
                  "critical", buttons=False, delay=f"{SILENT_AFTER}s", sequence_id="apex-silence")

    def cancel_silence_alarm(self) -> None:
        """For stopping on purpose. If we die instead, nobody calls this and the alarm goes off."""
        self._open(urllib.request.Request(f"{self.base}/{self.alerts}/apex-silence", method="DELETE"))

    def poll(self, since: str) -> list[dict]:
        raw = self._open(urllib.request.Request(f"{self.base}/{self.commands}/json?poll=1&since={urllib.parse.quote(since)}"))
        return [m for m in map(json.loads, raw.decode().splitlines()) if m.get("event") == "message"]


class Phone:
    """Delivery with a memory: nothing is lost if the network is down, and nothing floods if it flaps."""

    def __init__(self, ledger: Ledger, ntfy: Ntfy):
        self.led, self.ntfy = ledger, ntfy

    def flush(self, now: int) -> None:
        """Send what the executor recorded. Runs after the trading work, never during it."""
        rows = self.led.db.execute("select * from alerts where n>? order by n", (self.led.get("phone:upto", 0),)).fetchall()
        due, seen = [], set()
        for r in rows:
            key = f"phone:last:{r['code']}:{r['message']}"
            if key not in seen and now - self.led.get(key, -10**9) >= REPEAT[r["level"]]:
                due.append(r); seen.add(key)
        urgent = [r for r in due if r["level"] == "critical"]
        chosen, skipped = (due, 0) if len(due) <= 6 else (urgent[-6:], len(due) - len(urgent[-6:]))
        for r in chosen:
            if not self._spend(now, r["level"]):
                continue
            title, todo = WORDS.get(r["code"], (r["code"].replace("_", " ").capitalize(), ""))
            title = r["message"].split("\n")[0] if r["code"] == "trade" else title
            body = r["message"].split("\n", 1)[-1] if r["code"] == "trade" else f"{todo}\n\n{r['message']}".strip()
            late = f"\n(happened {(now - r['at']) // 60} min ago)" if r["at"] and now - r["at"] > 300 else ""
            self.ntfy.send(title, body + late, r["level"])          # raises if undelivered; the rest is retried next time
            self.led.set(f"phone:last:{r['code']}:{r['message']}", now)
            self.led.set("phone:upto", r["n"])
        if skipped:
            self.ntfy.send("More alerts", f"{skipped} smaller alerts piled up while the phone could not be reached.", "warning")
        if rows:
            self.led.set("phone:upto", rows[-1]["n"])

    def _spend(self, now: int, level: str) -> bool:
        day, used = now // 86400, self.led.get("phone:budget", [0, 0])
        used = used[1] if used[0] == day else 0
        self.led.set("phone:budget", [day, used + 1])
        return used < DAILY_CAP or (level == "critical" and used < DAILY_CAP + 25)

    def commands(self, now: int) -> list[str]:
        """New commands since the last look, including any sent while we were down (ntfy keeps them about 12 hours)."""
        since = self.led.get("phone:since")
        if since is None:                                           # first start: ignore anything older than now
            since = str(now); self.led.set("phone:since", since)
        out = []
        for m in self.ntfy.poll(since):
            out.append(" ".join(str(m.get("message", "")).lower().split()))
            since = m["id"]
        if out:
            self.led.set("phone:pending", self.led.get("phone:pending", []) + out)      # survive a crash before acting
            self.led.set("phone:since", since)
        return self.led.get("phone:pending", [])

    def keep(self, commands: list[str]) -> None:
        self.led.set("phone:pending", commands)


def load(path: str = CONFIG) -> Ntfy:
    with open(path) as f:
        return Ntfy(**json.load(f))


def main(argv: list[str]) -> int:
    if argv == ["setup"]:
        if os.path.exists(CONFIG):
            print(f"Already set up ({CONFIG}). Delete that file first if you really want new topics."); return 1
        cfg = dict(alerts=f"apex-alerts-{secrets.token_urlsafe(18)}", commands=f"apex-cmd-{secrets.token_urlsafe(18)}")
        with open(os.open(CONFIG, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            json.dump(cfg, f)
        print("On your phone: install 'ntfy', tap +, and subscribe to this topic. Treat it like a password.\n\n  " + cfg["alerts"]
              + "\n\nTo stop the engine by typing, also subscribe to this one and send the word  kill\n\n  " + cfg["commands"]); return 0
    if argv == ["test"]:
        n = load(); t = int(time.time()); print("Sending. Tap 'Status' on the alert within 3 minutes.")
        n.send("Test alert", "If you can read this, alerts work. Now tap Status.", "critical")
        while time.time() < t + 180:
            if any(m.get("message") == "status" for m in n.poll(str(t))):
                n.send("Button works", "The engine heard you.", "info", buttons=False)
                print(f"Button heard after {time.time() - t:.0f}s, including the time it took you to tap."); return 0
            time.sleep(3)
        print("No tap heard. Do NOT rely on the phone kill switch until this passes."); return 1
    print(__doc__); return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
