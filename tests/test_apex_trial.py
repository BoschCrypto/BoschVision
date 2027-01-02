"""The pretend exchange and the trial, on fake Coinbase replies with a controllable clock."""
import re

import pytest

from hf_trading_bot.apex_exec import trial
from hf_trading_bot.apex_exec.coinbase_read import CoinbaseRead
from hf_trading_bot.apex_exec.paper import FEE, STOP_SLIP, PaperExchange
from hf_trading_bot.apex_exec.runner import POLL
from hf_trading_bot.apex_exec.types import ExchangeDown, OrderRejected, OrderRequest
from tests.fake_ntfy import FakeNtfy
from tests.test_apex_coinbase_read import NOW, PX, Web


class Live(Web):
    """Adds the order book's depth and one-minute prices."""
    def __init__(self): super().__init__(); self.minutes = {}; self.depth = "500"

    def get(self, url):
        if "ONE_MINUTE" in url:
            if self.down and self.down in url: raise TimeoutError("no answer")
            s = "BTC" if "BIP" in url else "ETH"; a, b = (int(re.search(k + r"=(\d+)", url)[1]) for k in ("start", "end")); self.calls.append(url)
            assert b - a <= 350 * 60, "Coinbase allows 350 candles a request"
            return {"candles": [{"start": str(t), "open": o, "high": h, "low": l} for (q, t), (o, h, l) in self.minutes.items() if q == s and a <= t <= b][::-1]}
        r = super().get(url)
        if "product_book" in url:
            m, step = self.mid["BTC" if "BIP" in url else "ETH"], 5 if "BIP" in url else .5
            r["pricebook"].update(bids=[{"price": str(m - step * i), "size": self.depth} for i in (1, 2, 3)], asks=[{"price": str(m + step * i), "size": self.depth} for i in (1, 2, 3)])
        return r


@pytest.fixture
def web(): return Live()


@pytest.fixture
def ex(web, tmp_path): web.path = str(tmp_path / "t.db"); return again(web)


def again(web): return PaperExchange(web.path, CoinbaseRead(web.get, lambda: web.now), clock=lambda: web.now)
def buy(n=2, cid="a", stop=None, side=1, s="BTC"): return OrderRequest(cid, s, side, n, stop)


def test_market_order_pays_spread_and_fee(ex):
    v = ex.submit(buy()); assert v.status == "FILLED" and v.avg_price == PX["BTC"] + 5
    assert ex.equity() == pytest.approx(10_000 - 2 * .01 * 5 - FEE * 2 * .01 * v.avg_price)


def test_big_order_walks_the_book(ex, web):
    web.depth = "1"; assert ex.submit(buy(3)).avg_price == pytest.approx(PX["BTC"] + 10)


@pytest.mark.parametrize("rq,word", [(buy(stop=50_001.0, side=-1), "price step"), (buy(stop=PX["BTC"] + 500, side=-1), "through"), (buy(0), "size"), (buy(400), "margin")])
def test_refuses_what_coinbase_would(ex, rq, word):
    with pytest.raises(OrderRejected, match=word): ex.submit(rq)
    assert not ex.positions()


def test_same_id_twice_and_closed_market_are_refused(ex, web):
    ex.submit(buy())
    with pytest.raises(OrderRejected, match="duplicate"): ex.submit(buy())
    web.p["BTC"]["trading_disabled"] = True
    with pytest.raises(OrderRejected, match="closed"): ex.submit(buy(cid="b"))


def test_stop_hit_between_checks_is_found(ex, web):
    ex.submit(buy()); ex.submit(buy(cid="s", stop=50_000.0, side=-1)); t = web.now // 60 * 60
    web.minutes[("BTC", t + 300)] = (50_100, 50_200, 49_900); web.now += 900
    assert ex.positions() == {} and ex.get_order("s").avg_price == pytest.approx(50_000 * (1 - STOP_SLIP))


def test_stop_hit_while_switched_off_for_two_days_is_found(ex, web):
    ex.submit(buy(side=-1)); ex.submit(buy(cid="s", stop=52_000.0)); web.minutes[("BTC", web.now // 60 * 60 + 86_400)] = (53_000, 53_500, 52_900)
    web.now += 2 * 86_400; e = again(web); assert e.positions() == {}
    assert e.get_order("s").avg_price == pytest.approx(53_000 * (1 + STOP_SLIP))                        # it jumped over the stop: worse price


def test_price_from_before_the_stop_existed_does_not_trigger_it(ex, web):
    web.minutes[("BTC", web.now // 60 * 60)] = (50_000, 51_000, 49_000); ex.submit(buy()); ex.submit(buy(cid="s", stop=50_000.0, side=-1)); web.now += 30
    assert ex.positions() == {"BTC": 2}


def test_stop_only_fills_once(ex, web):
    ex.submit(buy()); ex.submit(buy(cid="s", stop=50_000.0, side=-1)); web.minutes[("BTC", web.now // 60 * 60 + 60)] = (50_100, 50_200, 49_900)
    for _ in range(4): web.now += 20; ex.equity()
    web.now += 900; e = ex.equity(); assert ex.positions() == {} and e == ex._get("cash")


def test_funding_longs_pay_shorts_receive(ex, web):
    ex.submit(buy(10)); ex.submit(buy(10, "b", side=-1, s="ETH")); c = ex._get("cash"); web.now += 5 * 3600; ex.equity()
    for _ in range(3): web.now += 20; ex.equity()               # looking again must not charge again
    assert c - ex._get("cash") == pytest.approx(5 * 0.000011 * (10 * .01 * PX["BTC"] - 10 * .1 * PX["ETH"]))


def test_no_prices_means_unknown_not_a_guess(ex, web):
    ex.submit(buy()); web.down = "coinbase"; web.now += 900
    for f in (ex.positions, ex.equity, lambda: ex.submit(buy(cid="z"))):
        with pytest.raises(ExchangeDown): f()
    web.down = None; assert ex.positions() == {"BTC": 2}


def test_exit_is_allowed_even_without_margin(ex, web):
    ex.submit(buy(20)); ex._set("cash", ex._get("cash") - 9_900); assert ex.submit(buy(5, "x", side=-1)).status == "FILLED"


# ---- the whole trial
@pytest.fixture
def rig(web, tmp_path, monkeypatch):
    monkeypatch.setattr(trial, "HOME", str(tmp_path)); net = FakeNtfy(); net.now = web.now
    n = trial.TrialNtfy("alerts", "cmd", net.url, timeout=2)
    r = trial.build("trial", CoinbaseRead(web.get, lambda: web.now), n, lambda: web.now)
    def go(sec):
        end = web.now + sec
        while web.now < end: web.now += POLL; net.now = web.now; r.step(web.now)
    r.step(web.now); return r, net, go


def test_trial_opens_protected_shorts_and_says_it_is_a_trial(rig):
    r, net, _ = rig; assert r.x.ex.positions()["BTC"] < 0 and len(r.x.ex.open_orders()) == 2
    assert net.on_phone() and all(m["title"].startswith("[TRIAL] ") for m in net.msgs)


def test_kill_from_the_phone_closes_the_trial(rig):
    r, net, go = rig; net.add(topic="cmd", message="kill"); go(POLL); assert not r.x.ex.positions() and not r.x.ex.open_orders()
    assert "[TRIAL] Everything is closed" in [m["title"] for m in net.on_phone()]


def test_stop_is_reported_and_restart_changes_nothing(rig, web, tmp_path):
    r, net, go = rig; web.minutes[("BTC", web.now // 60 * 60 + 600)] = (60_000, 60_500, 59_900); go(1200)
    assert "BTC" not in r.x.ex.positions() and any(m["title"] == "[TRIAL] Closed: btc_8h_ls" and "Stop hit" in m["message"] for m in net.on_phone())
    before = (r.x.ex.positions(), len(r.led.orders())); r2 = trial.build("trial", CoinbaseRead(web.get, lambda: web.now), r.phone.ntfy, lambda: web.now)
    r2.step(web.now); assert (r2.x.ex.positions(), len(r2.led.orders())) == before


def test_report_and_uptime(rig, monkeypatch, web):
    r, _, go = rig; web.down = "coinbase"; go(1800); web.down = None; go(120)
    monkeypatch.setattr(trial, "CoinbaseRead", lambda: CoinbaseRead(web.get, lambda: web.now)); monkeypatch.setattr(trial, "PaperExchange", lambda p, c: PaperExchange(p, c, clock=lambda: web.now))
    t = trial.report(); assert "Pretend account $" in t and "btc_8h_ls" in t and "exchange_unreachable" in t and re.search(r"longest silence (2\d|3\d) minutes", t)


def test_practice_opens_two_trades_once(web, tmp_path, monkeypatch):
    monkeypatch.setattr(trial, "HOME", str(tmp_path)); net = FakeNtfy(); net.now = web.now
    r = trial.build("practice", CoinbaseRead(web.get, lambda: web.now), trial.TrialNtfy("alerts", "cmd", net.url), lambda: web.now)
    for _ in range(2): trial.open_practice_trades(r, web.now)
    assert set(r.x.ex.positions()) == {"BTC", "ETH"} and len(r.x.ex.open_orders()) == 2


def test_two_windows_cannot_count_one_stop_twice(ex, web):
    ex.submit(buy()); ex.submit(buy(cid="s", stop=50_000.0, side=-1)); other = again(web); row = other._row("s")
    web.minutes[("BTC", web.now // 60 * 60 + 60)] = (50_100, 50_200, 49_900); web.now += 900; e = ex.equity()
    other._fill("s", row["side"], row["qty"], 40_000.0, .01, web.now); assert other.equity() == e and other.positions() == {}


def test_crash_while_filling_leaves_nothing_behind(ex, web, monkeypatch):
    real = ex._set
    def die(k, v):
        if k == "cash": raise KeyboardInterrupt
        real(k, v)
    monkeypatch.setattr(ex, "_set", die)
    with pytest.raises(KeyboardInterrupt): ex.submit(buy())
    e = again(web); assert e.positions() == {} and not e.open_orders() and e.equity() == 10_000


def test_report_changes_nothing(rig, web, monkeypatch):
    r, _, _ = rig; web.minutes[("BTC", web.now // 60 * 60 + 60)] = (60_000, 60_500, 59_900); web.now += 900
    monkeypatch.setattr(trial, "CoinbaseRead", lambda: CoinbaseRead(web.get, lambda: web.now)); trial.report()
    assert r.x.ex._net()["BTC"] < 0


def test_only_one_window():
    a = trial._only_one_window(0); port = a.getsockname()[1]
    assert trial._only_one_window(port) is None; a.close()


def test_stopping_on_purpose_cancels_the_silence_alarm(rig):
    r, net, _ = rig; assert any(m.get("sequence_id") for m in net.msgs); r.phone.ntfy.cancel_silence_alarm(); assert not any(m.get("sequence_id") for m in net.msgs)


def test_it_cannot_reach_an_order_endpoint():
    import inspect
    from hf_trading_bot.apex_exec import paper
    for m in (paper, trial): assert not re.search(r"urlopen|requests|/orders|POST|Authorization", inspect.getsource(m))
