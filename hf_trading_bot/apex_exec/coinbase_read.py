"""Reads Coinbase's PUBLIC market data. No key, no login, and no way to place an order from this file.

    python -m hf_trading_bot.apex_exec.coinbase_read        print what it sees and what the engines would want

Signals come from the spot price (the rules were tested on spot); orders would go to the perpetual-style futures.
So `feed` first checks that the contract is the one our sizing assumes, is open, and agrees with spot.
"""
from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

from .signals import ENGINES, HOUR, Bar, check, decide

SPOT, PERP = "https://api.exchange.coinbase.com", "https://api.coinbase.com/api/v3/brokerage/market"
PRODUCTS = {"BTC": ("BTC-USD", "BIP-20DEC30-CDE"), "ETH": ("ETH-USD", "ETP-20DEC30-CDE")}
HISTORY = 200 * 24             # hours; long enough that the slowest average no longer remembers where it started
PAGE = 300
MAX_GAP = 0.02                 # futures and spot further apart than this: do not trust either
MAX_BOOK_AGE = 300


class BadMarket(Exception):
    """Coinbase answered, but with something the engine must not trade on."""


def http_get(url: str) -> Any:
    """The only network call in this file: a plain GET, tried three times."""
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "research-client", "Cache-Control": "no-cache"})
            with urllib.request.urlopen(req, timeout=10) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if attempt == 2 or (e.code < 500 and e.code != 429):
                raise
        except (OSError, http.client.HTTPException, ValueError):      # no answer, or half of one
            if attempt == 2:
                raise
        time.sleep(1 + attempt)


@dataclass(frozen=True)
class Contract:
    product_id: str
    root: str
    size: float
    tick: float
    open: bool
    why_closed: str
    bid: float
    ask: float
    book_time: int
    spot: float
    funding_hourly: float
    margin_long: float
    margin_short: float

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2

    @property
    def spread(self) -> float:
        return (self.ask - self.bid) / self.mid

    @property
    def gap(self) -> float:
        return self.mid / self.spot - 1


def _unix(s: str) -> int:
    return int(datetime.fromisoformat(s.split(".")[0].rstrip("Z")).replace(tzinfo=timezone.utc).timestamp())


class CoinbaseRead:
    def __init__(self, get: Callable[[str], Any] = http_get, clock: Callable[[], float] = time.time, history: int = HISTORY):
        self.get, self.clock, self.history = get, clock, history
        self._bars: dict[str, dict[int, Bar]] = {}

    def bars(self, symbol: str) -> list[Bar]:
        """Finished hourly bars, oldest first. The first call loads everything, later ones only the end."""
        now = int(self.clock()); end = now // HOUR * HOUR           # the running hour is left out
        first = end - self.history * HOUR
        have = dict(self._bars.get(symbol, {}))
        s = max(first, max(have) - 6 * HOUR) if have else first
        while s < end:
            e = min(s + PAGE * HOUR, end)
            url = f"{SPOT}/products/{PRODUCTS[symbol][0]}/candles?granularity=3600&start={s}&end={e - 1}"
            for t, low, high, open_, close, *_ in self.get(url):
                if s <= t < e:
                    have[int(t)] = Bar(int(t), float(open_), float(high), float(low), float(close))
            s = e
        have = {t: b for t, b in have.items() if t >= first}
        if len(have) < 0.98 * self.history:
            raise BadMarket(f"only {len(have)} of {self.history} hours of history")
        self._bars[symbol] = have                                    # kept only once complete
        return [have[t] for t in sorted(have)]

    def contract(self, symbol: str) -> Contract:
        spot_id, perp_id = PRODUCTS[symbol]
        p, b = self.get(f"{PERP}/products/{perp_id}"), self.get(f"{PERP}/product_book?product_id={perp_id}&limit=1")["pricebook"]
        f, day = p["future_product_details"], p.get("fcm_trading_session_details") or {}
        flags = [k for k in ("is_disabled", "trading_disabled", "cancel_only", "limit_only", "post_only", "view_only", "auction_mode") if p.get(k)]
        if not day.get("is_session_open"):
            flags.append("session closed")
        if not b["bids"] or not b["asks"]:
            raise BadMarket(f"{perp_id}: empty order book")
        m = f.get("overnight_margin_rate") or {}
        return Contract(p["product_id"], f["contract_root_unit"], float(f["contract_size"]), float(p["price_increment"]), not flags, ", ".join(flags),
                        float(b["bids"][0]["price"]), float(b["asks"][0]["price"]), _unix(b["time"]),
                        float(self.get(f"{SPOT}/products/{spot_id}/ticker")["price"]), float(f.get("funding_rate") or 0),
                        float(m.get("long_margin_rate") or 0), float(m.get("short_margin_rate") or 0))

    def problem(self, symbol: str, c: Contract) -> str | None:
        """A reason not to trade this contract now. A wide spread is not one: it must never block an exit."""
        for spec, _ in ENGINES.values():
            if spec.symbol == symbol and (c.root, c.size, c.tick) != (symbol, spec.contract_size, spec.tick):
                return f"contract changed: {c.root} {c.size} step {c.tick}, expected {symbol} {spec.contract_size} step {spec.tick}"
        if not c.open:
            return f"market not open ({c.why_closed})"
        if not 0 < c.bid < c.ask or not c.spot > 0:
            return f"impossible quote: bid {c.bid}, ask {c.ask}, spot {c.spot}"
        if self.clock() - c.book_time > MAX_BOOK_AGE:
            return f"order book is {(self.clock() - c.book_time) / 60:.0f} minutes old"
        if abs(c.gap) > MAX_GAP:
            return f"futures and spot disagree by {c.gap:+.1%}"
        return None

    def feed(self, symbol: str) -> list[Bar]:
        """What run_once() calls. Anything wrong raises, which means: no signals, stops untouched, alert sent."""
        why = self.problem(symbol, self.contract(symbol))
        if why:
            raise BadMarket(why)
        return self.bars(symbol)


def main() -> int:
    cb, bad = CoinbaseRead(), 0
    for symbol in PRODUCTS:
        c, bars = cb.contract(symbol), cb.bars(symbol)
        now = int(time.time()); why = cb.problem(symbol, c) or check(bars, now); bad += bool(why)
        print(f"{symbol}: {c.product_id}  bid {c.bid:,.2f}  ask {c.ask:,.2f}  spread {c.spread:.3%}  spot {c.spot:,.2f}  gap {c.gap:+.3%}")
        print(f"     {c.size} {c.root} per contract, step ${c.tick:g}, funding {c.funding_hourly * 8760:+.1%}/yr, overnight margin long {c.margin_long:.1%} short {c.margin_short:.1%}")
        print(f"     {len(bars)} hourly bars to {datetime.fromtimestamp(bars[-1].t + HOUR, timezone.utc):%Y-%m-%d %H:%M} UTC   " + (f"PROBLEM: {why}" if why else "all checks passed"))
        for key, (spec, _) in ENGINES.items():
            if spec.symbol == symbol:
                say = lambda s: {None: "nothing"}.get(s) or (s.action + {1: " long", -1: " short", 0: ""}[s.side])
                print(f"     {key:13} if flat: {say(decide(key, bars, now, 0)):12} if long: {say(decide(key, bars, now, 1)):8} if short: {say(decide(key, bars, now, -1))}")
    return bad


if __name__ == "__main__":
    raise SystemExit(main())
