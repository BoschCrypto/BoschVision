"""Turns signals into orders so that any single failure leaves the position protected.

Three ideas carry it:

1. Every order is written to the ledger BEFORE it is sent, under an id derived
   from the signal. After a crash or a lost reply we ask the exchange about that
   id, and only ever resend the same id, which the exchange accepts once.
2. Stops rest at the exchange. If this program dies, they still work.
3. Exits are sent while the stop is still in place, and the stop is removed only
   once the exit has filled. A failed exit therefore leaves a protected position.

Two engines can hold opposite BTC positions and the exchange only sees the net,
so positions are tracked per engine from their own fills, and compared with the
exchange as a sum per symbol. It also means stops cannot be "reduce only".
"""
from __future__ import annotations

import logging
import math
import uuid
from dataclasses import dataclass
from typing import Callable, Iterable, Optional

from .ledger import FINAL, Ledger
from .types import EngineSpec, Exchange, ExchangeDown, OrderRejected, OrderRequest, Signal, UnknownOutcome, size_contracts

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Config:
    max_data_age: int = 2 * 3600        # older prices than this: no entries, no signal exits
    max_signal_age: int = 30 * 60       # an entry signal later than this is skipped
    visible_within: int = 120           # how long an accepted order may stay invisible to lookups
    lost_order_after: int = 30 * 60     # an order the exchange has never heard of for this long never arrived
    stop_attempts: int = 3              # refusals before we close the position instead
    halve_at: float = -0.25
    halt_at: float = -0.35
    max_contracts: int = 50             # per engine; a sizing bug must not become a giant order
    lease: int = 10 * 60


class Executor:
    def __init__(self, exchange: Exchange, ledger: Ledger, engines: Iterable[EngineSpec],
                 alert: Callable[[str, str, str], None] = lambda *_: None, config: Config = Config()):
        self.ex, self.led, self.cfg, self._sink = exchange, ledger, config, alert
        self.engines = {e.key: e for e in engines}
        self.owner = uuid.uuid4().hex
        self.now = 0

    # ---------------------------------------------------------------- operator controls
    def kill(self, reason: str = "kill switch") -> None:
        """Latched: closes everything on the next run and stays off until resume()."""
        self.led.set("halted", reason)

    def resume(self) -> None:
        self.led.set("halted", None)
        self.led.set("peak", None)      # otherwise the old peak would halt it again at once

    def record_transfer(self, amount: float) -> None:
        """Deposits (+) and withdrawals (-) are not profit or loss; without this a withdrawal looks like a drawdown."""
        peak = self.led.get("peak")
        if peak is not None:
            self.led.set("peak", max(peak + amount, 0.0) or None)

    # ---------------------------------------------------------------- one run
    def tick(self, signals: Iterable[Signal], now: int, data_time: Optional[int]) -> bool:
        """One pass. True means every position has a confirmed stop, no stop is left over and no order is in doubt.
        False means run it again within a minute, not at the next quarter hour. Repeating is always safe.
        data_time None is the every-minute look between runs: it guards and closes, but takes no signals."""
        self.now = now
        if not self.led.acquire(self.owner, now, self.cfg.lease):
            return False
        try:
            self._run(list(signals), data_time)
            self.led.set("unreachable", False)
            return not any(self._uncovered(k) or self._leftover(k) for k in self.engines) and not self.led.orders(live=True, status="INTENT") \
                and not any(o["role"] != "stop" for o in self.led.orders(live=True))
        except (ExchangeDown, UnknownOutcome) as e:
            self._warn_if_exposed()
            if not self.led.get("unreachable"):
                self.led.set("unreachable", True)
                self.alert("critical", "exchange_unreachable", f"Exchange not answering ({e}). Stops already placed stay in force.")
            return False
        finally:
            self.led.release(self.owner)

    def _run(self, signals: list[Signal], data_time: Optional[int]) -> None:
        self._settle_open_orders()
        self._rescue()
        self._protect_all()                             # protection first, before anything optional
        equity = self._check_drawdown()
        halted = self.led.get("halted")
        fresh = data_time is not None and 0 <= self.now - data_time <= self.cfg.max_data_age
        if data_time is not None:
            self._edge("stale_data", not fresh, "warning", "Price data is stale. No new entries; stops stay in force.")
        if halted:
            self._edge("halted", True, "critical", f"HALTED: {halted}. Closing everything.")
            for key in self.engines:
                self._want_exit(key, halted)
        else:
            self._edge("halted", False, "", "")
            if fresh:
                for s in signals:
                    if s.action == "exit" and s.engine in self.engines and self._cycle_bar(s.engine) < s.bar_end:
                        self._want_exit(s.engine, "signal")
        for key in self.engines:
            self._work_exit(key)
        clean = self._reconcile()
        if fresh and clean and not halted and equity is not None and not self.led.get("no_entries"):
            for s in signals:
                if s.action == "enter" and s.engine in self.engines:
                    self._enter(s, equity)
        self._protect_all()

    # ---------------------------------------------------------------- talking to the exchange
    def _send(self, client_id: str, resend: bool = False) -> str:
        """Send (or safely resend) a ledger order. Returns its status; unknown outcomes are looked up, never guessed."""
        o = self.led.order(client_id)
        unsure = resend                                 # once an answer is lost, a refusal may only mean "duplicate"
        for _ in range(3):
            try:
                v = self.ex.submit(OrderRequest(client_id, o["symbol"], o["side"], o["qty"], o["stop_price"]))
            except OrderRejected as e:
                v = self.ex.get_order(client_id)        # "refused" can mean "I already have that one"
                if v is None and unsure and self.now - o["created"] <= self.cfg.visible_within:
                    continue
                if v is None or v.status == "REJECTED":
                    self.led.update(client_id, "REJECTED", 0, 0.0)
                    self.alert("warning", "order_rejected", f"{client_id} refused: {e}")
                    return "REJECTED"
            except UnknownOutcome:
                unsure = True
                v = self.ex.get_order(client_id)
            if v is not None:
                break
        else:
            self.alert("critical", "order_unconfirmed", f"{client_id}: no answer. It may be live; checking again next run.")
            return "INTENT"                             # settled on the next run, under the same id
        self._note(client_id, v)
        return v.status

    def _note(self, client_id: str, v: OrderView) -> None:
        self.led.update(client_id, v.status, v.filled, v.avg_price)
        if v.triggered != bool(self.led.get(f"triggered:{client_id}")):
            self.led.set(f"triggered:{client_id}", v.triggered)

    def _refresh(self, client_id: str) -> str:
        v = self.ex.get_order(client_id)
        if v is not None:
            self._note(client_id, v)
        return self.led.order(client_id)["status"]

    def _cancel(self, client_id: str) -> str:
        try:
            self._note(client_id, self.ex.cancel(client_id))
        except (OrderRejected, UnknownOutcome):
            self._refresh(client_id)                    # e.g. it filled a moment before we cancelled
        return self.led.order(client_id)["status"]

    def _settle_open_orders(self) -> None:
        for o in self.led.orders():                     # a recent "refusal" may have been a hidden acceptance
            if o["status"] == "REJECTED" and self.now - o["created"] <= 3600:
                self._refresh(o["client_id"])
        for o in self.led.orders(live=True):
            cid, st = o["client_id"], self._refresh(o["client_id"])
            if st == "INTENT":                          # recorded, but the exchange has never seen it
                if o["role"] == "entry":
                    if self.now - o["created"] > self.cfg.lost_order_after:
                        self.led.update(cid, "NEVER_ARRIVED", 0, 0.0)
                        self.alert("warning", "entry_lost", f"{cid} never reached the exchange; trade skipped.")
                    elif not self.led.get("halted"):
                        self._send(cid, resend=True)
                elif o["role"] == "exit" and self.led.position(o["engine"]) * -o["side"] < o["qty"]:
                    self.led.update(cid, "NEVER_ARRIVED", 0, 0.0)   # the stop did the job meanwhile
                elif o["role"] == "stop" and self.led.position(o["engine"]) == 0:
                    self.led.update(cid, "NEVER_ARRIVED", 0, 0.0)
                else:
                    self._send(cid, resend=True)
            elif st == "OPEN" and o["role"] in ("entry", "exit"):
                self._cancel(cid)                       # a market order still working a run later: keep what filled

    # ---------------------------------------------------------------- positions and protection
    def _uncovered(self, key: str) -> int:
        """Contracts with no confirmed stop resting at the exchange."""
        resting = sum(o["qty"] - o["filled"] for o in self.led.orders(engine=key, role="stop")
                      if o["status"] == "OPEN" and not self.led.get(f"triggered:{o['client_id']}"))
        return max(0, abs(self.led.position(key)) - resting)

    def _leftover(self, key: str) -> bool:
        """A stop larger than the position would open a new trade when it goes off. It cannot wait a quarter hour."""
        return sum(o["qty"] - o["filled"] for o in self.led.orders(engine=key, role="stop", live=True)) > abs(self.led.position(key))

    def _warn_if_exposed(self) -> None:
        bare = {k: self._uncovered(k) for k in self.engines if self._uncovered(k)}
        if bare:
            self.alert("critical", "unprotected", f"POSITION WITHOUT A STOP: {bare}. Retrying next run; check the exchange now.")

    def _cycle(self, key: str) -> Optional[str]:
        e = self.led.orders(engine=key, role="entry")
        return e[-1]["client_id"] if e else None

    def _cycle_bar(self, key: str) -> int:
        c = self._cycle(key)
        return int(c.split(":")[1]) if c else -1

    def _new_order(self, key: str, role: str, side: int, qty: int, stop_price: Optional[float], cycle: Optional[str] = None) -> str:
        cycle = cycle or self._cycle(key)
        cid = cycle if role == "entry" else f"{cycle}:{role}{len(self.led.orders(engine=key, role=role, cycle=cycle)) + 1}"
        self.led.add(client_id=cid, engine=key, symbol=self.engines[key].symbol, cycle=cycle, role=role, side=side, qty=qty,
                     stop_price=stop_price, created=self.now)
        self._send(cid)
        return cid

    def _protect_all(self) -> None:
        for key in self.engines:
            self._protect(key)
        self._warn_if_exposed()

    def _protect(self, key: str) -> None:
        """Resting stops must equal the engine's position exactly: less is exposure, more would open a new trade."""
        pos = self.led.position(key)
        entries = self.led.orders(engine=key, role="entry")
        if pos and pos * entries[-1]["side"] < 0:       # an exit and a stop both filled: we are now the wrong way round
            if self.led.orders(engine=key, role="exit", live=True):
                return                                  # a fix is already on its way; do not send a second
            self.alert("critical", "overshoot", f"{key} flipped to {pos}; closing it.")
            self._cancel_stops(key)
            self._new_order(key, "exit", -1 if pos > 0 else 1, abs(pos), None)
            return
        for _ in range(self.cfg.stop_attempts + 1):
            pos = self.led.position(key)
            live = self.led.orders(engine=key, role="stop", live=True)
            covered = sum(o["qty"] - o["filled"] for o in live)
            if covered == abs(pos):
                return
            if covered > abs(pos):
                self._cancel(live[-1]["client_id"])     # re-covered, if needed, on the next pass
                if self.led.order(live[-1]["client_id"])["status"] == "OPEN":
                    return
                continue
            last = entries[-1]
            refused = sum(o["status"] == "REJECTED" for o in self.led.orders(engine=key, role="stop", cycle=last["client_id"]))
            if refused >= self.cfg.stop_attempts:
                self.alert("critical", "stop_refused", f"{key}: the exchange refused {refused} stops. Closing the position.")
                self._want_exit(key, "stop refused")
                self._work_exit(key)
                return
            side = 1 if pos > 0 else -1
            stop = last["avg_price"] - side * self.led.get(f"dist:{last['client_id']}")
            self._new_order(key, "stop", -side, abs(pos) - covered, self.engines[key].on_grid(stop))

    def _rescue(self) -> None:
        """Coinbase has no stop-market order, only stop-limit: in a crash the price can jump past the limit and leave a stop
        that went off but did not fill. It protects nothing, so take it down first, then close what is left at market."""
        for o in self.led.orders(role="stop", live=True):
            key, cid = o["engine"], o["client_id"]
            if o["status"] != "OPEN" or not self.led.get(f"triggered:{cid}"):
                continue
            if self._cancel(cid) not in FINAL:
                continue                                # not confirmed gone: an exit now could sell twice. Next run.
            if self.led.position(key):
                self.alert("critical", "stop_stuck", f"{key}: the stop went off but {abs(self.led.position(key))} contracts did not fill. Closing them at market.")
                self._want_exit(key, "stop did not fill")
                self._work_exit(key)

    def _cancel_stops(self, key: str) -> None:
        for o in self.led.orders(engine=key, role="stop", live=True):
            self._cancel(o["client_id"])

    # ---------------------------------------------------------------- exits
    def _want_exit(self, key: str, reason: str) -> None:
        if self.led.position(key) and not self.led.get(f"closing:{key}"):
            self.led.set(f"closing:{key}", reason)

    def _work_exit(self, key: str) -> None:
        if not self.led.get(f"closing:{key}"):
            return
        pos = self.led.position(key)
        if pos and not self.led.orders(engine=key, role="exit", live=True):
            cid = self._new_order(key, "exit", -1 if pos > 0 else 1, abs(pos), None)
            if self.led.order(cid)["status"] == "REJECTED":
                self.alert("critical", "exit_refused", f"{key}: exit refused. The stop is still in place; retrying next run.")
        if self.led.position(key) == 0:
            self._cancel_stops(key)
            self.led.set(f"closing:{key}", None)

    # ---------------------------------------------------------------- entries
    def _enter(self, s: Signal, equity: float) -> None:
        spec, cid = self.engines[s.engine], f"{s.engine}:{s.bar_end}"
        if spec.paper_only:
            return
        if (self.led.order(cid) or s.side not in (1, -1) or not 0 <= self.now - s.bar_end <= self.cfg.max_signal_age
                or self.led.position(s.engine) or self.led.orders(engine=s.engine, live=True) or self.led.get(f"closing:{s.engine}")
                or s.bar_end <= self._cycle_bar(s.engine)):
            return
        n = size_contracts(spec, equity, s.price, s.atr, 0.5 if self.led.get("half_risk") else 1.0)
        if n < 1:
            return
        if n > self.cfg.max_contracts:
            self.alert("critical", "size_blocked", f"{cid}: sizing asked for {n} contracts, limit {self.cfg.max_contracts}. Not sent.")
            return
        self.led.set(f"dist:{cid}", spec.stop_atr * s.atr)
        self._new_order(s.engine, "entry", s.side, n, None, cycle=cid)
        self._protect(s.engine)                         # do not wait for the next run

    # ---------------------------------------------------------------- checks
    def _reconcile(self) -> bool:
        """The exchange is right. If we disagree, stop opening trades and tell a human; never trade to 'fix' it."""
        for attempt in range(2):                        # a fill between two reads is not a disagreement
            want: dict[str, int] = {}
            for key, spec in self.engines.items():
                want[spec.symbol] = want.get(spec.symbol, 0) + self.led.position(key)
            have = {k: v for k, v in self.ex.positions().items() if v}
            strangers = []
            for v in self.ex.open_orders():
                row = self.led.order(v.client_id)
                if row is None:
                    strangers.append(v.client_id)
                elif row["status"] in FINAL:            # we wrote it off, yet it is live: take it down
                    self._cancel(v.client_id)
            diff = {k: (want.get(k, 0), have.get(k, 0)) for k in {*want, *have} if want.get(k, 0) != have.get(k, 0)}
            if not diff and not strangers:
                break
            for o in self.led.orders():
                if o["status"] not in FINAL or o["status"] == "NEVER_ARRIVED":
                    self._refresh(o["client_id"])
        bad = bool(diff or strangers)
        self._edge("mismatch", bad, "critical", f"Records disagree with the exchange. (ours, theirs): {diff}; unknown orders: {strangers}. No new trades.")
        return not bad

    def _read_equity(self) -> Optional[float]:
        try:
            e = self.ex.equity()
        except (ExchangeDown, UnknownOutcome):
            return None
        return float(e) if isinstance(e, (int, float)) and math.isfinite(e) and e > 0 else None

    def _check_drawdown(self) -> Optional[float]:
        """Returns equity, or None if it cannot be trusted. None blocks entries but never blocks an exit."""
        e, peak = self._read_equity(), self.led.get("peak")
        if e is not None and peak and e / peak - 1 <= self.cfg.halve_at:
            again = self._read_equity()                 # never liquidate on one odd reading
            e = max(e, again) if again is not None else None
        self._edge("equity_unreadable", e is None, "critical", "Account equity unreadable. No new entries.")
        if e is None:
            return None
        if not peak or e >= peak:
            self.led.set("peak", e); self.led.set("half_risk", False); return e
        dd = e / peak - 1
        if dd <= self.cfg.halt_at and not self.led.get("halted"):
            self.led.set("halted", f"drawdown {dd:.1%} from peak")
        if dd <= self.cfg.halve_at and not self.led.get("half_risk"):
            self.led.set("half_risk", True)             # stays halved until a new high
            self.alert("critical", "half_risk", f"Drawdown {dd:.1%}. Risk per trade halved until a new high.")
        return e

    # ---------------------------------------------------------------- alerts
    def _edge(self, code: str, active: bool, level: str, message: str) -> None:
        """Alert when a condition starts, not on every run while it lasts."""
        if active and not self.led.get(f"cond:{code}"):
            self.alert(level, code, message)
        self.led.set(f"cond:{code}", active)

    def alert(self, level: str, code: str, message: str) -> None:
        self.led.db.execute("insert into alerts(at,level,code,message) values(?,?,?,?)", (self.now, level, code, message))
        try:
            self._sink(level, code, message)
        except Exception:                               # a broken phone alert must never stop a stop
            log.exception("alert sink failed: %s", code)
