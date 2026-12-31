"""The no-money trial: the real engine, live Coinbase prices, pretend orders, alerts on the phone.

    python -m hf_trading_bot.apex_exec.trial run         the trial itself; leave the window open
    python -m hf_trading_bot.apex_exec.trial practice    open two pretend trades now, to try the alerts and the kill button
    python -m hf_trading_bot.apex_exec.trial report      how it is going
    python -m hf_trading_bot.apex_exec.trial resume      turn it back on after a kill
"""
from __future__ import annotations

import logging
import logging.handlers
import os
import socket
import sys
import time
from datetime import datetime

from . import phone as ph
from .coinbase_read import CoinbaseRead
from .executor import Executor
from .ledger import Ledger
from .paper import PaperExchange
from .runner import POLL, Runner
from .signals import ENGINES, _group
from .types import Signal

HOME = os.environ.get("APEX_HOME", os.getcwd())


class TrialNtfy(ph.Ntfy):
    label = "TRIAL"

    def send(self, title, body, *a, **k):               # nobody may ever mistake these for real money
        super().send(f"[{self.label}] {title}", body, *a, **k)


def _file(name: str) -> str:
    return os.path.join(HOME, name)


def build(kind: str = "trial", reader: CoinbaseRead | None = None, ntfy: ph.Ntfy | None = None, clock=time.time) -> Runner:
    reader = reader or CoinbaseRead(clock=clock)
    if ntfy is None:
        base = ph.load(_file("apex_phone.json")); ntfy = TrialNtfy(**base.__dict__)
        ntfy.label = "PRACTICE" if kind == "practice" else "TRIAL"
    led = Ledger(_file(f"{kind}.db"))
    x = Executor(PaperExchange(_file(f"{kind}.db"), reader, clock=clock), led, [e for e, _ in ENGINES.values() if not e.paper_only])
    return Runner(x, reader.feed, ph.Phone(led, ntfy))


def open_practice_trades(r: Runner, now: int) -> None:
    """One pretend short in each coin, sized and protected by the same code as real signals."""
    if r.led.orders():
        return
    signals = []
    for key in ("btc_8h_ls", "eth_8h_ls"):
        spec, rules = ENGINES[key]; bars = r.feed(spec.symbol); g = _group(bars, rules.hours, now)[-15:]
        atr = sum(max(b[1] - b[2], abs(b[1] - a[3]), abs(b[2] - a[3])) for a, b in zip(g, g[1:])) / (len(g) - 1)
        signals.append(Signal(key, "enter", now, -1, atr, bars[-1].c))
    r.x.tick(signals, now, now)


def report(kind: str = "trial") -> str:
    if not os.path.exists(_file(f"{kind}.db")):
        return "The trial has not been started yet."
    led = Ledger(_file(f"{kind}.db")); ex = PaperExchange(_file(f"{kind}.db"), CoinbaseRead()); ex.look_only = True; s = led.get("runs") or {}
    out = [f"ENGINE OFF: {led.get('halted')}" if led.get("halted") else "Engine on."]
    try:
        e, start = ex.equity(), ex._get("start"); out.append(f"Pretend account ${e:,.2f} ({e / start - 1:+.2%} since the start)")
    except Exception as err:
        out.append(f"Pretend account: prices not available ({err})")
    out.append(f"Fees ${ex._get('fees', 0.0):,.2f}, funding paid ${ex._get('funding', 0.0):,.2f}")
    if s:
        days = (s["last"] - s["first"]) / 86400
        out.append(f"Running {days:.1f} days: {s['ok']} healthy runs, {s['bad']} that had to be retried, longest silence {s['gap'] / 60:.0f} minutes")
    for o in led.orders():
        if o["filled"]:
            out.append(f"  {datetime.fromtimestamp(o['created']):%b %d %H:%M}  {o['engine']:13} {o['role']:5} {'buy ' if o['side'] > 0 else 'sell'} {o['filled']} at {o['avg_price']:,.2f}")
    if not any(o["filled"] for o in led.orders()):
        out.append("No trades yet. Normal: the engines often wait days for a signal.")
    n = {r["code"]: r["c"] for r in led.db.execute("select code, count(*) c from alerts where code!='trade' group by code")}
    out.append("Problems seen: " + (", ".join(f"{k} x{v}" for k, v in n.items()) or "none"))
    return "\n".join(out)


def _stay_awake() -> None:
    """Ask Windows not to sleep while this window is open."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)


def _only_one_window(port: int = 47391) -> socket.socket | None:
    """Two copies would fight over the same records. The system frees this by itself if we crash."""
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", port)); s.listen(1); return s
    except OSError:
        s.close(); return None


def main(argv: list[str]) -> int:
    cmd = argv[0] if len(argv) == 1 else ""
    if cmd == "report":
        print(report()); return 0
    if cmd == "resume":
        r = build(); r.x.resume(); print("The trial engine is back on. It opens trades again at the next signal."); return 0
    if cmd not in ("run", "practice"):
        print(__doc__); return 2
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.handlers.RotatingFileHandler(_file("trial.log"), maxBytes=2_000_000, backupCount=3, encoding="utf-8")])
    lock = _only_one_window()
    if lock is None:
        print("The trial or the practice is already running in another window. Close that one first."); return 0
    kind = "practice" if cmd == "practice" else "trial"
    if kind == "practice" and os.path.exists(_file("practice.db")):
        os.remove(_file("practice.db"))                 # every practice starts fresh; the trial's records are never touched
    r = build(kind); _stay_awake(); now = int(time.time())
    print(f"APEX {kind.upper()} - pretend money only. No real order can be sent.\nLeave this window open. Press Ctrl+C to stop.\n")
    if cmd == "practice":
        open_practice_trades(r, now)
    shown = 0
    try:
        while True:
            now = int(time.time()); r.step(now)
            if now - shown >= 900:
                print(f"{datetime.now():%b %d %H:%M}  " + r.status().replace("\n", " | "), flush=True); shown = now
            if cmd == "practice" and r.led.get("halted") and r.led.get("kill:report") is False:
                r._quiet(r.phone.ntfy.cancel_silence_alarm)
                print("\nPractice finished: the kill button closed everything. You can close this window."); return 0
            time.sleep(POLL)
    except KeyboardInterrupt:
        r._quiet(r.phone.ntfy.cancel_silence_alarm)
        print("\nStopped. When you start it again it checks what the market did in the meantime."); return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
