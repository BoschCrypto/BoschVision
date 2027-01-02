from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Protocol


class ExchangeDown(Exception):
    """The request certainly did not reach the exchange, or a read failed."""


class UnknownOutcome(Exception):
    """The request was sent and no answer came back. It may or may not have worked."""


class OrderRejected(Exception):
    """The exchange answered and refused the order."""


@dataclass(frozen=True)
class OrderRequest:
    client_id: str
    symbol: str
    side: int                          # +1 buy, -1 sell
    qty: int                           # whole contracts
    stop_price: Optional[float] = None  # None = market order; otherwise a resting stop-market order


@dataclass(frozen=True)
class OrderView:
    """An order as the exchange reports it."""
    client_id: str
    status: str                        # OPEN, FILLED, CANCELED, REJECTED
    filled: int = 0
    avg_price: float = 0.0
    triggered: bool = False            # a stop that went off but is still not completely filled


@dataclass(frozen=True)
class EngineSpec:
    key: str
    symbol: str
    contract_size: float
    stop_atr: float
    weight: float = 1 / 3
    risk: float = 0.02
    cap: float = 3.0
    paper_only: bool = False           # the executor refuses to open anything for these
    tick: float = 0.0                  # the exchange's price step; stops off this grid are refused

    def on_grid(self, price: float) -> float:
        return round(round(price / self.tick) * self.tick, 8) if self.tick else price


@dataclass(frozen=True)
class Signal:
    engine: str
    action: str                        # "enter" or "exit"
    bar_end: int                       # unix seconds; identifies the signal
    side: int = 0                      # +1 / -1 for entries
    atr: float = 0.0
    price: float = 0.0                 # reference price used for sizing


class Exchange(Protocol):
    """Must hold: a client_id is accepted at most once, for ever. Everything here relies on that."""
    def submit(self, order: OrderRequest) -> OrderView: ...
    def get_order(self, client_id: str) -> Optional[OrderView]: ...   # None = the exchange has never seen it
    def cancel(self, client_id: str) -> OrderView: ...
    def open_orders(self) -> list[OrderView]: ...
    def positions(self) -> dict[str, int]: ...                        # NET contracts per symbol
    def equity(self) -> float: ...


def size_contracts(spec: EngineSpec, equity: float, price: float, atr: float, risk_scale: float = 1.0) -> int:
    """Same arithmetic as the simulator (sim-core.ts / simport.run)."""
    if not all(math.isfinite(v) and v > 0 for v in (equity, price, atr)):
        return 0
    sleeve = equity * spec.weight
    notional = min(spec.cap * sleeve, spec.risk * risk_scale * sleeve / (spec.stop_atr * atr / price))
    return math.floor(notional / (spec.contract_size * price) + 0.5)
