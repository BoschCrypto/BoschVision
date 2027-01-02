"""Durable record of what we meant to do and what happened. Survives a crash at any line."""
from __future__ import annotations

import json
import sqlite3
from typing import Any, Optional

FINAL = ("FILLED", "CANCELED", "REJECTED", "NEVER_ARRIVED")


class Ledger:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path, timeout=5, isolation_level=None)   # autocommit: each write is durable
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
            create table if not exists orders(
              n integer primary key autoincrement, client_id text unique not null, engine text not null, symbol text not null,
              cycle text not null, role text not null check(role in ('entry','stop','exit')), side integer not null,
              qty integer not null check(qty>0), stop_price real, status text not null default 'INTENT',
              filled integer not null default 0, avg_price real not null default 0, created integer not null);
            create table if not exists kv(k text primary key, v text not null);
            create table if not exists alerts(n integer primary key autoincrement, at integer, level text, code text, message text);""")

    def get(self, k: str, default: Any = None) -> Any:
        r = self.db.execute("select v from kv where k=?", (k,)).fetchone()
        return json.loads(r["v"]) if r else default

    def set(self, k: str, v: Any) -> None:
        self.db.execute("insert into kv values(?,?) on conflict(k) do update set v=excluded.v", (k, json.dumps(v)))

    def add(self, **o: Any) -> None:
        self.db.execute("insert into orders(client_id,engine,symbol,cycle,role,side,qty,stop_price,created) "
                        "values(:client_id,:engine,:symbol,:cycle,:role,:side,:qty,:stop_price,:created)", o)

    def update(self, client_id: str, status: str, filled: int, avg_price: float) -> None:
        # fills only ever go up: a stale reply must not erase a fill we already know about
        self.db.execute("update orders set status=?, avg_price=case when ?>=filled then ? else avg_price end, "
                        "filled=max(filled,?) where client_id=?", (status, filled, avg_price, filled, client_id))

    def order(self, client_id: str) -> Optional[sqlite3.Row]:
        return self.db.execute("select * from orders where client_id=?", (client_id,)).fetchone()

    def orders(self, engine: Optional[str] = None, role: Optional[str] = None, live: bool = False,
               cycle: Optional[str] = None, status: Optional[str] = None) -> list[sqlite3.Row]:
        q, a = "select * from orders where 1=1", []
        for col, val in (("engine", engine), ("role", role), ("cycle", cycle), ("status", status)):
            if val is not None:
                q += f" and {col}=?"; a.append(val)
        if live:
            q += f" and status not in ({','.join('?' * len(FINAL))})"; a += FINAL
        return self.db.execute(q + " order by n", a).fetchall()

    def position(self, engine: str) -> int:
        return self.db.execute("select coalesce(sum(side*filled),0) p from orders where engine=?", (engine,)).fetchone()["p"]

    def acquire(self, owner: str, now: int, lease: int) -> bool:
        """One runner at a time. The lease expires, so a crashed runner cannot block us for ever."""
        self.db.execute("begin immediate")
        try:
            cur = self.get("lease")
            ok = cur is None or cur["owner"] == owner or cur["until"] <= now
            if ok:
                self.set("lease", dict(owner=owner, until=now + lease))
            return ok
        finally:
            self.db.execute("commit")

    def release(self, owner: str) -> None:
        self.db.execute("begin immediate")
        try:
            if (self.get("lease") or {}).get("owner") == owner:
                self.db.execute("delete from kv where k='lease'")
        finally:
            self.db.execute("commit")
