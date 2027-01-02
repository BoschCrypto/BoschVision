"""The Coinbase order adapter: its own rules, then everything the executor is tested on, run through it."""
import base64
import inspect
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

import tests.test_apex_exec as direct
from hf_trading_bot.apex_exec import ExchangeDown, Executor, OrderRejected, OrderRequest, UnknownOutcome
from hf_trading_bot.apex_exec import coinbase_orders as co
from hf_trading_bot.apex_exec.ledger import Ledger
from tests.apex_fake_exchange import FakeExchange
from tests.fake_coinbase import FakeCoinbase, adapter


class Rig(direct.Rig):
    """The scripted tests' rig, with the adapter between the executor and the exchange."""
    dup = "return"
    def boot(self): self.x = Executor(adapter(self.ex, self.path, dup=self.dup), Ledger(self.path), [direct.A, direct.B, direct.C], alert=lambda *a: self.alerts.append(a))


@pytest.fixture(params=["return", "refuse"])
def rig(tmp_path, request):
    if request.param == "return" and request.function.__name__ in FASTER: pytest.skip("found at once when a used id returns the first order: see below")
    return type("R", (Rig,), dict(dup=request.param))(tmp_path)


FASTER = {"test_accepted_order_that_is_slow_to_appear", "test_order_invisible_for_longer_than_we_assume"}
for _n, _f in inspect.getmembers(direct, inspect.isfunction):
    if _n.startswith("test_") and "rig" in inspect.signature(_f).parameters: globals()["test_via_coinbase_" + _n[5:]] = _f


@pytest.fixture
def fx(): return FakeExchange(now=1_800_000_000)


def rq(cid="e:1", qty=2, side=-1, stop=None, s="BTC"): return OrderRequest(cid, s, side, qty, stop)


def test_switched_off_by_default(fx, tmp_path):
    a = co.CoinbaseFutures(FakeCoinbase(fx), str(tmp_path / "d"), fx.tick, lambda s: 1.0, fx.size, 1e9)
    with pytest.raises(OrderRejected, match="switched off"): a.submit(rq())
    assert not a.entries
    assert not a.t.posts and a.positions() == {}


@pytest.mark.parametrize("order", [rq(), rq("e:1:stop1", 2, 1, 52_000.0), rq("e:1:exit1", 2, 1)], ids=["entry", "stop", "exit"])
@pytest.mark.parametrize("how", ["default", "off"])
def test_main_switch_alone_blocks_every_kind_of_order(fx, tmp_path, order, how):
    kw = {} if how == "default" else dict(armed=False)
    a = co.CoinbaseFutures(FakeCoinbase(fx), str(tmp_path / "d"), fx.tick, lambda s: 1.0, fx.size, 1e9, entries=True, **kw)
    with pytest.raises(OrderRejected, match="switched off"): a.submit(order)
    assert not a.t.posts and not fx.orders


def test_dollar_limit_stops_entries_but_never_exits_or_stops(fx, tmp_path):
    a = adapter(fx, str(tmp_path / "d"), max_order_usd=600)
    with pytest.raises(OrderRejected, match="limit"): a.submit(rq(qty=2))
    assert not a.t.posts; a.submit(rq(qty=1)); a.submit(rq("e:1:stop1", 5, 1, 52_000.0)); a.submit(rq("e:1:exit1", 5, 1)); assert len(a.t.posts) == 3


@pytest.mark.parametrize("bad", [rq(s="SOL"), rq(qty=0), rq(side=2), rq(qty=1.5), rq(qty=True)])
def test_odd_orders_never_leave(fx, tmp_path, bad):
    a = adapter(fx, str(tmp_path / "d"))
    with pytest.raises(OrderRejected): a.submit(bad)
    assert not a.t.posts


def test_stop_is_wide_and_on_the_price_step(fx, tmp_path):
    a = adapter(fx, str(tmp_path / "d")); a.submit(rq("e:1:stop1", 3, 1, 52_005.0)); c = a.t.posts[0]["order_configuration"]["stop_limit_stop_limit_gtc"]
    assert c == dict(base_size="3", stop_price="52005", limit_price="54605", stop_direction="STOP_DIRECTION_STOP_UP")


def test_narrower_stop_when_the_price_band_refuses_and_it_is_remembered(tmp_path):
    r = Rig(tmp_path); r.x.ex.t.band = 0.02; r.enter(); r.ok("btc8"); stops = [p for p in r.x.ex.t.posts if "stop" in p["client_order_id"]]
    assert len(stops) == 3; r.x.ex.t.band = 0.02; r.tick(direct.Signal("btc8", "exit", r.t + 1)); r.x.ex.t.posts.clear(); r.enter(); r.ok("btc8")
    assert len([p for p in r.x.ex.t.posts if "stop" in p["client_order_id"]]) == 1


def test_same_id_is_sent_with_the_same_uuid_and_makes_one_order(fx, tmp_path):
    a = adapter(fx, str(tmp_path / "d"), uid=co.CoinbaseFutures.__init__.__defaults__[-1]); a.submit(rq()); a.submit(rq())
    ids = [p["client_order_id"] for p in a.t.posts]; assert ids[0] == ids[1] and len(ids[0]) == 36 and fx.net == {"BTC": -2}


def test_long_order_lists_are_read_to_the_end(fx, tmp_path):
    a = adapter(fx, str(tmp_path / "d"), transport=FakeCoinbase(fx, page=2))
    for i in range(7): a.submit(rq(f"e:1:stop{i}", 1, 1, 52_000.0))
    assert len(a.open_orders()) == 7
    a.db.execute("update x_orders set order_id=null"); assert a.get_order("e:1:stop6").status == "OPEN"


def test_lost_answer_is_cleared_up_at_once_when_a_used_id_returns_the_first_order(tmp_path):
    r = Rig(tmp_path); cid = f"btc8:{direct.T0 + direct.STEP}"; r.ex.hidden = {cid: r.t + 9999}; r.ex.faults = [("submit", "lost_reply")]
    assert r.enter(); r.ok("btc8"); assert len([c for c in r.ex.orders if c == cid]) == 1


def test_accepted_but_unreadable_is_unknown_never_nothing_happened(fx, tmp_path):
    a = adapter(fx, str(tmp_path / "d")); fx.faults = [("get_order", "down")]
    with pytest.raises(UnknownOutcome): a.submit(rq())
    assert fx.net == {"BTC": -2} and a.get_order("e:1").status == "FILLED"
    a.submit(rq("e:1:stop1", 2, 1, 52_000.0)); real = a.t.call
    def call(m, p, *x, **k):
        r = real(m, p, *x, **k)
        if p.endswith("batch_cancel"): fx.faults = [("get_order", "down")]
        return r
    a.t.call = call
    with pytest.raises(UnknownOutcome): a.cancel("e:1:stop1")


def test_refused_cancel_is_reported(fx, tmp_path):
    a = adapter(fx, str(tmp_path / "d")); a.submit(rq("e:1:stop1", 2, 1, 52_000.0)); real = a.t.call
    a.t.call = lambda m, p, *x, **k: dict(results=[dict(success=False, failure_reason="COMMANDER_REJECTED_CANCEL_ORDER")]) if p.endswith("batch_cancel") else real(m, p, *x, **k)
    with pytest.raises(OrderRejected, match="COMMANDER"): a.cancel("e:1:stop1")


class Says:
    """Answers whatever the test wants."""
    def __init__(self, **a): self.a = a
    def call(self, method, path, params=None, body=None):
        r = self.a[path.split("/")[-1]]
        if isinstance(r, Exception): raise r
        return r


@pytest.mark.parametrize("answer", [dict(success=False), {}, dict(success=True), dict(success=False, error_response=dict(error="UNKNOWN_FAILURE_REASON"))])
def test_unclear_answer_is_unknown_not_refused(fx, tmp_path, answer):
    with pytest.raises(UnknownOutcome): adapter(fx, str(tmp_path / "d"), transport=Says(orders=answer)).submit(rq())


@pytest.mark.parametrize("o", [dict(status="NEW_THING", filled_size="0"), dict(status="FILLED", filled_size="0.02", average_filled_price="50000"), dict(status="FILLED", filled_size="2", average_filled_price="0")])
def test_nonsense_about_an_order_is_not_believed(fx, tmp_path, o):
    ok = dict(success=True, success_response=dict(order_id="z")); a = adapter(fx, str(tmp_path / "d"), transport=Says(orders=ok, z=dict(order=o)))
    with pytest.raises(UnknownOutcome): a.submit(rq())
    with pytest.raises(ExchangeDown): a.get_order("e:1")


def bal(a, b, hold=0, pnl=0): return dict(balance_summary=dict(available_margin=dict(value=str(a)), total_open_orders_hold_amount=dict(value=str(hold)), total_usd_balance=dict(value=str(b)), unrealized_pnl=dict(value=str(pnl))))


def test_balance_must_add_up(fx, tmp_path):
    f = lambda r: adapter(fx, str(tmp_path / "d"), transport=Says(balance_summary=r)).equity()
    assert f(bal(4_800, 5_100, hold=200, pnl=-100)) == 5_000
    for r in (bal(3_000, 5_000), {}, dict(balance_summary={})):
        with pytest.raises(ExchangeDown): f(r)


def test_positions_in_other_products_are_reported(fx, tmp_path):
    p = [dict(product_id="BIP-20DEC30-CDE", side="SHORT", number_of_contracts="3"), dict(product_id="OIL-1", side="LONG", number_of_contracts="1")]
    assert adapter(fx, str(tmp_path / "d"), transport=Says(positions=dict(positions=p))).positions() == {"BTC": -3, "OIL-1": 1}
    with pytest.raises(ExchangeDown): adapter(fx, str(tmp_path / "d"), transport=Says(positions=dict(positions=[dict(p[0], side="UNKNOWN")]))).positions()


# ---- over real HTTP
@pytest.fixture
def web(tmp_path):
    from cryptography.hazmat.primitives import serialization as s
    from cryptography.hazmat.primitives.asymmetric import ec
    key = ec.generate_private_key(ec.SECP256R1()); f = tmp_path / "key.json"
    f.write_text(json.dumps(dict(name="organizations/a/apiKeys/b", privateKey=key.private_bytes(s.Encoding.PEM, s.PrivateFormat.TraditionalOpenSSL, s.NoEncryption()).decode())))
    box = dict(code=200, body=b'{"ok":1}', seen=[], cut=False, key=key, file=str(f))

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do(self):
            box["seen"].append((self.command, self.path, self.headers["Authorization"], self.rfile.read(int(self.headers.get("Content-Length") or 0))))
            if box["cut"]: self.connection.close(); return
            self.send_response(box["code"]); self.send_header("Content-Length", str(len(box["body"]))); self.end_headers(); self.wfile.write(box["body"])
        do_GET = do_POST = do
    srv = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    box["t"] = co.HttpTransport(box["file"], f"http://127.0.0.1:{srv.server_port}", 3); yield box; srv.shutdown()


def test_requests_are_signed_the_way_coinbase_documents(web):
    import jwt
    web["t"].call("GET", "/orders/historical/batch", [("order_status", "OPEN")]); m, path, auth, _ = web["seen"][0]
    d = jwt.decode(auth.removeprefix("Bearer "), web["key"].public_key(), algorithms=["ES256"]); h = jwt.get_unverified_header(auth[7:])
    assert path == "/api/v3/brokerage/orders/historical/batch?order_status=OPEN" and d["uri"] == "GET api.coinbase.com/api/v3/brokerage/orders/historical/batch"
    assert d["iss"] == "cdp" and d["sub"] == h["kid"] == "organizations/a/apiKeys/b" and h["nonce"] and d["exp"] - d["nbf"] == 120


def test_newer_key_type_is_understood(tmp_path):
    from cryptography.hazmat.primitives.asymmetric import ed25519
    f = tmp_path / "k"; f.write_text(json.dumps(dict(id="b", privateKey=base64.b64encode(bytes(range(64))).decode()))); import jwt
    d = jwt.decode(co.HttpTransport(str(f))._token("GET", "/x"), ed25519.Ed25519PrivateKey.from_private_bytes(bytes(range(32))).public_key(), algorithms=["EdDSA"]); assert d["sub"] == "b"


@pytest.mark.parametrize("code,get,post", [(500, ExchangeDown, UnknownOutcome), (503, ExchangeDown, UnknownOutcome), (429, ExchangeDown, ExchangeDown), (401, ExchangeDown, ExchangeDown), (400, co.ApiError, co.ApiError)])
def test_error_codes(web, code, get, post):
    web["code"] = code
    with pytest.raises(get): web["t"].call("GET", "/x")
    with pytest.raises(post): web["t"].call("POST", "/orders", body={})


def test_cut_connection_after_sending_an_order_is_unknown(web):
    web["cut"] = True
    with pytest.raises(UnknownOutcome): web["t"].call("POST", "/orders", body={})
    with pytest.raises(ExchangeDown): web["t"].call("GET", "/x")
    web["cut"] = False; web["body"] = b"<html>"
    with pytest.raises(UnknownOutcome): web["t"].call("POST", "/orders", body={})


def test_no_connection_at_all_means_nothing_was_sent(web):
    web["t"].base = "http://127.0.0.1:1"
    with pytest.raises(ExchangeDown): web["t"].call("POST", "/orders", body={})


def test_the_key_never_shows(web): assert "BEGIN" not in repr(web["t"]) and "apiKeys" not in repr(web["t"])


def test_only_the_live_program_can_reach_this_file():
    import glob, os
    for p in glob.glob(os.path.dirname(co.__file__) + "/*.py"):
        text = open(p, encoding="utf-8").read()
        if not p.endswith(("coinbase_orders.py", "live.py", "__init__.py")): assert "coinbase_orders" not in text and "live import" not in text, p


def test_exits_and_stops_never_wait_for_a_price(fx, tmp_path):
    a = adapter(fx, str(tmp_path / "d")); a.submit(rq())
    def broken(s): raise RuntimeError("no prices")
    a.price = broken; a.submit(rq("e:1:stop1", 2, 1, 52_000.0)); assert a.submit(rq("e:1:exit1", 2, 1)).status == "FILLED"
    with pytest.raises(ExchangeDown): a.submit(rq("e:2"))


def test_entries_off_still_protects_and_closes(fx, tmp_path):
    a = adapter(fx, str(tmp_path / "d")); a.submit(rq()); a.entries = False
    with pytest.raises(OrderRejected, match="new positions"): a.submit(rq("e:2"))
    a.submit(rq("e:1:stop1", 2, 1, 52_000.0)); assert a.submit(rq("e:1:exit1", 2, 1)).status == "FILLED"
