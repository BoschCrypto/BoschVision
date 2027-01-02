"""Coinbase's order API as documented on 2026-12-31, on top of FakeExchange, so every fault it knows also hits the real adapter."""
from hf_trading_bot.apex_exec import ExchangeDown, OrderRejected, OrderRequest, UnknownOutcome
from hf_trading_bot.apex_exec.coinbase_orders import CoinbaseFutures
from hf_trading_bot.apex_exec.coinbase_read import PRODUCTS

NAMES = {v[1]: k for k, v in PRODUCTS.items()}
BACK = {"OPEN": "OPEN", "FILLED": "FILLED", "CANCELED": "CANCELLED", "REJECTED": "FAILED"}


class FakeCoinbase:
    def __init__(self, fx, band=0.10, page=100, dup="return"):
        self.fx, self.band, self.page, self.posts, self.dup = fx, band, page, [], dup                       # dup: the reference describes both answers to a used id
        self.objections, self.rights = [], dict(can_view=True, can_trade=True, can_transfer=False)

    def _order(self, cid):
        rq, v = self.fx.orders[cid]
        return dict(order_id="x-" + cid, client_order_id=cid, product_id=PRODUCTS[rq.symbol][1], side="BUY" if rq.side > 0 else "SELL", status=BACK[v.status], filled_size=str(v.filled),
                    average_filled_price=str(v.avg_price), trigger_status=("STOP_TRIGGERED" if v.triggered or v.filled else "STOP_PENDING") if rq.stop_price else "INVALID_ORDER_TYPE")

    def call(self, method, path, params=None, body=None):
        try: return self._call(method, path, dict(params or []), body)
        except UnknownOutcome as e:
            if method == "POST": raise
            raise ExchangeDown(str(e)) from None

    def _call(self, method, path, q, body):
        fx = self.fx; no = lambda why: dict(success=False, error_response=dict(error=why, new_order_failure_reason=why, message="no"))
        if (method, path) == ("POST", "/orders"):
            self.posts.append(body); (kind, c), = body["order_configuration"].items(); cid = body["client_order_id"]; side = 1 if body["side"] == "BUY" else -1
            assert all(isinstance(v, str) for v in c.values()) and kind in ("market_market_ioc", "stop_limit_stop_limit_gtc")
            stop = limit = None
            if "stop_price" in c:
                stop, limit = float(c["stop_price"]), float(c["limit_price"]); assert (limit - stop) * side > 0 and c["stop_direction"] == "STOP_DIRECTION_STOP_" + ("UP" if side > 0 else "DOWN")
                assert limit % fx.tick[NAMES[body["product_id"]]] == 0
                if abs(limit / stop - 1) > self.band: return no("LIMIT_ORDER_PRICE_EXCEEDS_PRICE_BAND_ON_" + body["side"])
            if limit: fx.limits[cid] = limit
            try: fx.submit(OrderRequest(cid, NAMES[body["product_id"]], side, int(c["base_size"]), stop))
            except OrderRejected as e:
                if cid in fx.orders and self.dup == "refuse": return no("DUPLICATE_CLIENT_ORDER_ID")
                if cid not in fx.orders: return no("STOP_ALREADY_TRIGGERED" if "through" in str(e) else "INSUFFICIENT_FUND")
            return dict(success=True, success_response=dict(order_id="x-" + cid, client_order_id=cid))       # a used id returns the first order
        if (method, path) == ("POST", "/orders/batch_cancel"):
            cid = body["order_ids"][0][2:]
            try: fx.cancel(cid); return dict(results=[dict(success=True, order_id="x-" + cid)])
            except OrderRejected: return dict(results=[dict(success=False, failure_reason="ORDER_IS_FULLY_FILLED", order_id="x-" + cid)])
        if path == "/orders/preview":
            (_, c), = body["order_configuration"].items(); far = "stop_price" in c and abs(float(c["limit_price"]) / float(c["stop_price"]) - 1) > self.band
            return dict(errs=self.objections + (["PREVIEW_STOP_LIMIT_PRICE_EXCEEDS_PRICE_BAND"] if far else []))
        if path == "/key_permissions": return dict(self.rights)
        if path == "/orders/historical/batch":
            fx._gate("open_orders" if "order_status" in q else "get_order"); i = int(q.get("cursor", 0))
            hits = [self._order(c) for c, (rq, v) in fx.orders.items() if fx.hidden.get(c, 0) <= fx.now and q.get("order_status") in (None, BACK[v.status]) and q.get("product_ids") in (None, PRODUCTS[rq.symbol][1])]
            return dict(orders=hits[i:i + self.page], has_next=len(hits) > i + self.page, cursor=str(i + self.page))
        if path.startswith("/orders/historical/"): fx._gate("get_order"); return dict(order=self._order(path.split("/")[-1][2:]))
        if path == "/cfm/positions":
            return dict(positions=[dict(product_id=PRODUCTS[s][1] if s in PRODUCTS else s, side="LONG" if n > 0 else "SHORT", number_of_contracts=str(abs(n))) for s, n in fx.positions().items()])
        assert path == "/cfm/balance_summary"; e = fx.equity(); usd = lambda x: dict(value=str(x), currency="USD")
        return dict(balance_summary=dict(available_margin=usd(e), total_open_orders_hold_amount=usd(0), total_usd_balance=usd(e), unrealized_pnl=usd(0)))


def adapter(fx, path, **kw):
    kw = dict(max_order_usd=1e9, armed=True, entries=True, uid=lambda c: c, sleep=lambda s: None) | kw
    t = kw.pop("transport", None) or FakeCoinbase(fx, dup=kw.pop("dup", "return")); kw.pop("dup", None)
    return CoinbaseFutures(t, path, fx.tick, lambda s: fx.prices[s], fx.size, clock=lambda: fx.now, **kw)
