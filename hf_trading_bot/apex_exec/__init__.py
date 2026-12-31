"""Apex order execution: venue-neutral and crash-safe.

`Executor` talks to the `Exchange` protocol. `paper.py` pretends (the trial); `coinbase_orders.py` is real and is reached
only through `live.py`, which is off until a person switches it on. Nothing here touches the Apex paper simulator.
"""
from .executor import Config, Executor
from .signals import ENGINES, Bar, Rules, decide, run_once
from .types import (EngineSpec, Exchange, ExchangeDown, OrderRejected, OrderRequest, OrderView, Signal, UnknownOutcome, size_contracts)

__all__ = ["ENGINES", "Bar", "Rules", "decide", "run_once", "Config", "Executor", "EngineSpec", "Exchange", "ExchangeDown", "OrderRejected", "OrderRequest",
           "OrderView", "Signal", "UnknownOutcome", "size_contracts"]
