"""Coinbase US futures orders, in the shape the executor expects. Used only by live.py.

Written from Coinbase's Advanced Trade API reference (read 2026-12-31). Three locks: with
`armed` False it can only read and cancel; with `entries` False it can protect and close positions but never open one; and
every new position is checked against a dollar limit. Both switches are off unless the caller turns them on.

Facts it relies on, from that reference:
  * a client_order_id that was used before does not create a second order; the first one is returned
  * futures have no stop-market order. Stops are stop-LIMIT, so the executor watches for stops that go off without filling
  * stops go off on the last traded price of the future itself
"""
from __future__ import annotations

import http.client
import json
import secrets
import socket
import sqlite3
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from .coinbase_read import PRODUCTS
from .types import ExchangeDown, OrderRejected, OrderRequest, OrderView, UnknownOutcome

HOST, ROOT = "api.coinbase.com", "/api/v3/brokerage"
NAMESPACE = uuid.UUID("6f1d3c52-8a0e-4c57-9d0b-2f5f2f0a9e11")
WIDTHS = (0.05, 0.03, 0.015)           # how far past its trigger a stop may fill; narrower if Coinbase's price band refuses
STATUS = {"PENDING": "OPEN", "OPEN": "OPEN", "QUEUED": "OPEN", "CANCEL_QUEUED": "OPEN", "EDIT_QUEUED": "OPEN",
          "FILLED": "FILLED", "CANCELLED": "CANCELED", "EXPIRED": "CANCELED", "FAILED": "REJECTED"}
WORKING = ("OPEN", "PENDING", "QUEUED", "CANCEL_QUEUED", "EDIT_QUEUED")
UNCLEAR = {"", "UNKNOWN_FAILURE_REASON", "UNKNOWN_ERROR", "COMMANDER_REJECTED_NEW_ORDER"}   # may hide an accepted order
TOO_WIDE = ("PRICE_BAND", "TOO_FAR_FROM_MARKET", "INVALID_LIMIT_PRICE")


class ApiError(Exception):
    def __init__(self, status: int, body: str):
        super().__init__(f"HTTP {status}: {body[:200]}"); self.status = status


class HttpTransport:
    """Signed requests. The key is read from a file on this machine and never logged."""

    def __init__(self, key_file: str, base: str = f"https://{HOST}", timeout: float = 10.0):
        with open(key_file, encoding="utf-8") as f:
            k = json.load(f)
        self._name, self._secret = k.get("name") or k["id"], k["privateKey"]
        self.base, self.timeout = base, timeout

    def __repr__(self) -> str:
        return "HttpTransport(key hidden)"

    def _token(self, method: str, path: str) -> str:
        import base64
        import jwt                                      # PyJWT and cryptography: only needed for real orders
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ed25519
        if self._secret.lstrip().startswith("-----BEGIN"):
            key, alg = serialization.load_pem_private_key(self._secret.encode(), password=None), "ES256"
            if isinstance(key, ed25519.Ed25519PrivateKey):
                alg = "EdDSA"
        else:
            key, alg = ed25519.Ed25519PrivateKey.from_private_bytes(base64.b64decode(self._secret)[:32]), "EdDSA"
        now = int(time.time())
        return jwt.encode(dict(sub=self._name, iss="cdp", nbf=now, exp=now + 120, uri=f"{method} {HOST}{path}"), key, algorithm=alg,
                          headers=dict(kid=self._name, nonce=secrets.token_hex()))

    def call(self, method: str, path: str, params: Optional[list] = None, body: Optional[dict] = None) -> dict:
        """ExchangeDown = certainly nothing happened. UnknownOutcome = a POST that may have worked. ApiError = a clear no."""
        path = ROOT + path
        req = urllib.request.Request(self.base + path + ("?" + urllib.parse.urlencode(params) if params else ""), method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": f"Bearer {self._token(method, path)}", "Content-Type": "application/json", "User-Agent": "apex"})
        lost = UnknownOutcome if method == "POST" else ExchangeDown
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                text = e.read().decode(errors="replace")
            except (OSError, http.client.HTTPException):
                text = "(no text)"
            if e.code in (401, 403, 429):
                raise ExchangeDown(f"Coinbase answered {e.code}: {text[:200]}") from None
            if e.code >= 500 or e.code == 408:
                raise lost(f"Coinbase answered {e.code}") from None
            raise ApiError(e.code, text) from None
        except urllib.error.URLError as e:
            if isinstance(e.reason, (socket.gaierror, ConnectionRefusedError, ssl.SSLCertVerificationError)):
                raise ExchangeDown(f"no connection: {e.reason}") from None      # it never left this machine
            raise lost(f"{e.reason}") from None
        except (OSError, http.client.HTTPException, ValueError) as e:
            raise lost(f"{type(e).__name__}: {e}") from None


class CoinbaseFutures:
    def __init__(self, transport: Any, db_path: str, ticks: dict[str, float], price: Callable[[str], float], sizes: dict[str, float],
                 max_order_usd: float, armed: bool = False, entries: bool = False, clock: Callable[[], float] = time.time, sleep: Callable[[float], None] = time.sleep,
                 uid: Callable[[str], str] = lambda cid: str(uuid.uuid5(NAMESPACE, cid))):
        self.t, self.ticks, self.price, self.sizes = transport, ticks, price, sizes
        self.max_order_usd, self.armed, self.entries, self.clock, self.sleep, self.uid = max_order_usd, armed, entries, clock, sleep, uid
        self.by_product = {PRODUCTS[s][1]: s for s in ticks}
        self.db = sqlite3.connect(db_path, timeout=5, isolation_level=None); self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            create table if not exists x_orders(client_id text primary key, uid text unique not null, order_id text, symbol text, created integer, ref real);
            create table if not exists x_width(symbol text primary key, n integer);""")

    # ---------------------------------------------------------------- reading an order
    def _view(self, client_id: str, o: dict) -> OrderView:
        status = STATUS.get(o.get("status", ""))
        filled = float(o.get("filled_size") or 0); price = float(o.get("average_filled_price") or 0)
        if status is None or filled != int(filled) or filled < 0 or (filled and price <= 0):
            raise ExchangeDown(f"order {client_id} makes no sense: status {o.get('status')}, filled {o.get('filled_size')} at {o.get('average_filled_price')}")
        if status == "REJECTED" and filled:
            status = "CANCELED"                                             # part of it did happen
        return OrderView(client_id, status, int(filled), price, status == "OPEN" and o.get("trigger_status") == "STOP_TRIGGERED")

    def _read(self, client_id: str, order_id: str) -> OrderView:
        try:
            return self._view(client_id, self.t.call("GET", f"/orders/historical/{order_id}")["order"])
        except (ApiError, KeyError, TypeError, ValueError) as e:
            raise ExchangeDown(f"cannot read order {client_id}: {e}") from e

    def _pages(self, params: list) -> list[dict]:
        out, cursor = [], None
        for _ in range(20):
            try:
                r = self.t.call("GET", "/orders/historical/batch", params + [("limit", "100")] + ([("cursor", cursor)] if cursor else []))
                out += r["orders"]
            except (ApiError, KeyError, TypeError) as e:
                raise ExchangeDown(f"cannot list orders: {e}") from e
            if not r.get("has_next"):
                return out
            cursor = r.get("cursor")
            if not cursor:
                break
        raise ExchangeDown("the order list never ends")                     # half a list must not pass for a whole one

    def _row(self, client_id: str) -> Optional[sqlite3.Row]:
        return self.db.execute("select * from x_orders where client_id=?", (client_id,)).fetchone()

    def get_order(self, client_id: str) -> Optional[OrderView]:
        row = self._row(client_id)
        if row is None:
            return None                                                     # written down before sending, so never sent
        if row["order_id"]:
            return self._read(client_id, row["order_id"])
        since = datetime.fromtimestamp(row["created"] - 300, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for o in self._pages([("product_ids", PRODUCTS[row["symbol"]][1]), ("start_date", since)]):
            if o.get("client_order_id") == row["uid"]:
                self.db.execute("update x_orders set order_id=? where client_id=?", (o["order_id"], client_id))
                return self._view(client_id, o)
        return None

    def _settle(self, client_id: str, order_id: str, tries: int = 6) -> OrderView:
        """Coinbase accepts first and acts a moment later. Give it that moment. Something was sent, so a failed read is
        never "nothing happened"."""
        try:
            for i in range(tries):
                v = self._read(client_id, order_id)
                if v.status != "OPEN" or i == tries - 1:
                    return v
                self.sleep(0.3 * (i + 1))
        except ExchangeDown as e:
            raise UnknownOutcome(f"sent, but {e}") from e
        raise AssertionError("unreachable")

    # ---------------------------------------------------------------- sending
    def submit(self, rq: OrderRequest) -> OrderView:
        if not self.armed:
            raise OrderRejected("real orders are switched off")
        if rq.symbol not in self.ticks or rq.side not in (1, -1) or type(rq.qty) is not int or rq.qty < 1:
            raise OrderRejected(f"not an order this engine may send: {rq}")
        ref = rq.stop_price
        if rq.client_id.count(":") == 1:                                    # a new position. Exits and stops never wait for a price
            if not self.entries:
                raise OrderRejected("new positions are switched off")
            try:
                ref = float(self.price(rq.symbol))
            except Exception as e:
                raise ExchangeDown(f"no price to check the size with: {e}") from e
            usd = rq.qty * self.sizes[rq.symbol] * ref
            if not 0 < usd <= self.max_order_usd:
                raise OrderRejected(f"${usd:,.0f} is over the ${self.max_order_usd:,.0f} limit per order")
        self.db.execute("insert or ignore into x_orders(client_id,uid,symbol,created,ref) values(?,?,?,?,?)",
                        (rq.client_id, self.uid(rq.client_id), rq.symbol, int(self.clock()), ref))
        try:
            r = self.t.call("POST", "/orders", body=dict(client_order_id=self.uid(rq.client_id), product_id=PRODUCTS[rq.symbol][1],
                                                         side="BUY" if rq.side > 0 else "SELL", order_configuration=self._config(rq)))
        except ApiError as e:
            raise OrderRejected(str(e)) from e
        if r.get("success") is True and (r.get("success_response") or {}).get("order_id"):
            order_id = r["success_response"]["order_id"]
            self.db.execute("update x_orders set order_id=? where client_id=?", (order_id, rq.client_id))
            return self._settle(rq.client_id, order_id, 6 if rq.stop_price is None else 1)
        e = r.get("error_response") or {}
        why = next((e[k] for k in ("new_order_failure_reason", "error", "preview_failure_reason") if e.get(k) and e[k] not in UNCLEAR), "")
        if r.get("success") is not False or not why:
            raise UnknownOutcome(f"unclear answer: {json.dumps(r)[:300]}")
        if rq.stop_price is not None and any(w in why for w in TOO_WIDE):
            self.db.execute("insert into x_width values(?,1) on conflict(symbol) do update set n=min(n+1,?)", (rq.symbol, len(WIDTHS) - 1))
        raise OrderRejected(f"{why} {e.get('error_details') or e.get('message') or ''}".strip())

    def _config(self, rq: OrderRequest) -> dict:
        if rq.stop_price is None:
            return {"market_market_ioc": {"base_size": str(rq.qty)}}
        tick = self.ticks[rq.symbol]; n = self.db.execute("select n from x_width where symbol=?", (rq.symbol,)).fetchone()
        limit = round(rq.stop_price * (1 + rq.side * WIDTHS[n["n"] if n else 0]) / tick) * tick
        text = lambda p: f"{p:.8f}".rstrip("0").rstrip(".")
        return {"stop_limit_stop_limit_gtc": {"base_size": str(rq.qty), "limit_price": text(limit), "stop_price": text(rq.stop_price),
                                              "stop_direction": "STOP_DIRECTION_STOP_UP" if rq.side > 0 else "STOP_DIRECTION_STOP_DOWN"}}

    def preview(self, rq: OrderRequest) -> list[str]:
        """Ask Coinbase whether it would accept this order. Places nothing. Returns its objections."""
        r = self.t.call("POST", "/orders/preview", body=dict(product_id=PRODUCTS[rq.symbol][1], side="BUY" if rq.side > 0 else "SELL",
                                                             order_configuration=self._config(rq)))
        return [str(e) for e in r.get("errs") or []]

    def key_rights(self) -> dict:
        return self.t.call("GET", "/key_permissions")

    def slippage(self, client_id: str, side: int, avg_price: float) -> Optional[float]:
        """How much worse the fill was than the price we expected (entries) or the trigger (stops). None = not known."""
        row = self._row(client_id)
        return side * (avg_price / row["ref"] - 1) if row and row["ref"] and avg_price else None

    def cancel(self, client_id: str) -> OrderView:
        v = self.get_order(client_id)
        if v is None or v.status != "OPEN":
            raise OrderRejected("nothing to cancel")
        try:
            r = self.t.call("POST", "/orders/batch_cancel", body={"order_ids": [self._row(client_id)["order_id"]]})["results"][0]
        except (ApiError, KeyError, IndexError, TypeError) as e:
            raise UnknownOutcome(f"cancel {client_id}: {e}") from e
        if not r.get("success") and r.get("failure_reason") != "DUPLICATE_CANCEL_REQUEST":
            raise OrderRejected(f"cancel refused: {r.get('failure_reason')}")
        return self._settle(client_id, self._row(client_id)["order_id"])    # still OPEN here means: not confirmed yet

    # ---------------------------------------------------------------- the account
    def open_orders(self) -> list[OrderView]:
        known = {r["uid"]: r["client_id"] for r in self.db.execute("select uid, client_id from x_orders")}
        found = {}
        for status in WORKING:                                              # one at a time: older versions refuse a mix
            for o in self._pages([("product_type", "FUTURE"), ("order_status", status)]):
                found[o["order_id"]] = o
        try:
            return [self._view(known.get(o.get("client_order_id"), f"unknown {o['order_id']}"), o) for o in found.values()]
        except (KeyError, TypeError, ValueError) as e:
            raise ExchangeDown(f"cannot read open orders: {e}") from e

    def positions(self) -> dict[str, int]:
        out: dict[str, int] = {}
        try:
            for p in self.t.call("GET", "/cfm/positions")["positions"]:
                n = float(p["number_of_contracts"]); side = {"LONG": 1, "SHORT": -1}.get(p["side"].split("_")[-1])
                if n == 0:
                    continue
                if side is None or n != int(n) or n < 0:
                    raise ValueError(f"{p['side']} {n}")
                name = self.by_product.get(p["product_id"], p["product_id"])         # a stranger shows up as a mismatch
                out[name] = out.get(name, 0) + side * int(n)
            return out
        except (ApiError, KeyError, TypeError, ValueError, AttributeError) as e:
            raise ExchangeDown(f"cannot read positions: {e}") from e

    def equity(self) -> float:
        """Two ways to add it up. If they differ a lot, one of our assumptions is wrong: say so instead of picking one."""
        try:
            b = self.t.call("GET", "/cfm/balance_summary")["balance_summary"]; v = lambda k: float(b[k]["value"])
            a = v("available_margin") + v("total_open_orders_hold_amount"); c = v("total_usd_balance") + v("unrealized_pnl")
        except (ApiError, KeyError, TypeError, ValueError) as e:
            raise ExchangeDown(f"cannot read the balance: {e}") from e
        if abs(a - c) > 0.05 * max(abs(a), abs(c), 1.0):
            raise ExchangeDown(f"the balance does not add up: ${a:,.2f} or ${c:,.2f}")
        return min(a, c)
