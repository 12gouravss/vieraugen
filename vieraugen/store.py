"""SQLite storage with a tamper-evident audit trail: each entry includes the hash of the one before."""
import hashlib
import json
import sqlite3
import threading

SCHEMA = """
CREATE TABLE IF NOT EXISTS items(id TEXT PRIMARY KEY, workflow TEXT, item TEXT, result TEXT, status TEXT,
  is_test INTEGER, first_reviewer TEXT, created REAL, request_key TEXT UNIQUE, extra TEXT);
CREATE TABLE IF NOT EXISTS feedback(n INTEGER PRIMARY KEY AUTOINCREMENT, item_id TEXT, workflow TEXT, rule TEXT, text TEXT,
  reason TEXT, reviewer TEXT, at REAL, UNIQUE(item_id, reviewer));
CREATE TABLE IF NOT EXISTS callbacks(item_id TEXT PRIMARY KEY, url TEXT, tries INTEGER DEFAULT 0,
  done INTEGER DEFAULT -1, next REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS decisions(n INTEGER PRIMARY KEY AUTOINCREMENT, item_id TEXT, reviewer TEXT,
  approved INTEGER, seconds REAL, state TEXT, rule TEXT, test_missed INTEGER, answer_wrong INTEGER, at REAL);
CREATE TABLE IF NOT EXISTS audit(n INTEGER PRIMARY KEY AUTOINCREMENT, at REAL, item_id TEXT, event TEXT,
  detail TEXT, previous TEXT, hash TEXT);
"""


def digest(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


class Store:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path, check_same_thread=False, timeout=20)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        if "extra" not in [r["name"] for r in self.db.execute("PRAGMA table_info(items)")]:     # database from an older version
            self.db.execute("ALTER TABLE items ADD COLUMN extra TEXT")
        self.lock = threading.RLock()

    def rows(self, sql, *args):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args)]

    def run(self, sql, *args):
        with self.lock, self.db:
            return self.db.execute(sql, args).rowcount

    def get(self, item_id):
        found = self.rows("SELECT * FROM items WHERE id=?", item_id)
        if not found:
            raise KeyError(item_id)
        row = found[0]
        return {**row, "item": json.loads(row["item"]), "result": json.loads(row["result"] or "null")}

    def log(self, at, item_id, event, detail):
        with self.lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")      # the API and the app may write at the same time
            last = self.db.execute("SELECT hash FROM audit ORDER BY n DESC LIMIT 1").fetchone()
            previous = last["hash"] if last else ""
            text = json.dumps(detail, sort_keys=True)
            self.db.execute("INSERT INTO audit(at,item_id,event,detail,previous,hash) VALUES(?,?,?,?,?,?)",
                            (at, item_id, event, text, previous, digest(at, item_id, event, text, previous)))

    def audit_ok(self):
        previous = ""
        for r in self.rows("SELECT * FROM audit ORDER BY n"):
            if r["previous"] != previous or r["hash"] != digest(r["at"], r["item_id"], r["event"], r["detail"], previous):
                return False
            previous = r["hash"]
        return True
