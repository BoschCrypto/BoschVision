"""Break one safety feature at a time; a good test suite must fail every time."""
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
("stale data ignored",'        fresh = 0 <= self.now - data_time <= self.cfg.max_data_age','        fresh = True'),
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
def one(i):
    n,a,b=M[i]; d=f"{W}/{i}"; shutil.rmtree(d,ignore_errors=True); os.makedirs(d+"/hf_trading_bot")
    shutil.copytree(f"{SRC}/hf_trading_bot/apex_exec",d+"/hf_trading_bot/apex_exec"); open(d+"/hf_trading_bot/__init__.py","w").close(); os.makedirs(d+"/tests"); open(d+"/tests/__init__.py","w").close()
    for f in ("apex_fake_exchange.py","test_apex_exec.py","test_apex_exec_fuzz.py"): shutil.copy(f"{SRC}/tests/{f}",d+"/tests/")
    p=d+"/hf_trading_bot/apex_exec/executor.py"; s=open(p).read(); assert s.count(a)==1,(n,s.count(a)); open(p,"w").write(s.replace(a,b))
    r=lambda f:subprocess.run([sys.executable,"-m","pytest","-q","-x","-p","no:cacheprovider","--tb=no","tests/"+f],cwd=d,capture_output=True,text=True,timeout=100,env={**os.environ,"PYTHONPATH":d}).returncode
    return n,r("test_apex_exec.py"),r("test_apex_exec_fuzz.py")
with ThreadPoolExecutor(4) as ex: res=list(ex.map(one,range(len(M))))
for n,s,f in res: print(f"{'caught' if s or f else 'MISSED':7} scripted={'fail' if s else 'pass'} fuzz={'fail' if f else 'pass'}  {n}")
print(sum(bool(s or f) for _,s,f in res),"of",len(res),"caught")
