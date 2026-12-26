"""DuckDB access for the prototype. Loads the same db/core.sql as the PostgreSQL target."""

import re
import threading
from contextlib import contextmanager
from pathlib import Path

import duckdb

from . import psft

ROOT = Path(__file__).resolve().parents[2]


def portable_schema() -> str:
    """core.sql without foreign keys and CHECKs: DuckDB rejects updates on referenced rows."""
    sql = (ROOT / "db" / "core.sql").read_text(encoding="utf-8")
    sql = re.sub(r"--[^\n]*", "", sql)
    sql = re.sub(r"\s+REFERENCES\s+\w+\s*\([^)]*\)", "", sql)
    out, i = [], 0
    for m in re.finditer(r"\s+CHECK\s*\(", sql):
        if m.start() < i:
            continue
        out.append(sql[i : m.start()])
        depth, j = 1, m.end()
        while depth:
            depth += {"(": 1, ")": -1}.get(sql[j], 0)
            j += 1
        i = j
    return "".join(out) + sql[i:]


class DB:
    def __init__(self, path: str = ":memory:"):
        self.con = duckdb.connect(path)
        self.lock = threading.RLock()
        if not self.q("SELECT 1 FROM information_schema.tables WHERE table_name = 'txn'"):
            self.create()

    def create(self):
        self.con.execute(portable_schema())
        self.con.execute("CREATE TABLE demo_state (k VARCHAR PRIMARY KEY, v VARCHAR)")
        self.con.execute(psft.TABLE)

    def wipe(self):
        for r in self.q("SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"):
            self.con.execute(f'DROP TABLE "{r["table_name"]}"')
        self.create()

    @contextmanager
    def tx(self):
        """One transaction: all or nothing. Holds the lock until the end."""
        with self.lock:
            self.con.execute("BEGIN")
            try:
                yield self
                self.con.execute("COMMIT")
            except BaseException:
                self.con.execute("ROLLBACK")
                raise

    def q(self, sql, *params):
        cur = self.con.execute(sql, list(params))
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]

    def one(self, sql, *params):
        rows = self.q(sql, *params)
        return rows[0] if rows else None

    def val(self, sql, *params):
        row = self.con.execute(sql, list(params)).fetchone()
        return row[0] if row else None

    def ins(self, table, **row):
        self.con.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))
        return row

    def upd(self, table, where: dict, **values):
        self.con.execute(
            f"UPDATE {table} SET {', '.join(k + ' = ?' for k in values)} WHERE {' AND '.join(k + ' = ?' for k in where)}",
            [*values.values(), *where.values()],
        )

    def state(self, k, default=None):
        v = self.val("SELECT v FROM demo_state WHERE k = ?", k)
        return default if v is None else v

    def set_state(self, k, v):
        self.con.execute("INSERT OR REPLACE INTO demo_state VALUES (?, ?)", [k, str(v)])

    def next_id(self, prefix):
        n = int(self.state("id:" + prefix, 0)) + 1
        self.set_state("id:" + prefix, n)
        return f"{prefix}-{n:04d}"
