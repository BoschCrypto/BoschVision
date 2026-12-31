"""Apex order execution: venue-neutral, crash-safe, and connected to nothing.

There is deliberately no exchange adapter in this package. `Executor` talks to
the `Exchange` protocol; the only implementation is the fault-injecting fake
used by the tests. It never touches the Apex paper simulator.
"""
from .executor import Config, Executor
from .signals import ENGINES, Bar, Rules, decide, run_once
from .types import (EngineSpec, Exchange, ExchangeDown, OrderRejected, OrderRequest, OrderView, Signal, UnknownOutcome, size_contracts)

__all__ = ["ENGINES", "Bar", "Rules", "decide", "run_once", "Config", "Executor", "EngineSpec", "Exchange", "ExchangeDown", "OrderRejected", "OrderRequest",
           "OrderView", "Signal", "UnknownOutcome", "size_contracts"]
