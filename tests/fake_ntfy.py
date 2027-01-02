"""A small local stand-in for the parts of ntfy we use. Real HTTP, controllable clock and failures."""
import json
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeNtfy:
    def __init__(self):
        self.msgs, self.down, self.full, self.now, me = [], False, False, 0, self      # msgs: dict(id, topic, time, ...)

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def reply(self, code, body=b""):
                self.send_response(code); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
                if me.down: return self.reply(503)
                topic = self.path.strip("/")
                if me.full and not topic: return self.reply(429)      # the engine's allowance is used up, the phone's is not
                m = dict(topic=topic, message=raw) if topic else json.loads(raw)
                me.add(**m); self.reply(200, b"{}")

            def do_DELETE(self):
                topic, seq = self.path.strip("/").split("/")
                me.msgs = [m for m in me.msgs if not (m["topic"] == topic and m.get("sequence_id") == seq and m["time"] > me.now)]; self.reply(200)

            def do_GET(self):
                if me.down: return self.reply(503)
                u = urllib.parse.urlparse(self.path); topic = u.path.split("/")[1]; since = urllib.parse.parse_qs(u.query)["since"][0]
                ids = [m["id"] for m in me.msgs]
                got = me.msgs[ids.index(since) + 1:] if since in ids else [m for m in me.msgs if not since.isdigit() or m["time"] >= int(since)]
                self.reply(200, "\n".join(json.dumps(m) for m in got if m["topic"] == topic and m["time"] <= me.now).encode())
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H); self.url = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def add(self, **m):
        if m.get("sequence_id"): self.msgs = [x for x in self.msgs if x.get("sequence_id") != m["sequence_id"] or x["time"] <= self.now]
        self.msgs.append(dict(m, id=f"id{len(self.msgs)}x{self.now}", event="message", time=self.now + int(m.get("delay", "0s")[:-1])))

    def on_phone(self, topic="alerts"): return [m for m in self.msgs if m["topic"] == topic and m["time"] <= self.now]
