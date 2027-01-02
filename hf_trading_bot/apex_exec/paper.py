"""A pretend exchange: live Coinbase prices, pretend money. It cannot reach an order endpoint.

Market orders fill against the live order book, stops against one-minute prices (including the minutes we were
switched off), and every fill pays the taker fee. Funding is charged by the hour. Everything is on disk, so a
restart picks up where it left off.
"""
from __future__ import annotations

import http.client
import json
import sqlite3
import time
from typing import Any, Callable, Optional

from .coinbase_read import PERP, PRODUCTS, BadMarket, CoinbaseRead, Contract
from .types import ExchangeDown, OrderRejected, OrderRequest, OrderView

FEE = 0.001                    # Coinbase's taker fee per side
STOP_SLIP = 0.0005             # a stop fills this much worse than its trigger
MINUTE, PAGE = 60, 300
SWEEP_EVERY = 10


class PaperExchange:
    def __init__(self, path: str, reader: CoinbaseRead, cash: float = 10_000.0, clock: Callable[[], float] = time.time):
        self.r, self.clock = reader, clock
        self.db = sqlite3.connect(path, timeout=5, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            create table if not exists p_orders(n integer primary key autoincrement, client_id text unique not null, symbol text, side integer, qty integer,
              stop_price real, status text, filled integer default 0, avg_price real default 0, created integer, done integer);
            create table if not exists p_state(k text primary key, v text not null);""")
        if self._get("cash") is None:
            self._set("cash", cash); self._set("start", cash)
        self.swept = 0.0
        self.look_only = False                                              # the report must not move anything

    def _get(self, k: str, default: Any = None) -> Any:
        r = self.db.execute("select v from p_state where k=?", (k,)).fetchone()
        return json.loads(r["v"]) if r else default

    def _set(self, k: str, v: Any) -> None:
        self.db.execute("insert into p_state values(?,?) on conflict(k) do update set v=excluded.v", (k, json.dumps(v)))

    def _net(self) -> dict[str, int]:
        return {r["symbol"]: r["q"] for r in self.db.execute("select symbol, sum(side*filled) q from p_orders group by symbol") if r["q"]}

    # ---------------------------------------------------------------- live prices
    def _ask(self, f: Callable, *a) -> Any:
        try:
            return f(*a)
        except (OSError, http.client.HTTPException, BadMarket, KeyError, ValueError, TypeError, IndexError) as e:
            raise ExchangeDown(f"Coinbase prices: {type(e).__name__}: {e}") from e

    def _contract(self, symbol: str) -> Contract:
        return self._ask(self.r.contract, symbol)

    def _walk_book(self, symbol: str, side: int, qty: int) -> float:
        """Average price for this many contracts, taking what is really on offer, best price first."""
        book = self._ask(lambda: self.r.get(f"{PERP}/product_book?product_id={PRODUCTS[symbol][1]}&limit=50")["pricebook"]["asks" if side > 0 else "bids"])
        left, paid, price = qty, 0.0, 0.0
        for level in book:
            price = float(level["price"]); n = min(left, int(float(level["size"])))
            paid += n * price; left -= n
            if not left:
                break
        if left == qty:
            raise ExchangeDown("empty order book")
        return (paid + left * price) / qty

    def _insert(self, rq: OrderRequest, now: int) -> None:
        self.db.execute("insert into p_orders(client_id,symbol,side,qty,stop_price,status,created) values(?,?,?,?,?,'OPEN',?)",
                        (rq.client_id, rq.symbol, rq.side, rq.qty, rq.stop_price, now))

    def _fill(self, cid: str, side: int, qty: int, price: float, size: float, at: int, new: Optional[OrderRequest] = None) -> None:
        """Order and cash change together or not at all, and never twice."""
        value = qty * size * price
        self.db.execute("begin immediate")
        try:
            if new:
                self._insert(new, at)
            n = self.db.execute("update p_orders set status='FILLED', filled=qty, avg_price=?, done=? where client_id=? and status='OPEN'", (price, at, cid)).rowcount
            if n:
                self._set("cash", self._get("cash") - side * value - FEE * value)
                self._set("fees", self._get("fees", 0.0) + FEE * value)
            self.db.execute("commit")
        except BaseException:
            self.db.execute("rollback"); raise

    def _sweep(self, force: bool = False) -> None:
        """Bring the pretend exchange up to now: which stops were hit, and how much funding is due."""
        now = int(self.clock())
        if self.look_only:
            return
        if not force and 0 <= now - self.swept < SWEEP_EVERY:
            return
        symbols = {r["symbol"] for r in self.db.execute("select distinct symbol from p_orders where status='OPEN'")} | set(self._net())
        for symbol in sorted(symbols):
            c = self._contract(symbol)
            s = self._get(f"seen:{symbol}", now) // MINUTE * MINUTE         # the minute in progress last time is read again
            while s <= now:
                e = min(s + PAGE * MINUTE, now + 1)
                got = self._ask(lambda: self.r.get(f"{PERP}/products/{PRODUCTS[symbol][1]}/candles?granularity=ONE_MINUTE&start={s}&end={e}")["candles"])
                for t, o, h, l in sorted((int(k["start"]), float(k["open"]), float(k["high"]), float(k["low"])) for k in got):
                    self._trigger(symbol, t, o, h, l, c.size)
                s += PAGE * MINUTE
            self._trigger(symbol, now, c.mid, c.mid, c.mid, c.size)
            self._funding(symbol, now, c)
            self._set(f"seen:{symbol}", now)
        self.swept = now

    def _trigger(self, symbol: str, t: int, o: float, h: float, l: float, size: float) -> None:
        for r in self.db.execute("select * from p_orders where symbol=? and status='OPEN' order by n", (symbol,)).fetchall():
            if t < r["created"]:
                continue                                                    # that minute began before the stop existed
            hit = h >= r["stop_price"] if r["side"] > 0 else l <= r["stop_price"]
            if hit:
                worst = max(o, r["stop_price"]) if r["side"] > 0 else min(o, r["stop_price"])
                self._fill(r["client_id"], r["side"], r["qty"], worst * (1 + r["side"] * STOP_SLIP), size, t)

    def _funding(self, symbol: str, now: int, c: Contract) -> None:
        """Longs pay a positive rate and shorts receive it. After a long pause today's rate stands in for the missed hours."""
        last = self._get(f"funded:{symbol}", now); hours = now // 3600 - last // 3600; net = self._net().get(symbol, 0)
        if hours > 0 and net:
            due = net * c.size * c.mid * c.funding_hourly * hours
            self._set("cash", self._get("cash") - due); self._set("funding", self._get("funding", 0.0) + due)
        self._set(f"funded:{symbol}", now)

    # ---------------------------------------------------------------- what the executor sees
    def submit(self, rq: OrderRequest) -> OrderView:
        c = self._contract(rq.symbol)
        now, grid = int(self.clock()), rq.stop_price is not None and abs(rq.stop_price / c.tick - round(rq.stop_price / c.tick)) > 1e-6
        if self.db.execute("select 1 from p_orders where client_id=?", (rq.client_id,)).fetchone():
            raise OrderRejected("duplicate client id")
        if not c.open:
            raise OrderRejected(f"market closed ({c.why_closed})")
        if rq.side not in (1, -1) or not isinstance(rq.qty, int) or rq.qty < 1 or grid:
            raise OrderRejected("bad side, size or price step")
        if rq.stop_price is not None and (c.mid - rq.stop_price) * rq.side >= 0:
            raise OrderRejected("stop is already through the market")
        price = self._walk_book(rq.symbol, rq.side, rq.qty) if rq.stop_price is None else 0.0
        if rq.stop_price is None:
            self._check_margin(rq, c)
        if rq.stop_price is None:
            self._fill(rq.client_id, rq.side, rq.qty, price, c.size, now, new=rq)
        else:
            self._insert(rq, now)
        for k in ("seen", "funded"):
            if self._get(f"{k}:{rq.symbol}") is None:
                self._set(f"{k}:{rq.symbol}", now)
        return self._view(self._row(rq.client_id))

    def _check_margin(self, rq: OrderRequest, c: Contract) -> None:
        net = self._net(); before = abs(net.get(rq.symbol, 0)); net[rq.symbol] = net.get(rq.symbol, 0) + rq.side * rq.qty
        if abs(net[rq.symbol]) <= before:
            return                                                          # reducing is always allowed
        need = 0.0
        for s, n in net.items():
            k = c if s == rq.symbol else self._contract(s)
            need += abs(n) * k.size * k.mid * (k.margin_long if n > 0 else k.margin_short)
        if need > self.equity():
            raise OrderRejected(f"not enough margin: needs ${need:,.0f}")

    def _row(self, cid: str) -> Optional[sqlite3.Row]:
        return self.db.execute("select * from p_orders where client_id=?", (cid,)).fetchone()

    @staticmethod
    def _view(r: sqlite3.Row) -> OrderView:
        return OrderView(r["client_id"], r["status"], r["filled"], r["avg_price"])

    def get_order(self, client_id: str) -> Optional[OrderView]:
        self._sweep(); r = self._row(client_id)
        return self._view(r) if r else None

    def cancel(self, client_id: str) -> OrderView:
        self._sweep(force=True); r = self._row(client_id)                   # it may have been hit a moment ago
        if not r or r["status"] != "OPEN":
            raise OrderRejected("nothing to cancel")
        self.db.execute("update p_orders set status='CANCELED', done=? where client_id=?", (int(self.clock()), client_id))
        return self._view(self._row(client_id))

    def open_orders(self) -> list[OrderView]:
        self._sweep()
        return [self._view(r) for r in self.db.execute("select * from p_orders where status='OPEN' order by n")]

    def positions(self) -> dict[str, int]:
        self._sweep(); return self._net()

    def equity(self) -> float:
        self._sweep(); total = self._get("cash")
        for s, n in self._net().items():
            c = self._contract(s); total += n * c.size * c.mid
        return total
