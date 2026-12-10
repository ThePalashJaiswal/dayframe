"""Storage adapter: one interface over SQLite (local) and PostgreSQL (cloud, e.g. Neon).

- DATABASE_URL set (postgres://…)  → PostgreSQL. Persistent; survives redeploys.
- DATABASE_URL not set              → SQLite file. Fine locally; temporary on Streamlit Cloud.

Guarantees:
- If DATABASE_URL is set but unreachable, we raise. We never silently fall back to a
  local file, because that would split your data across two places.
- Dropped connections (e.g. Neon scaling to zero after 5 idle minutes) are re-opened
  and the statement retried once — but never in the middle of a transaction.
- transaction() is re-entrant: nested blocks commit or roll back as one unit.
- One lock serialises access, because Streamlit sessions share this connection.
"""
from __future__ import annotations

import sqlite3
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlparse

SCHEMA_VERSION = "1"
_DIR = Path(__file__).parent
_SQLITE_SCHEMA = (_DIR / "schema.sql").read_text()
_PG_SCHEMA = (_DIR / "schema_postgres.sql").read_text()
TABLES = ("tasks", "audit_log", "inbox_items", "settings", "plan_runs", "meta")
_ID_TABLES = ("tasks", "audit_log", "inbox_items", "plan_runs")


class DatabaseError(RuntimeError):
    """Raised with a user-safe message (never contains credentials)."""


class Result:
    """Fully materialised result, so rows stay valid after the lock is released."""

    def __init__(self, rows: list, lastrowid: int | None = None, rowcount: int = -1):
        self._rows = rows
        self.lastrowid = lastrowid
        self.rowcount = rowcount

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list:
        return list(self._rows)


def is_postgres_url(target: str) -> bool:
    return str(target).startswith(("postgres://", "postgresql://"))


class Database:
    def __init__(self, target: str | Path):
        self.target = str(target)
        self.dialect = "postgres" if is_postgres_url(self.target) else "sqlite"
        self._lock = threading.RLock()
        self._depth = 0
        self._conn = None
        self._connect(initial=True)
        self._apply_schema()

    # ------------------------------------------------------------ connection
    @property
    def is_persistent_backend(self) -> bool:
        return self.dialect == "postgres"

    def describe(self) -> str:
        if self.dialect == "sqlite":
            return f"SQLite file ({Path(self.target).name})" if self.target != ":memory:" else "SQLite (memory)"
        host = urlparse(self.target).hostname or "server"
        provider = "Neon " if "neon.tech" in host else ""
        return f"{provider}PostgreSQL ({host.split('.')[0]})"

    def _connect(self, initial: bool = False) -> None:
        if self.dialect == "sqlite":
            try:
                conn = sqlite3.connect(self.target, check_same_thread=False, timeout=15, isolation_level=None)
                conn.row_factory = sqlite3.Row
                conn.execute("PRAGMA foreign_keys = ON")
                if self.target != ":memory:":
                    conn.execute("PRAGMA journal_mode = WAL")
                self._conn = conn
            except sqlite3.Error as exc:
                raise DatabaseError(f"Could not open the local database file: {exc}") from exc
            return

        import psycopg
        from psycopg.rows import dict_row

        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
        last_exc: Exception | None = None
        # A scaled-to-zero Neon compute usually wakes in under a second; allow a few tries.
        for attempt in range(4 if initial else 3):
            try:
                self._conn = psycopg.connect(
                    self.target,
                    autocommit=True,           # explicit transactions only — no idle-in-transaction
                    row_factory=dict_row,
                    prepare_threshold=None,    # safe with Neon's pooled (PgBouncer) endpoint
                    connect_timeout=15,
                    keepalives=1, keepalives_idle=30, keepalives_interval=10, keepalives_count=3,
                    application_name="dayframe",
                )
                return
            except psycopg.OperationalError as exc:
                last_exc = exc
                time.sleep(0.6 * (attempt + 1))
        raise DatabaseError(
            "Could not connect to the cloud database. Check DATABASE_URL in Streamlit Secrets "
            f"and that the database exists. ({_safe(last_exc)})"
        ) from last_exc

    def _healthy(self) -> bool:
        if self.dialect == "sqlite":
            return self._conn is not None
        return self._conn is not None and not self._conn.closed and not self._conn.broken

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                finally:
                    self._conn = None

    # -------------------------------------------------------------- queries
    def _sql(self, sql: str) -> str:
        return sql.replace("?", "%s") if self.dialect == "postgres" else sql

    def _run(self, sql: str, params: Iterable[Any], returning_id: bool) -> Result:
        if self.dialect == "sqlite":
            cur = self._conn.execute(sql, tuple(params))
            rows = cur.fetchall() if cur.description else []
            return Result(rows, cur.lastrowid, cur.rowcount)
        q = self._sql(sql) + (" RETURNING id" if returning_id else "")
        with self._conn.cursor() as cur:
            cur.execute(q, tuple(params))
            rows = cur.fetchall() if cur.description else []
            new_id = rows[0]["id"] if returning_id and rows else None
            return Result([] if returning_id else rows, new_id, cur.rowcount)

    def _with_retry(self, sql: str, params: Iterable[Any], returning_id: bool = False) -> Result:
        with self._lock:
            if not self._healthy():
                if self._depth:
                    raise DatabaseError("Lost the database connection during a save. Nothing was saved — try again.")
                self._connect()
            try:
                return self._run(sql, params, returning_id)
            except sqlite3.Error as exc:
                raise DatabaseError(f"Database operation failed: {exc}") from exc
            except Exception as exc:
                if not _is_connection_error(exc):
                    if self.dialect == "postgres":
                        raise DatabaseError(f"Database operation failed: {_safe(exc)}") from exc
                    raise
                if self._depth:  # never replay half a transaction
                    raise DatabaseError("Lost the database connection during a save. Nothing was saved — try again.") from exc
                self._connect()
                return self._run(sql, params, returning_id)

    def execute(self, sql: str, params: Iterable[Any] = ()) -> Result:
        return self._with_retry(sql, params)

    def insert(self, sql: str, params: Iterable[Any] = ()) -> int:
        """INSERT … and return the new row id on either backend."""
        res = self._with_retry(sql, params, returning_id=self.dialect == "postgres")
        return int(res.lastrowid)

    @contextmanager
    def transaction(self):
        """Atomic, re-entrant. The outermost block commits; any exception rolls everything back."""
        with self._lock:
            if self._depth == 0:
                if not self._healthy():
                    self._connect()
                if self.dialect == "postgres":
                    # cheap liveness probe so a stale connection fails *before* the transaction starts
                    try:
                        self._conn.execute("SELECT 1")
                    except Exception as exc:
                        if not _is_connection_error(exc):
                            raise
                        self._connect()
            self._depth += 1
            try:
                if self.dialect == "postgres":
                    with self._conn.transaction():
                        yield self
                else:
                    if self._depth == 1:
                        self._conn.execute("BEGIN IMMEDIATE")
                    try:
                        yield self
                    except BaseException:
                        if self._depth == 1:
                            self._conn.execute("ROLLBACK")
                        raise
                    else:
                        if self._depth == 1:
                            self._conn.execute("COMMIT")
            except DatabaseError:
                raise
            except sqlite3.Error as exc:
                raise DatabaseError(f"Save failed and was rolled back: {exc}") from exc
            except Exception as exc:
                if self.dialect == "postgres" and _is_db_error(exc):
                    raise DatabaseError(f"Save failed and was rolled back: {_safe(exc)}") from exc
                raise
            finally:
                self._depth -= 1

    # --------------------------------------------------------------- schema
    def _apply_schema(self) -> None:
        with self._lock:
            if self.dialect == "sqlite":
                self._conn.executescript(_SQLITE_SCHEMA)
            else:
                with self._conn.transaction():
                    for stmt in [s.strip() for s in _PG_SCHEMA.split(";") if s.strip()]:
                        self._conn.execute(stmt)
            self.execute("INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO NOTHING",
                         ("schema_version", SCHEMA_VERSION))

    def reset_sequences(self) -> None:
        """After inserting explicit ids (restore/migration), move id counters past the max."""
        if self.dialect != "postgres":
            return
        for t in _ID_TABLES:
            self.execute(
                f"SELECT setval(pg_get_serial_sequence('{t}', 'id'), "
                f"COALESCE((SELECT MAX(id) FROM {t}), 0) + 1, false)"
            )

    def sqlite_file_bytes(self) -> bytes | None:
        if self.dialect != "sqlite":
            return None
        with self._lock, tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "backup.db"
            dest = sqlite3.connect(target)
            self._conn.backup(dest)
            dest.close()
            return target.read_bytes()


def _is_connection_error(exc: Exception) -> bool:
    try:
        import psycopg
    except ImportError:
        return False
    return isinstance(exc, (psycopg.OperationalError, psycopg.InterfaceError))


def _is_db_error(exc: Exception) -> bool:
    try:
        import psycopg
    except ImportError:
        return False
    return isinstance(exc, psycopg.Error)


def _safe(exc: Exception | None) -> str:
    """Error text without connection strings or passwords."""
    if exc is None:
        return "unknown error"
    text = str(exc).splitlines()[0] if str(exc) else exc.__class__.__name__
    if "postgres" in text and "@" in text:
        return exc.__class__.__name__
    return text[:200]


def connect(target: str | Path) -> Database:
    return Database(target)
