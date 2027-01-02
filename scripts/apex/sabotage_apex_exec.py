"""Break one safety feature at a time; a good test suite must fail every time.

sabotage_apex_exec.py [PART/PARTS] [WORKERS] [FILES]    e.g. 1/3 2 runs the first third, two at a time; FILES: live.py,phone.py
"""
import shutil, subprocess, sys, os, tempfile
from concurrent.futures import ThreadPoolExecutor
SRC=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); W=tempfile.mkdtemp()
M=[("no second lookup on a refused order",'                v = self.ex.get_order(client_id)        # "refused" can mean "I already have that one"','                v = None'),
("lost reply treated as failure",'            except UnknownOutcome:\n                unsure = True\n                v = self.ex.get_order(client_id)\n            if v is not None:','            except UnknownOutcome:\n                self.led.update(client_id, "REJECTED", 0, 0.0); return "REJECTED"\n            if v is not None:'),
("order sent before it is recorded",'        self.led.add(client_id=cid,','        self.ex.submit(OrderRequest(cid, self.engines[key].symbol, side, qty, stop_price)) if role == "entry" else None\n        self.led.add(client_id=cid,'),
("no immediate stop after entry",'        self._protect(s.engine)                         # do not wait for the next run','        pass'),
("stop not topped up",'            if covered == abs(pos):\n                return','            if covered and pos:\n                return'),
("extra stops left behind",'            if covered > abs(pos):','            if False:'),
("wrong-way position ignored",'        if pos and pos * entries[-1]["side"] < 0:','        if False:'),
("stop on the wrong side",'side * self.led.get(f"dist:','-side * self.led.get(f"dist:'),
("stop refused for ever, never closed",'            if refused >= self.cfg.stop_attempts:','            if False:'),
("mismatch does not block entries",'        return not bad','        return True'),
("unknown orders ignored",'                if row is None:\n                    strangers.append(v.client_id)','                if row is None:\n                    pass'),
("stale data ignored",'        fresh = data_time is not None and 0 <= self.now - data_time <= self.cfg.max_data_age','        fresh = True'),
("late signals accepted",'not 0 <= self.now - s.bar_end <= self.cfg.max_signal_age','False'),
("35% limit off",'        if dd <= self.cfg.halt_at and','        if False and'),
("25% limit off",'        if dd <= self.cfg.halve_at and not','        if False and not'),
("one bad equity reading believed",'            e = max(e, again) if again is not None else None','            pass'),
("kill switch only blocks entries",'            for key in self.engines:\n                self._want_exit(key, halted)','            pass'),
("no lock",'        if not self.led.acquire(self.owner, now, self.cfg.lease):','        if False:'),
("size limit off",'        if n > self.cfg.max_contracts:','        if False:'),
("half-filled entry keeps working",'            elif st == "OPEN" and o["role"] in ("entry", "exit"):','            elif False:'),
("no warning when unprotected",'        if bare:','        if False:'),
("alert failure not contained",'        except Exception:                               # a broken','        except KeyError:                               # a broken'),
("exit sent twice while one is unknown",'        if pos and not self.led.orders(engine=key, role="exit", live=True):','        if pos:'),
("lost answer then refusal believed","if v is None and unsure and","if v is None and False and"),
("refusals never looked at again","            if o[\"status\"] == \"REJECTED\" and self.now","            if False and self.now"),
("withdrawal counted as a loss",'            self.led.set("peak", max(peak + amount, 0.0) or None)','            pass')]
M=[(*m,"executor.py") for m in M]+[
("first tap closes everything",'KILL_WORDS = {"kill",','KILL_WORDS = {"kill", "kill?",',"phone.py"),
("says closed without checking",'            left = {k: v for k, v in self.x.ex.positions().items() if v}; orders = len(self.x.ex.open_orders())','            left, orders = {}, 0',"runner.py"),
("trades on while the kill switch is dead",'self.led.set("no_entries", why)','self.led.set("no_entries", None)',"runner.py"),
("silence alarm pushed back even when failing",'            if ok:\n                if self._quiet(self.phone','            if True:\n                if self._quiet(self.phone',"runner.py"),
("silence alarm never set",'            if ok:\n                if self._quiet(self.phone','            if False:\n                if self._quiet(self.phone',"runner.py"),
("refused alerts go unnoticed",'            self.led.set("phone:mute", now)','            pass',"runner.py"),
("unanswered questions forgotten",'            self.phone.keep(unanswered)','            self.phone.keep([])',"runner.py"),
("kill waits for the next quarter hour",'self.led.set("kill:report", True); self.next_run = now','self.led.set("kill:report", True)',"runner.py"),
("an engine bug ends the loop",'            except Exception as e:                  # a bug','            except KeyError as e:                  # a bug',"runner.py"),
("command forgotten after a crash",'            self.led.set("phone:pending", self.led.get("phone:pending", []) + out)      # survive a crash before acting','            self.led.set("phone:since", since); return out',"phone.py"),
("old commands replayed",'            self.led.set("phone:since", since)\n        return','            pass\n        return',"phone.py"),
("old commands obeyed on first start",'since = str(now); self','since = "all"; self',"phone.py"),
("repeats never held back",'if key not in seen and now - self.led.get(key, -10**9) >= REPEAT[r["level"]]:','if True:',"phone.py"),
("alerts dropped when the phone is unreachable",'            self.ntfy.send(title, body + late, r["level"])          # raises','            try: self.ntfy.send(title, body + late, r["level"])\n            except Exception: pass\n            # raises',"phone.py")]
M+=[("stops off the price step",'self.engines[key].on_grid(stop))','stop)',"executor.py"),
("contract size not checked",'            if spec.symbol == symbol and (c.root','            if False and (c.root',"coinbase_read.py"),
("closed market ignored",'        if not c.open:','        if False:',"coinbase_read.py"),
("missing session info read as open",'if not day.get("is_session_open"):','if day.get("is_session_open") is False:',"coinbase_read.py"),
("frozen order book ignored",'MAX_BOOK_AGE = 300','MAX_BOOK_AGE = 10**9',"coinbase_read.py"),
("spot and futures gap ignored",'MAX_GAP = 0.02','MAX_GAP = 9',"coinbase_read.py"),
("high and low swapped",'for t, low, high, open_, close, *_','for t, high, low, open_, close, *_',"coinbase_read.py"),
("uses the unfinished hour",'end = now // HOUR * HOUR ','end = now // HOUR * HOUR + HOUR ',"coinbase_read.py"),
("missing history accepted",'if len(have) < 0.98 * self.history:','if False:',"coinbase_read.py"),
("late bars never picked up",'max(have) - 6 * HOUR','max(have) + 2 * HOUR',"coinbase_read.py")]
M+=[("pretend fees forgotten",'- side * value - FEE * value)','- side * value)',"paper.py"),
("pretend stops only checked at this moment",'                    self._trigger(symbol, t, o, h, l, c.size)','                    pass',"paper.py"),
("stop filled at its trigger despite a jump",'worst = max(o, r["stop_price"]) if r["side"] > 0 else min(o, r["stop_price"])','worst = r["stop_price"]',"paper.py"),
("earlier prices trigger a new stop",'if t < r["created"]:','if False:',"paper.py"),
("one stop filled twice","where client_id=? and status='OPEN'\"","where client_id=?\"","paper.py"),
("funding sign wrong",'self._get("cash") - due)','self._get("cash") + due)',"paper.py"),
("funding charged every check",'self._set(f"funded:{symbol}", now)','pass',"paper.py"),
("margin not checked",'if need > self.equity():','if False:',"paper.py"),
("exit blocked by margin",'if abs(net[rq.symbol]) <= before:','if False:',"paper.py"),
("report moves the trial",'        if self.look_only:','        if False:',"paper.py"),
("missing prices guessed",'raise ExchangeDown(f"Coinbase prices','return None; raise ExchangeDown(f"Coinbase prices',"paper.py"),
("trial alerts not labelled",'f"[{self.label}] {title}"','title',"trial.py")]
X="coinbase_orders.py"
M+=[("leftover stop called fine",'self._uncovered(k) or self._leftover(k)','self._uncovered(k)',"executor.py"),
("stuck stop never rescued",'        self._rescue()\n','        pass\n',"executor.py"),
("stuck stop counted as protection",""" and not self.led.get(f"triggered:{o['client_id']}"))""",')',"executor.py"),
("rescue before the old stop is gone",'            if self._cancel(cid) not in FINAL:','            if self._cancel(cid) and False:',"executor.py"),
("half-done market order called settled",'and not any(o["role"] != "stop" for o in self.led.orders(live=True))','and True',"executor.py"),
("stuck stop waits a quarter hour",'        elif now >= self.next_look and','        elif False and',"runner.py"),
("failed look not repeated",'            if not fine:\n','            if False:\n',"runner.py"),
("orders on by default",'armed: bool = False','armed: bool = True',X),
("off switch ignored",'        if not self.armed:','        if False:',X),
("dollar limit off",'if not 0 < usd <= self.max_order_usd:','if False:',X),
("exits wait for a price and a limit",'        if rq.client_id.count(":") == 1:  ','        if rq.stop_price is None:  ',X),
("entry switch ignored",'            if not self.entries:','            if False:',X),
("bad price lets an order through",'                raise ExchangeDown(f"no price to check the size with: {e}") from e','                ref = 1.0',X),
("odd orders sent",'        if rq.symbol not in self.ticks or','        if False and',X),
("order sent before its id is saved",'        self.db.execute("insert or ignore into x_orders(','        0 and self.db.execute("insert or ignore into x_orders(',X),
("unclear answer read as refused",'if r.get("success") is not False or not why:','if False:',X),
("lost read-back read as nothing happened",'            raise UnknownOutcome(f"sent, but {e}") from e','            raise',X),
("lost answer read as nothing happened",'lost = UnknownOutcome if method == "POST" else ExchangeDown','lost = ExchangeDown',X),
("too many requests read as unknown",'(401, 403, 429)','(401, 403)',X),
("triggered stop not reported",'o.get("trigger_status") == "STOP_TRIGGERED")','False)',X),
("half an order list accepted",'            if not r.get("has_next"):','            if True:',X),
("strange order numbers believed",'        if status is None or filled != int(filled) or filled < 0 or (filled and price <= 0):','        if status is None:',X),
("short read as long",'"SHORT": -1','"SHORT": 1',X),
("unknown side guessed",'                if side is None or n','                side = side or 1\n                if n',X),
("other products hidden",'name = self.by_product.get(p["product_id"], p["product_id"])','name = self.by_product.get(p["product_id"], "BTC")',X),
("balance not cross-checked",'        if abs(a - c) >','        if False and abs(a - c) >',X),
("stop limit on the wrong side",'(1 + rq.side * WIDTHS','(1 - rq.side * WIDTHS',X),
("stop direction swapped",'"STOP_DIRECTION_STOP_UP" if rq.side > 0','"STOP_DIRECTION_STOP_UP" if rq.side < 0',X),
("stop limit off the price step",'/ tick) * tick','/ 1) * 1 + .01',X),
("price band refusal not learned",'any(w in why for w in TOO_WIDE)','False',X),
("buy and sell swapped",'  side="BUY" if rq.side > 0','  side="BUY" if rq.side < 0',X),
("cancel refusal ignored",'        if not r.get("success") and r.get("failure_reason")','        if False and r.get("failure_reason")',X),
("signature for the wrong address",'uri=f"{method} {HOST}{path}"','uri=f"{method} {path}"',X),
("key printed",'return "HttpTransport(key hidden)"','return f"HttpTransport({self._name})"',X)]
Y="live.py"
M+=[("switch ignored",'        self.x.ex.entries = on','        self.x.ex.entries = True',Y),
("switched off abandons open positions",'self.x.ex.armed = on or self.busy','self.x.ex.armed = on',Y),
("switch looked at only at the start",'        self.sync()\n        if now >= self.next_run:','        if now >= self.next_run:',Y),
("new limit or key keeps old permission",'.get("settings") == self.fingerprint','.get("settings") is not None',Y),
("problems do not block the switch",'    if not all(ok for ok, _ in lines):','    if False:',Y),
("rules not asked",'            return "NOT switched on. Your rules say','            pass; "NOT switched on. Your rules say',Y),
("any phrase will do",'.strip() != PHRASE:','.strip() == "":',Y),
("key that can move money accepted",'if k.get("can_transfer") is not False:','if False:',Y),
("unknown permission accepted",'if k.get("can_transfer") is not False:','if k.get("can_transfer"):',Y),
("other positions ignored in the check",'        same = have ==','        same = True or have ==',Y),
("wrong clock accepted",'abs(d) < 20','True',Y),
("readable key accepted",'& 0o077:','& 0:',Y),
("refused preview accepted",'return not errs, ", ".join(dict.fromkeys(errs)) or "would','return True, ", ".join(dict.fromkeys(errs)) or "would',Y),
("closed market accepted",'return not why, why or','return True, why or',Y),
("withdrawal looks like a loss",'                self.led.set("peak", peak * e / old[0])','                pass',Y),
("loss taken for a withdrawal",'old[1] == fills and','True and',Y),
("kill says closed without looking",'            if not r.busy and not {k','            if True or not {k',Y),
("trial and real share phone names",'                if {cfg.get("alerts")','                if False and {cfg.get("alerts")',Y),
("arm works while stopped",'    if r.led.get("halted"):\n        return f"NOT','    if False:\n        return f"NOT',Y),
("limit not required",'or not limit > 0:','or False:',Y),
("real alerts not labelled",'"REAL MONEY" if on or self.busy else','"REHEARSAL" if on or self.busy else',Y)]
def one(i):
    n,a,b,where=M[i]; d=f"{W}/{i}"; shutil.rmtree(d,ignore_errors=True); os.makedirs(d+"/hf_trading_bot")
    shutil.copytree(f"{SRC}/hf_trading_bot/apex_exec",d+"/hf_trading_bot/apex_exec"); open(d+"/hf_trading_bot/__init__.py","w").close(); os.makedirs(d+"/tests"); open(d+"/tests/__init__.py","w").close()
    for f in ("apex_fake_exchange.py","test_apex_exec.py","test_apex_exec_fuzz.py","test_apex_phone.py","test_apex_signals.py","fake_ntfy.py","test_apex_coinbase_read.py","test_apex_trial.py","fake_coinbase.py","test_apex_coinbase_orders.py","test_apex_live.py"): shutil.copy(f"{SRC}/tests/{f}",d+"/tests/")
    os.makedirs(d+"/scripts/apex"); shutil.copy(f"{SRC}/scripts/apex/simport.py",d+"/scripts/apex/")
    p=d+"/hf_trading_bot/apex_exec/"+where; s=open(p).read(); assert s.count(a)==1,(n,s.count(a)); open(p,"w").write(s.replace(a,b))
    r=lambda f,k="":subprocess.run([sys.executable,"-m","pytest","-q","-x","-p","no:cacheprovider","--tb=no","tests/"+f]+(["-k",k] if k else []),cwd=d,capture_output=True,text=True,timeout=300,env={**os.environ,"PYTHONPATH":d,"APEX_LIVE_SEEDS":"5"}).returncode
    if where==Y: return (n,r("test_apex_live.py"),0)
    if where==X:
        a=r("test_apex_coinbase_orders.py"); return (n,a,a or r("test_apex_exec_fuzz.py","coinbase"))
    return (n,r("test_apex_trial.py"),0) if where in("paper.py","trial.py") else (n,r("test_apex_coinbase_read.py"),0) if where=="coinbase_read.py" else (n,r("test_apex_phone.py"),0) if where!="executor.py" else (n,r("test_apex_exec.py"),r("test_apex_exec_fuzz.py","direct"))
k,n=map(int,(sys.argv[1] if len(sys.argv)>1 else "1/1").split("/")); todo=[i for i in range(len(M)) if i%n==k-1 and (len(sys.argv)<4 or M[i][3] in sys.argv[3].split(","))]
with ThreadPoolExecutor(int(sys.argv[2]) if len(sys.argv)>2 else 4) as ex: res=list(ex.map(one,todo))
for n,s,f in res: print(f"{'caught' if s or f else 'MISSED':7} scripted={'fail' if s else 'pass'} fuzz={'fail' if f else 'pass'}  {n}")
print(sum(bool(s or f) for _,s,f in res),"of",len(res),"caught")
