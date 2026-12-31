"""The read-only Coinbase connection, against replies shaped like the real ones of 2026-12-31."""
import copy
import inspect
import re
from datetime import datetime, timezone

import pytest

from hf_trading_bot.apex_exec import ENGINES, Executor, coinbase_read as cr
from hf_trading_bot.apex_exec.ledger import Ledger
from hf_trading_bot.apex_exec.signals import HOUR, check, run_once
from tests.apex_fake_exchange import FakeExchange

NOW = 1_798_700_400 // (8 * HOUR) * 8 * HOUR + 90
PX = {"BTC": 50_925.0, "ETH": 1_642.0}


class Web:
    def __init__(self):
        self.now, self.calls, self.down, self.drop = NOW, [], None, set()
        self.p = {s: {"product_id": cr.PRODUCTS[s][1], "price_increment": step, "trading_disabled": False, "fcm_trading_session_details": {"is_session_open": True},
                      "future_product_details": {"contract_root_unit": s, "contract_size": size, "funding_rate": "0.000011",
                                                 "overnight_margin_rate": {"long_margin_rate": "0.21025", "short_margin_rate": "0.256625"}}}
                  for s, step, size in (("BTC", "5", "0.01"), ("ETH", "0.5", "0.1"))}
        self.mid, self.spot, self.half, self.age = dict(PX), dict(PX), 0.0002, 0

    def get(self, url):
        self.calls.append(url)
        if self.down and self.down in url: raise TimeoutError("no answer")
        s = "ETH" if "ET" in url.split("products/")[-1].split("product_id=")[-1][:3] else "BTC"
        if "candles" in url:
            a, b = (int(re.search(k + r"=(\d+)", url)[1]) for k in ("start", "end"))
            return [[t, p * .998, p * 1.002, p, p, 1.0] for t in range(a // HOUR * HOUR, b + 1, HOUR)[::-1] if t not in self.drop
                    for p in [PX[s] * (1 + (NOW - t) / HOUR * .0002)]]               # a steady decline into now
        if "ticker" in url: return {"price": str(self.spot[s])}
        if "product_book" in url:
            t = datetime.fromtimestamp(self.now - self.age, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.127150Z")
            return {"pricebook": {"bids": [{"price": str(self.mid[s] * (1 - self.half)), "size": "15"}], "asks": [{"price": str(self.mid[s] * (1 + self.half)), "size": "240"}], "time": t}}
        return copy.deepcopy(self.p[s])


@pytest.fixture
def web(): return Web()


@pytest.fixture
def cb(web): return cr.CoinbaseRead(web.get, lambda: web.now)


def test_reads_full_history_in_order(cb, web):
    b = cb.bars("BTC"); assert len(b) == cr.HISTORY and check(b, web.now) is None and b[-1].t + HOUR == NOW - 90
    assert b[-1].h > b[-1].o > b[-1].l > 0                      # Coinbase sends low before high


def test_later_calls_fetch_only_the_end(cb, web):
    cb.bars("BTC"); n = len(web.calls); web.now += HOUR; b = cb.bars("BTC")
    assert len(web.calls) == n + 1 and len(b) == cr.HISTORY and b[-1].t + HOUR == web.now - 90


def test_the_running_hour_is_never_used(cb, web):
    web.now += 1800; assert cb.bars("BTC")[-1].t + HOUR <= web.now


def test_a_late_bar_is_picked_up_next_time(cb, web):
    last = NOW - 90 - HOUR; web.drop = {last}; assert cb.bars("BTC")[-1].t < last
    web.drop = set(); web.now += 900; assert cb.bars("BTC")[-1].t == last


def test_a_failed_first_load_is_not_kept(cb, web):
    web.down = f"start={NOW - 90 - 300 * HOUR}"
    with pytest.raises(TimeoutError): cb.bars("BTC")
    web.down = None; assert len(cb.bars("BTC")) == cr.HISTORY


def test_too_little_history_is_refused(cb, web):
    web.drop = {NOW - 90 - i * HOUR for i in range(1000, 1200)}
    with pytest.raises(cr.BadMarket, match="history"): cb.bars("BTC")


def test_contract_matches_what_the_engines_assume(cb):
    for s in ("BTC", "ETH"): assert cb.problem(s, cb.contract(s)) is None


@pytest.mark.parametrize("change,word", [
    (lambda w: w.p["BTC"]["future_product_details"].update(contract_size="0.1"), "contract changed"),
    (lambda w: w.p["BTC"].update(price_increment="10"), "contract changed"),
    (lambda w: w.p["BTC"]["future_product_details"].update(contract_root_unit="ETH"), "contract changed"),
    (lambda w: w.p["BTC"].update(trading_disabled=True), "not open"),
    (lambda w: w.p["BTC"]["fcm_trading_session_details"].update(is_session_open=False), "not open"),
    (lambda w: w.p["BTC"].pop("fcm_trading_session_details"), "not open"),
    (lambda w: w.mid.update(BTC=PX["BTC"] * 1.03), "disagree"),
    (lambda w: setattr(w, "age", 900), "old"),
    (lambda w: setattr(w, "half", -0.001), "impossible")])
def test_anything_wrong_with_the_market_stops_the_feed(cb, web, change, word):
    change(web)
    with pytest.raises(cr.BadMarket, match=word): cb.feed("BTC")
    web.age, web.half = 0, 0.0002; assert cb.feed("ETH")        # the other coin carries on


def test_a_wide_spread_does_not_block_exits(cb, web):
    web.half = 0.015; assert cb.feed("BTC")


def test_joined_to_the_engine_it_opens_protected_shorts(cb, web, tmp_path):
    ex = FakeExchange(prices=dict(PX)); x = Executor(ex, Ledger(str(tmp_path / "l.db")), [e for e, _ in ENGINES.values()])
    assert run_once(x, cb.feed, web.now) and ex.net["BTC"] < 0 and ex.net["ETH"] < 0
    stops = [rq.stop_price for rq, _ in ex.orders.values() if rq.stop_price]
    assert len(stops) == 2 and all(p % 0.5 == 0 for p in stops)


def test_when_coinbase_fails_nothing_new_opens(cb, web, tmp_path):
    ex = FakeExchange(prices=dict(PX)); x = Executor(ex, Ledger(str(tmp_path / "l.db")), [e for e, _ in ENGINES.values()])
    web.down = "coinbase"; run_once(x, cb.feed, web.now); assert not ex.orders


def test_it_cannot_trade():
    src = inspect.getsource(cr)
    assert not re.search(r"POST|DELETE|method=|data=|Authorization|/orders", src) and src.count("urlopen(") == 1
    assert not [n for n in dir(cr.CoinbaseRead) if n in ("submit", "cancel")]
