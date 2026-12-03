"""SQLite-opslag: berichten, aflevering naar webhooks, regels en instellingen."""
import json
import sqlite3
import threading
import time
import uuid

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    direction TEXT NOT NULL,          -- in | out
    number TEXT NOT NULL,
    text TEXT NOT NULL,
    ts INTEGER NOT NULL,              -- ms sinds epoch (ontvangen / aangemaakt)
    status TEXT NOT NULL,             -- in: received | out: queued, sending, sent, failed
    error TEXT DEFAULT '',
    source TEXT DEFAULT '',           -- out: web | api
    test INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_messages_ts ON messages(ts);
CREATE TABLE IF NOT EXISTS deliveries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    message_id INTEGER,
    kind TEXT NOT NULL,               -- sms | heartbeat
    rule_id TEXT DEFAULT '',
    rule_name TEXT DEFAULT '',
    url TEXT NOT NULL,
    header_name TEXT DEFAULT '',
    header_value TEXT DEFAULT '',
    payload TEXT NOT NULL,
    status TEXT NOT NULL,             -- pending | ok | failed
    attempts INTEGER DEFAULT 0,
    next_try INTEGER DEFAULT 0,       -- ms
    last_code INTEGER DEFAULT 0,
    last_error TEXT DEFAULT '',
    updated INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_deliveries_due ON deliveries(status, next_try);
CREATE TABLE IF NOT EXISTS rules (
    id TEXT PRIMARY KEY,
    position INTEGER DEFAULT 0,
    name TEXT DEFAULT '',
    type TEXT DEFAULT 'ALL',          -- ALL | SENDER | KEYWORD
    value TEXT DEFAULT '',
    url TEXT DEFAULT '',
    header_name TEXT DEFAULT '',
    header_value TEXT DEFAULT '',
    enabled INTEGER DEFAULT 1,
    template TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def now_ms() -> int:
    return int(time.time() * 1000)


class DB:
    def __init__(self, path: str):
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.executescript(SCHEMA)

    # ---------- basis ----------
    def q(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def one(self, sql, args=()):
        rows = self.q(sql, args)
        return rows[0] if rows else None

    def run(self, sql, args=()):
        with self.lock:
            cur = self.conn.execute(sql, args)
            return cur.lastrowid

    # ---------- instellingen ----------
    def get(self, key, default=None):
        row = self.one("SELECT value FROM settings WHERE key=?", (key,))
        return json.loads(row["value"]) if row else default

    def set(self, key, value):
        self.run("INSERT INTO settings(key,value) VALUES(?,?) "
                 "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))

    # ---------- regels ----------
    def rules(self):
        rows = self.q("SELECT * FROM rules ORDER BY position, rowid")
        for r in rows:
            r["enabled"] = bool(r["enabled"])
        return rows

    def rule(self, rid):
        r = self.one("SELECT * FROM rules WHERE id=?", (rid,))
        if r:
            r["enabled"] = bool(r["enabled"])
        return r

    def save_rule(self, r):
        rid = r.get("id") or str(uuid.uuid4())
        pos = r.get("position")
        if pos is None:
            existing = self.one("SELECT position FROM rules WHERE id=?", (rid,))
            if existing:
                pos = existing["position"]
            else:
                pos = (self.one("SELECT COALESCE(MAX(position),0)+1 AS p FROM rules") or {"p": 1})["p"]
        self.run("""INSERT INTO rules(id,position,name,type,value,url,header_name,header_value,enabled,template)
                    VALUES(?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET position=excluded.position, name=excluded.name,
                    type=excluded.type, value=excluded.value, url=excluded.url,
                    header_name=excluded.header_name, header_value=excluded.header_value,
                    enabled=excluded.enabled, template=excluded.template""",
                 (rid, pos, r.get("name", ""), r.get("type", "ALL"), r.get("value", ""),
                  r.get("url", ""), r.get("header_name", ""), r.get("header_value", ""),
                  1 if r.get("enabled", True) else 0, r.get("template", "")))
        return self.rule(rid)

    def delete_rule(self, rid):
        self.run("DELETE FROM rules WHERE id=?", (rid,))

    # ---------- berichten ----------
    def add_message(self, direction, number, text, ts, status, source="", test=False):
        return self.run("INSERT INTO messages(direction,number,text,ts,status,source,test) VALUES(?,?,?,?,?,?,?)",
                        (direction, number, text, ts, status, source, 1 if test else 0))

    def message(self, mid):
        m = self.one("SELECT * FROM messages WHERE id=?", (mid,))
        if m:
            m["deliveries"] = self.q("SELECT id,rule_name,url,status,attempts,last_code,last_error,updated "
                                     "FROM deliveries WHERE message_id=? ORDER BY id", (mid,))
        return m

    def messages(self, direction=None, search="", limit=50, offset=0):
        where, args = [], []
        if direction in ("in", "out"):
            where.append("direction=?")
            args.append(direction)
        if search:
            where.append("(number LIKE ? OR text LIKE ?)")
            args += [f"%{search}%", f"%{search}%"]
        w = ("WHERE " + " AND ".join(where)) if where else ""
        rows = self.q(f"""SELECT m.*,
                (SELECT COUNT(*) FROM deliveries d WHERE d.message_id=m.id AND d.status='ok') AS d_ok,
                (SELECT COUNT(*) FROM deliveries d WHERE d.message_id=m.id AND d.status='pending') AS d_pending,
                (SELECT COUNT(*) FROM deliveries d WHERE d.message_id=m.id AND d.status='failed') AS d_failed
                FROM messages m {w} ORDER BY m.ts DESC, m.id DESC LIMIT ? OFFSET ?""",
                      args + [limit, offset])
        total = self.one(f"SELECT COUNT(*) AS n FROM messages {w}", args)["n"]
        return rows, total

    def delete_message(self, mid):
        self.run("DELETE FROM deliveries WHERE message_id=?", (mid,))
        self.run("DELETE FROM messages WHERE id=?", (mid,))

    def set_message_status(self, mid, status, error=""):
        self.run("UPDATE messages SET status=?, error=? WHERE id=?", (status, error, mid))

    def next_outgoing(self):
        return self.one("SELECT * FROM messages WHERE direction='out' AND status='queued' ORDER BY id LIMIT 1")

    # ---------- afleveringen ----------
    def add_delivery(self, message_id, kind, rule, url, payload, header_name="", header_value=""):
        return self.run("""INSERT INTO deliveries(message_id,kind,rule_id,rule_name,url,header_name,header_value,
                           payload,status,next_try,updated) VALUES(?,?,?,?,?,?,?,?,'pending',?,?)""",
                        (message_id, kind, (rule or {}).get("id", ""), (rule or {}).get("name", ""),
                         url, header_name, header_value, payload, now_ms(), now_ms()))

    def due_deliveries(self, limit=5):
        return self.q("SELECT * FROM deliveries WHERE status='pending' AND next_try<=? ORDER BY next_try LIMIT ?",
                      (now_ms(), limit))

    def update_delivery(self, did, **kw):
        kw["updated"] = now_ms()
        cols = ", ".join(f"{k}=?" for k in kw)
        self.run(f"UPDATE deliveries SET {cols} WHERE id=?", list(kw.values()) + [did])

    def retry_failed(self, message_id):
        self.run("UPDATE deliveries SET status='pending', attempts=0, next_try=? "
                 "WHERE message_id=? AND status='failed'", (now_ms(), message_id))

    # ---------- statistiek / opruimen ----------
    def stats(self):
        day = now_ms() - 86_400_000
        return {
            "in_total": self.one("SELECT COUNT(*) n FROM messages WHERE direction='in'")["n"],
            "in_24h": self.one("SELECT COUNT(*) n FROM messages WHERE direction='in' AND ts>?", (day,))["n"],
            "out_24h": self.one("SELECT COUNT(*) n FROM messages WHERE direction='out' AND ts>?", (day,))["n"],
            "pending": self.one("SELECT COUNT(*) n FROM deliveries WHERE status='pending' AND kind='sms'")["n"],
            "failed_24h": self.one("SELECT COUNT(*) n FROM deliveries WHERE status='failed' AND kind='sms' "
                                   "AND updated>?", (day,))["n"],
            "out_queued": self.one("SELECT COUNT(*) n FROM messages WHERE direction='out' "
                                   "AND status IN ('queued','sending')")["n"],
        }

    def prune(self, keep_days):
        cutoff = now_ms() - keep_days * 86_400_000
        self.run("DELETE FROM deliveries WHERE kind='heartbeat' AND status!='pending' AND updated<?",
                 (now_ms() - 86_400_000,))
        self.run("DELETE FROM deliveries WHERE message_id IN (SELECT id FROM messages WHERE ts<?)", (cutoff,))
        self.run("DELETE FROM messages WHERE ts<?", (cutoff,))
