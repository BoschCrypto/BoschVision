"""An exchange that nets positions per symbol, triggers resting stops itself, and fails on demand."""
from __future__ import annotations

import random
from dataclasses import dataclass, field, replace

from hf_trading_bot.apex_exec import ExchangeDown, OrderRejected, OrderRequest, OrderView, UnknownOutcome


class Crash(BaseException):
    """Our own process dying. Not an Exception, so nothing in the executor can catch it."""


@dataclass
class FakeExchange:
    prices: dict = field(default_factory=lambda: {"BTC": 50_000.0, "ETH": 1_600.0})
    size: dict = field(default_factory=lambda: {"BTC": 0.01, "ETH": 0.1})
    tick: dict = field(default_factory=lambda: {"BTC": 5.0, "ETH": 0.5})    # as on Coinbase, read 2026-12-31
    cash: float = 10_000.0
    orders: dict = field(default_factory=dict)       # client_id -> (request, view)
    net: dict = field(default_factory=dict)
    faults: list = field(default_factory=list)       # [(operation, kind), ...] used once each, in order
    online: bool = True
    rng: random.Random | None = None                 # set for random faults
    rate: float = 0.0
    hidden: dict = field(default_factory=dict)       # client_id -> time until which lookups miss it
    now: int = 0
    in_flight: list = field(default_factory=list)    # sent, unanswered, and still travelling
    fake_equity: list = field(default_factory=list)
    log: list = field(default_factory=list)
    limits: dict = field(default_factory=dict)       # client_id -> its own limit price, if the order carried one
    stop_width: float | None = None                  # stops are stop-LIMIT orders: how far past the trigger they may still fill

    # ---- the outside world
    def deliver(self) -> None:
        """Requests we gave up on turn up now."""
        late, self.in_flight = self.in_flight, []
        for rq in late:
            try: self._accept(rq)
            except OrderRejected: pass

    def move(self, symbol: str, price: float) -> None:
        self.prices[symbol] = price
        for cid, (rq, v) in list(self.orders.items()):
            if v.status != "OPEN" or not rq.stop_price or rq.symbol != symbol: continue
            if v.triggered or (price - rq.stop_price) * rq.side >= 0:
                limit = self.limits.get(cid) or (rq.stop_price * (1 + rq.side * self.stop_width) if self.stop_width else None)
                if limit is None or (price - limit) * rq.side <= 0: self._fill(cid, rq.qty - v.filled)
                elif not v.triggered:
                    if rq.qty > 1 and int(price) % 2: self._fill(cid, rq.qty // 2)         # sometimes part of it got through
                    rq, v = self.orders[cid]; self.orders[cid] = (rq, replace(v, triggered=True))

    def _fill(self, cid: str, qty: int) -> None:
        rq, v = self.orders[cid]; px = self.prices[rq.symbol]
        self.net[rq.symbol] = self.net.get(rq.symbol, 0) + rq.side * qty
        self.cash -= rq.side * qty * self.size[rq.symbol] * px
        n = v.filled + qty
        self.orders[cid] = (rq, replace(v, filled=n, avg_price=(v.avg_price * v.filled + px * qty) / n, status="FILLED" if n == rq.qty else "OPEN", triggered=v.triggered and n < rq.qty))

    def _gate(self, op: str) -> str | None:
        self.log.append(op)
        if not self.online: raise ExchangeDown("offline")
        for i, (o, kind) in enumerate(self.faults):
            if o == op: del self.faults[i]; break
        else:
            kind = None
            if self.rng and self.rng.random() < 0.05:                       # the market moves while we work
                s = self.rng.choice(list(self.prices)); self.move(s, self.prices[s] * self.rng.uniform(0.94, 1.06))
            if self.rng and self.rng.random() < self.rate:
                kind = self.rng.choice(["down", "lost_request", "lost_reply", "hidden", "late", "reject", "partial", "crash_before", "crash_after"]
                                       if op == "submit" else ["down", "lost_request", "lost_reply", "crash_before"])
        if kind == "down": raise ExchangeDown(op)
        if kind == "crash_before": raise Crash(op)
        if kind == "lost_request" or (kind == "lost_reply" and op not in ("submit", "cancel")): raise UnknownOutcome(op)
        return kind

    # ---- what the executor sees
    def submit(self, rq: OrderRequest) -> OrderView:
        kind = self._gate("submit")
        if kind == "late": self.in_flight.append(rq); raise UnknownOutcome("submit")
        self._accept(rq, kind)
        if kind == "crash_after": raise Crash("submit")
        if kind == "echo": raise OrderRejected("duplicate client id")   # the network sent it twice
        if kind == "hidden": self.hidden[rq.client_id] = self.now + 100
        if kind in ("lost_reply", "hidden"): raise UnknownOutcome("submit")
        return self.orders[rq.client_id][1]

    def _accept(self, rq: OrderRequest, kind: str | None = None) -> None:
        if rq.client_id in self.orders: raise OrderRejected("duplicate client id")
        if kind == "reject": raise OrderRejected("refused")
        if rq.stop_price and rq.stop_price % self.tick.get(rq.symbol, 0.01): raise OrderRejected("price is not on the price step")
        if rq.stop_price and (self.prices[rq.symbol] - rq.stop_price) * rq.side >= 0: raise OrderRejected("stop is already through the market")
        self.orders[rq.client_id] = (rq, OrderView(rq.client_id, "OPEN"))
        if not rq.stop_price: self._fill(rq.client_id, max(1, rq.qty // 2) if kind == "partial" else rq.qty)

    def get_order(self, cid: str):
        self._gate("get_order")
        if self.hidden.get(cid, 0) > self.now: return None
        return self.orders[cid][1] if cid in self.orders else None

    def cancel(self, cid: str) -> OrderView:
        kind = self._gate("cancel")
        if cid not in self.orders or self.orders[cid][1].status != "OPEN": raise OrderRejected("nothing to cancel")
        rq, v = self.orders[cid]; self.orders[cid] = (rq, replace(v, status="CANCELED"))
        if kind == "lost_reply": raise UnknownOutcome("cancel")
        return self.orders[cid][1]

    def open_orders(self): self._gate("open_orders"); return [v for _, v in self.orders.values() if v.status == "OPEN"]
    def positions(self): self._gate("positions"); return dict(self.net)
    def equity(self):
        self._gate("equity")
        return self.fake_equity.pop(0) if self.fake_equity else self.true_equity()
    def true_equity(self): return self.cash + sum(n * self.size[s] * self.prices[s] for s, n in self.net.items())

    # ---- the truth, for assertions
    def engine_position(self, engine: str) -> int:
        return sum(rq.side * v.filled for c, (rq, v) in self.orders.items() if c.split(":")[0] == engine)
    def engine_stops(self, engine: str) -> int:
        return sum(rq.qty - v.filled for c, (rq, v) in self.orders.items() if c.split(":")[0] == engine and rq.stop_price and v.status == "OPEN" and not v.triggered)
