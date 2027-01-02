"""The real thing: the tested engine, connected to a real Coinbase futures account. OFF until a person switches it on.

    python -m hf_trading_bot.apex_exec.live setup        make the settings file and separate phone alerts
    python -m hf_trading_bot.apex_exec.live check        look at the account and ask Coinbase what it would accept; places nothing
    python -m hf_trading_bot.apex_exec.live run          the engine. While switched off this is a rehearsal: it reads everything, opens nothing
    python -m hf_trading_bot.apex_exec.live arm          switch real orders on (asks questions, needs a person at the keyboard)
    python -m hf_trading_bot.apex_exec.live disarm       no new trades; open ones stay protected and close by the rules
    python -m hf_trading_bot.apex_exec.live kill         close everything now and turn the engine off
    python -m hf_trading_bot.apex_exec.live resume       turn it back on after a kill
    python -m hf_trading_bot.apex_exec.live report       trades, real slippage, problems

Add or withdraw money only while no position is open. The engine then sees by itself that it is not a profit or a loss.

The Coinbase key belongs in a file on this computer, never in a chat: permission to view and trade, NOT to transfer.
"""
from __future__ import annotations

import hashlib
import json
import logging
import logging.handlers
import os
import secrets
import stat
import sys
import time
import urllib.request
from datetime import datetime
from typing import Any, Callable, Optional

from . import phone as ph
from .coinbase_orders import WIDTHS, ApiError, CoinbaseFutures, HttpTransport
from .coinbase_read import CoinbaseRead, http_get
from .executor import Executor
from .ledger import Ledger
from .runner import POLL, Runner
from .signals import ENGINES
from .trial import _only_one_window, _stay_awake
from .types import ExchangeDown, OrderRequest, UnknownOutcome

HOME = os.environ.get("APEX_HOME", os.getcwd())
PORT = 47392                           # not the trial's, so both can run on one computer
OFF = "real orders are switched off"
PHRASE = "TRADE REAL MONEY"
SPECS = [e for e, _ in ENGINES.values() if not e.paper_only]
GATES = [                              # from the go-live rules signed 2026-12-13; amend them in writing, not here
    "Gate A: emergency fund of $7,065 in place, and the 2026 Roth decided in writing?",
    "Gate B: 30 closed simulator trades, profit factor 1.3 or better, no unexplained differences?",
    "Gate C: taxes checked with a professional, margin understood, slippage measured on 5 real fills?",
    "Gate D: written answer to what you will do during 266 days below a previous high?",
    "Money rule: at least $5,000, all of it money you could lose, none borrowed or needed within 3 years?",
]


class Problem(Exception):
    """Something a person has to fix. The message is shown as it is."""


def _file(name: str) -> str:
    return os.path.join(HOME, name)


def _json(name: str) -> dict:
    try:
        with open(_file(name), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise Problem(f"{name} is missing. Run  setup  first.") from None
    except ValueError as e:
        raise Problem(f"{name} is damaged: {e}") from None


def settings() -> dict:
    s = _json("live.json"); limit = s.get("max_order_usd")
    if isinstance(limit, bool) or not isinstance(limit, (int, float)) or not limit > 0:
        raise Problem("Set max_order_usd in live.json: the most, in dollars, that one new position may be worth.")
    if not s.get("key_file") or not os.path.exists(_file(s["key_file"])):
        raise Problem(f"Coinbase key file not found: {_file(s.get('key_file') or 'coinbase_key.json')}")
    return s


class LiveNtfy(ph.Ntfy):
    label = "REHEARSAL"

    def send(self, title, body, *a, **k):
        super().send(f"[{self.label}] {title}", body, *a, **k)


class LiveRunner(Runner):
    """The tested loop, plus one rule: the switch in the records decides, every few seconds, what the adapter may send."""

    def __init__(self, x: Executor, feed: Callable, phone: ph.Phone, fingerprint: str):
        super().__init__(x, feed, phone); self.fingerprint = fingerprint; self.sync()

    @property
    def on(self) -> bool:
        return (self.led.get("armed") or {}).get("settings") == self.fingerprint       # changed limit or key: arm again

    @property
    def busy(self) -> bool:
        return any(self.led.position(k) for k in self.x.engines) or bool(self.led.orders(live=True))

    def sync(self) -> None:
        on = self.on
        self.x.ex.entries = on
        self.x.ex.armed = on or self.busy               # switched off with a position open: it must still be protected and closed
        paused = self.led.get("no_entries")
        if not on and paused != OFF:
            self.led.set("no_entries", OFF)
        elif on and paused == OFF:
            self.led.set("no_entries", None)
        self.phone.ntfy.label = "REAL MONEY" if on or self.busy else "REHEARSAL"

    def step(self, now: int) -> None:
        self.sync()
        if now >= self.next_run:
            self._quiet(self._money_moved, now)
        super().step(now)

    def _money_moved(self, now: int) -> None:
        """With nothing open, only a deposit or withdrawal can change the balance. Move the high-water mark along, so that
        a withdrawal never looks like a crash and a deposit never hides one."""
        if self.busy:
            return
        fills = sum(o["filled"] for o in self.led.orders()); e = self.x.ex.equity(); old = self.led.get("flat")
        if not e > 0:
            return
        if old and old[1] == fills and abs(e / old[0] - 1) > 0.02:          # less is late fees or funding
            peak = self.led.get("peak")
            if peak:
                self.led.set("peak", peak * e / old[0])
            self.x.now = now
            self.x.alert("info", "money_moved", f"The balance went from ${old[0]:,.2f} to ${e:,.2f} while nothing was open. Not counted as a profit or loss.")
        self.led.set("flat", [e, fills])


def fingerprint(s: dict) -> str:
    with open(_file(s["key_file"]), "rb") as f:
        key = f.read()
    return hashlib.sha256(key + repr(float(s["max_order_usd"])).encode()).hexdigest()[:16]


def build(transport: Any = None, reader: Any = None, ntfy: Optional[ph.Ntfy] = None, clock: Callable = time.time, **kw: Any) -> LiveRunner:
    s = settings(); reader = reader or CoinbaseRead(clock=clock)
    if ntfy is None:
        cfg = _json("apex_phone_live.json"); _not_the_trials(cfg); ntfy = LiveNtfy(**cfg)
    if transport is None:
        try:
            transport = HttpTransport(_file(s["key_file"]))
        except (KeyError, ValueError) as e:
            raise Problem(f"The Coinbase key file is not in the format Coinbase gives you ({type(e).__name__}). Download it again.") from None
    path = _file("live.db"); led = Ledger(path)
    ex = CoinbaseFutures(transport, path, {e.symbol: e.tick for e in SPECS}, lambda sym: reader.contract(sym).mid,
                         {e.symbol: e.contract_size for e in SPECS}, float(s["max_order_usd"]), clock=clock, **kw)
    r = LiveRunner(Executor(ex, led, SPECS), reader.feed, ph.Phone(led, ntfy), fingerprint(s)); r.reader = reader
    return r


def _not_the_trials(cfg: dict) -> None:
    """Shared names would let the trial's heartbeat hide that the real engine is dead, and one kill button would stop both."""
    for p in (_file("apex_phone.json"), ph.CONFIG):
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                if {cfg.get("alerts"), cfg.get("commands")} & set(json.load(f).values()):
                    raise Problem("The real engine uses the same phone names as the trial. Delete apex_phone_live.json and run  setup  again.")


# -------------------------------------------------------------------- setup and check
def setup() -> str:
    out = []
    if not os.path.exists(_file("live.json")):
        with open(_file("live.json"), "w", encoding="utf-8") as f:
            json.dump(dict(key_file="coinbase_key.json", max_order_usd=None), f, indent=2)
        out.append("Made live.json. Set max_order_usd in it.")
    if not os.path.exists(_file("apex_phone_live.json")):
        cfg = dict(alerts=f"apex-real-{secrets.token_urlsafe(18)}", commands=f"apex-realcmd-{secrets.token_urlsafe(18)}")
        with open(os.open(_file("apex_phone_live.json"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            json.dump(cfg, f)
        out.append("On your phone, in ntfy, tap + and subscribe to this name as well. Treat it like a password:\n\n  " + cfg["alerts"] + "\n")
    return "\n".join(out) or "Already set up. Nothing changed."


def check(r: LiveRunner, server_time: Callable[[], float]) -> list[tuple[bool, str]]:
    """Reads and previews only. Every line must be true before real orders can be switched on."""
    out: list[tuple[bool, str]] = []; ex, now = r.x.ex, r.x.ex.clock()

    def look(what: str, f: Callable[[], tuple[bool, str]]) -> None:
        try:
            ok, text = f()
        except (ExchangeDown, UnknownOutcome, ApiError) as e:
            ok, text = False, f"no answer: {e}"
        except Exception as e:
            ok, text = False, f"{type(e).__name__}: {e}"
        out.append((ok, f"{what}: {text}"))

    def clock():
        d = now - server_time(); return abs(d) < 20, f"{abs(d):.0f} seconds off"

    def keyfile():
        p = _file(settings()["key_file"])
        if os.name == "posix" and stat.S_IMODE(os.stat(p).st_mode) & 0o077:
            return False, f"other users of this computer can read it. Fix with: chmod 600 {p}"
        return True, "private"

    def rights():
        k = ex.key_rights()
        if k.get("can_transfer") is not False:
            return False, "it can move money out of Coinbase. Make a new key without the transfer permission"
        return bool(k.get("can_view") is True and k.get("can_trade") is True), f"view {k.get('can_view')}, trade {k.get('can_trade')}, transfer no"

    def money():
        e = ex.equity(); return e > 0, f"${e:,.2f}"

    def strangers():
        want: dict[str, int] = {}
        for e in SPECS:
            want[e.symbol] = want.get(e.symbol, 0) + r.led.position(e.key)
        have = {k: v for k, v in ex.positions().items() if v}; odd = [o.client_id for o in ex.open_orders() if r.led.order(o.client_id) is None]
        same = have == {k: v for k, v in want.items() if v} and not odd
        return same, ("nothing the engine does not know" if same else f"found {have or 'no positions'} and {len(odd)} orders that are not the engine's. Close them first")

    look("Computer clock", clock); look("Key file", keyfile); look("Key permissions", rights); look("Account", money); look("Positions and orders", strangers)
    for spec in {e.symbol: e for e in SPECS}.values():
        sym = spec.symbol

        def market(sym=sym):
            why = r.reader.problem(sym, r.reader.contract(sym)); return not why, why or "open, prices fine, contract as expected"

        def entry(sym=sym):
            errs = [x for side in (1, -1) for x in ex.preview(OrderRequest("check", sym, side, 1))]; return not errs, ", ".join(dict.fromkeys(errs)) or "would be accepted, both ways"

        def stops(sym=sym, spec=spec):
            mid = r.reader.contract(sym).mid
            for n, w in enumerate(WIDTHS):
                ex.db.execute("insert into x_width values(?,?) on conflict(symbol) do update set n=excluded.n", (sym, n))
                errs = [x for side in (1, -1) for x in ex.preview(OrderRequest("check", sym, side, 1, spec.on_grid(mid * (1 + side * .05))))]
                if not errs:
                    return True, f"would be accepted with room to fill {w:.1%} past the trigger"
            ex.db.execute("delete from x_width where symbol=?", (sym,)); return False, ", ".join(dict.fromkeys(errs))
        look(f"{sym} market", market); look(f"{sym} order", entry); look(f"{sym} stop", stops)
    return out


def show(lines: list[tuple[bool, str]]) -> str:
    return "\n".join(("  ok      " if ok else "  PROBLEM ") + text for ok, text in lines)


# -------------------------------------------------------------------- the switch
def arm(r: LiveRunner, lines: list[tuple[bool, str]], ask: Callable[[str], str]) -> str:
    if not all(ok for ok, _ in lines):
        return show(lines) + "\n\nNOT switched on. Fix the problems above first."
    if r.on:
        return "Real orders are already switched on."
    if r.led.get("halted"):
        return f"NOT switched on. The engine was stopped ({r.led.get('halted')}). Run  resume  first."
    print(show(lines) + f"\n\nThis lets the engine trade real money by itself, day and night, up to ${r.x.ex.max_order_usd:,.0f} per new position,\n"
          "in up to three positions at once. Your own signed rules first. Answer yes or no.\n")
    for g in GATES:
        if ask(f"  {g} ").strip().lower() not in ("yes", "y"):
            return "NOT switched on. Your rules say wait, or change them in writing first."
    if ask(f'\nTo switch real orders on, type  {PHRASE}  ').strip() != PHRASE:
        return "NOT switched on."
    if not r.busy:
        r.led.set("peak", None); r.led.set("half_risk", False)     # a rehearsal's balance is not a high-water mark
    r.led.set("armed", dict(settings=r.fingerprint, at=int(r.x.ex.clock()))); r.sync()
    return "Real orders are ON. The engine opens trades at the next signal while  run  is open."


def disarm(r: LiveRunner) -> str:
    r.led.set("armed", None); r.sync()
    return "No new trades. " + ("Open positions stay protected and close by the rules, so keep  run  open. To close them now use  kill." if r.busy else "Nothing is open.")


def kill(r: LiveRunner, running: bool, clock: Callable = time.time, sleep: Callable = time.sleep, patience: int = 600) -> str:
    r.x.kill("closed at the computer")
    if running:
        return "Told the running engine to close everything. Watch its window and your phone; it takes a minute or two."
    end = clock() + patience
    while clock() < end:
        now = int(clock()); r.next_run = now; r.step(now)
        try:
            if not r.busy and not {k: v for k, v in r.x.ex.positions().items() if v} and not r.x.ex.open_orders():
                return "Everything is closed. Checked with Coinbase: no positions, no orders."
        except (ExchangeDown, UnknownOutcome):
            pass
        sleep(POLL)
    return "NOT confirmed closed. Close it in the Coinbase app now."


def report(r: LiveRunner) -> str:
    led, ex = r.led, r.x.ex; s = led.get("runs") or {}
    out = ["Real orders are ON." if r.on else "Real orders are OFF (rehearsal).", r.status()]
    if s:
        out.append(f"Running {(s['last'] - s['first']) / 86400:.1f} days: {s['ok']} healthy runs, {s['bad']} that had to be retried, longest silence {s['gap'] / 60:.0f} minutes")
    slips: dict[str, list] = {"entry": [], "stop": []}
    for o in led.orders():
        if o["filled"]:
            slip = ex.slippage(o["client_id"], o["side"], o["avg_price"]) if o["role"] in slips else None
            if slip is not None:
                slips[o["role"]].append(slip)
            out.append(f"  {datetime.fromtimestamp(o['created']):%b %d %H:%M}  {o['engine']:13} {o['role']:5} {'buy ' if o['side'] > 0 else 'sell'} {o['filled']} at {o['avg_price']:,.2f}"
                       + (f"  ({slip:+.3%} against us)" if slip is not None else ""))
    for role, v in slips.items():
        if v:
            out.append(f"Slippage on {len(v)} {role} fills: average {sum(v) / len(v):+.3%}, worst {max(v):+.3%}. Your rules reopen the plan above 0.25%.")
    n = {x["code"]: x["c"] for x in led.db.execute("select code, count(*) c from alerts where code!='trade' group by code")}
    out.append("Problems seen: " + (", ".join(f"{k} x{v}" for k, v in n.items()) or "none"))
    return "\n".join(out)


# -------------------------------------------------------------------- command line
def _coinbase_time() -> float:
    return float(http_get("https://api.coinbase.com/api/v3/brokerage/time")["epochSeconds"])


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else ""
    if cmd not in ("setup", "check", "run", "arm", "disarm", "kill", "resume", "report") or len(argv) != 1:
        print(__doc__); return 2
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.handlers.RotatingFileHandler(_file("live.log"), maxBytes=2_000_000, backupCount=3, encoding="utf-8")])
    try:
        if cmd == "setup":
            print(setup()); return 0
        r = build()
        if cmd == "check":
            lines = check(r, _coinbase_time); print(show(lines)); return 0 if all(ok for ok, _ in lines) else 1
        if cmd == "arm":
            if not sys.stdin.isatty():
                print("Only a person at the keyboard can switch real orders on."); return 1
            print(arm(r, check(r, _coinbase_time), input)); return 0 if r.on else 1
        if cmd == "disarm":
            print(disarm(r)); return 0
        if cmd == "report":
            print(report(r)); return 0
        if cmd == "resume":
            r.x.resume(); print("The engine is back on." + ("" if r.on else " Real orders are still off.")); return 0
        lock = _only_one_window(PORT)
        if cmd == "kill":
            print(kill(r, running=lock is None)); return 0
        if lock is None:
            print("The engine is already running in another window."); return 0
    except Problem as e:
        print(e); return 1
    _stay_awake(); shown, mode = 0, None
    try:
        while True:
            now = int(time.time()); r.step(now)
            if r.on != mode:
                mode = r.on; print("APEX - REAL MONEY. The engine trades by itself.\n" if mode else "APEX REHEARSAL - reads the real account, opens nothing.\n", flush=True)
            if now - shown >= 900:
                print(f"{datetime.now():%b %d %H:%M}  " + r.status().replace("\n", " | "), flush=True); shown = now
            time.sleep(POLL)
    except KeyboardInterrupt:
        r._quiet(r.phone.ntfy.cancel_silence_alarm)
        print("\nStopped." + (" POSITIONS ARE STILL OPEN. Their stops are at Coinbase, but nobody is watching them." if r.busy else "")); return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
