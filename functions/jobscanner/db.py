"""Database access for SQLite (default) and PostgreSQL (optional, `pip install jobscanner[postgres]`).

Repository code writes portable SQL with `?` placeholders and wraps JSON values in J(...).
This module translates placeholders for Postgres, encodes JSON for SQLite, and returns rows as
dicts with JSON and boolean columns decoded the same way on both databases.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from . import config

JSON_COLS = {"config", "reasons", "raw", "doc", "value", "totals", "per_source", "errors"}
BOOL_COLS = {"enabled", "active", "e"}
_url_override: str | None = None


class J:
    """Marks a parameter as JSON."""
    __slots__ = ("v",)

    def __init__(self, v):
        self.v = v


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def set_url(url: str | None) -> None:
    """Point the app at another database (tests, CLI flags)."""
    global _url_override
    _url_override = url


def url() -> str:
    return _url_override or config.DATABASE_URL


def dialect() -> str:
    return "sqlite" if config.is_sqlite(url()) else "postgres"


def placeholders(n: int) -> str:
    return ", ".join("?" * n) if n else "NULL"


class Rows:
    def __init__(self, cur, decode):
        self.cur, self.decode = cur, decode

    def fetchone(self):
        r = self.cur.fetchone()
        return self.decode(r) if r is not None else None

    def fetchall(self):
        return [self.decode(r) for r in self.cur.fetchall()]

    def __iter__(self):
        return iter(self.fetchall())


class Conn:
    def __init__(self):
        self.dialect = dialect()
        if self.dialect == "sqlite":
            path = config.sqlite_path(url())
            path.parent.mkdir(parents=True, exist_ok=True)
            self.raw = sqlite3.connect(path, timeout=30)
            self.raw.row_factory = sqlite3.Row
            self.raw.execute("PRAGMA foreign_keys = ON")
            self.raw.execute("PRAGMA journal_mode = WAL")
        else:
            try:
                import psycopg
                from psycopg.rows import dict_row
            except ImportError as e:  # pragma: no cover
                raise RuntimeError("PostgreSQL needs psycopg: pip install 'jobscanner[postgres]'") from e
            self.raw = psycopg.connect(url(), row_factory=dict_row, autocommit=False)

    def _param(self, p):
        if isinstance(p, J):
            if self.dialect == "sqlite":
                return json.dumps(p.v, default=str)
            from psycopg.types.json import Jsonb
            return Jsonb(p.v)
        if isinstance(p, bool) and self.dialect == "sqlite":
            return int(p)
        return p

    def _decode(self, row) -> dict:
        d = dict(row)
        for k, v in d.items():
            if k in JSON_COLS and isinstance(v, str):
                try:
                    d[k] = json.loads(v)
                except ValueError:
                    pass
            elif k in BOOL_COLS and isinstance(v, int):
                d[k] = bool(v)
            elif isinstance(v, datetime):
                d[k] = v.isoformat()
        return d

    def execute(self, sql: str, params=()) -> Rows:
        params = tuple(self._param(p) for p in params)
        if self.dialect == "postgres":
            sql = sql.replace("%", "%%").replace("?", "%s")
            cur = self.raw.execute(sql, params)
        else:
            cur = self.raw.execute(sql, params)
        return Rows(cur, self._decode)

    def script(self, sql: str) -> None:
        if self.dialect == "sqlite":
            self.raw.executescript(sql)
        else:
            self.raw.execute(sql)

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()

    def close(self):
        self.raw.close()


def connect() -> Conn:
    return Conn()


@contextmanager
def tx():
    """A connection inside one transaction: commits on success, rolls back on error."""
    con = connect()
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


# Columns added after the first release: (table, column, sqlite type, postgres type)
ADDED_COLUMNS = [
    ("jobs", "salary_min", "INTEGER", "INT"),
    ("jobs", "salary_max", "INTEGER", "INT"),
    ("jobs", "salary_text", "TEXT", "TEXT"),
    ("jobs", "regions", "TEXT", "TEXT"),
]


def migrate() -> None:
    con = connect()
    try:
        schema = (config.SQL_DIR / f"{con.dialect}.sql").read_text()
        if con.dialect == "postgres":
            con.raw.execute("SET client_min_messages = warning")
        con.script(schema)
        for table, col, lite, pg in ADDED_COLUMNS:
            if con.dialect == "postgres":
                con.raw.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {pg}")
            elif col not in {r[1] for r in con.raw.execute(f"PRAGMA table_info({table})").fetchall()}:
                con.raw.execute(f"ALTER TABLE {table} ADD COLUMN {col} {lite}")
        con.commit()
    finally:
        con.close()
