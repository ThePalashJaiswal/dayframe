"""All reads and writes go through this repository so every change is audited."""
from __future__ import annotations

import json
from dataclasses import asdict, fields
from datetime import date, timedelta
from typing import Any, Iterable

from dayframe.core.dates import now_iso, parse_date
from dayframe.db.database import Database
from dayframe.models import ACTIVE_STATUSES, Settings, Task

_TASK_FIELDS = [f.name for f in fields(Task) if f.name != "id"]
_BOOL_FIELDS = {"planned_locked", "is_recurring", "delegable", "needs_followup", "needs_clarification"}
_DATE_FIELDS = {"deadline", "planned_date"}


def _to_db(name: str, value: Any) -> Any:
    if name in _DATE_FIELDS:
        d = parse_date(value)
        return d.isoformat() if d else None
    if name in _BOOL_FIELDS:
        return 1 if value else 0
    if name == "dependencies":
        return json.dumps(sorted({int(v) for v in (value or [])}))
    if name == "estimated_minutes":
        return max(5, int(value or 30))
    return "" if value is None else value


def _row_to_task(row) -> Task:
    d = dict(row)
    kwargs: dict[str, Any] = {}
    for name in ["id", *_TASK_FIELDS]:
        v = d.get(name)
        if name in _DATE_FIELDS:
            v = parse_date(v)
        elif name in _BOOL_FIELDS:
            v = bool(v)
        elif name == "dependencies":
            try:
                v = [int(x) for x in json.loads(v or "[]")]
            except (ValueError, TypeError):
                v = []
        elif v is None and name not in ("id",):
            v = ""
        kwargs[name] = v
    return Task(**kwargs)


def _comparable(name: str, value: Any) -> Any:
    if name in _DATE_FIELDS:
        d = parse_date(value)
        return d.isoformat() if d else None
    if name in _BOOL_FIELDS:
        return bool(value)
    if name == "dependencies":
        return sorted({int(v) for v in (value or [])})
    return value


class Repository:
    def __init__(self, db: Database, tz_name: str = "Asia/Kolkata"):
        self.db = db
        self.tz_name = tz_name

    # ------------------------------------------------------------------ tasks
    def add_task(self, task: Task, actor: str = "user", batch_id: str = "") -> int:
        ts = now_iso(self.tz_name)
        task.created_at = task.created_at or ts
        task.updated_at = ts
        cols = _TASK_FIELDS
        values = [_to_db(c, getattr(task, c)) for c in cols]
        with self.db.transaction():
            task_id = self.db.insert(
                f"INSERT INTO tasks ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                values,
            )
            self._audit(task_id, "created", {"title": [None, task.title]}, actor, batch_id, ts)
        task.id = task_id
        return task_id

    def get(self, task_id: int) -> Task | None:
        row = self.db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return _row_to_task(row) if row else None

    def list_tasks(self, statuses: Iterable[str] | None = None) -> list[Task]:
        if statuses:
            statuses = list(statuses)
            q = f"SELECT * FROM tasks WHERE status IN ({', '.join('?' * len(statuses))}) ORDER BY id"
            rows = self.db.execute(q, statuses).fetchall()
        else:
            rows = self.db.execute("SELECT * FROM tasks ORDER BY id").fetchall()
        return [_row_to_task(r) for r in rows]

    def active_tasks(self) -> list[Task]:
        return self.list_tasks(ACTIVE_STATUSES)

    def update(
        self,
        task_id: int,
        changes: dict[str, Any],
        actor: str = "user",
        batch_id: str = "",
        action: str = "updated",
    ) -> dict[str, list]:
        current = self.get(task_id)
        if current is None:
            raise KeyError(f"Task T-{task_id} does not exist")
        diff: dict[str, list] = {}
        for name, new in changes.items():
            if name not in _TASK_FIELDS or name in ("created_at", "updated_at"):
                continue
            old = getattr(current, name)
            if _comparable(name, old) != _comparable(name, new):
                diff[name] = [_comparable(name, old), _comparable(name, new)]
        if not diff:
            return {}
        ts = now_iso(self.tz_name)
        sets = ", ".join(f"{k} = ?" for k in diff) + ", updated_at = ?"
        values = [_to_db(k, changes[k]) for k in diff] + [ts, task_id]
        with self.db.transaction():
            self.db.execute(f"UPDATE tasks SET {sets} WHERE id = ?", values)
            self._audit(task_id, action, diff, actor, batch_id, ts)
        return diff

    def complete(self, task_id: int, actor: str = "user", batch_id: str = "") -> int | None:
        """Mark complete. For recurring tasks, creates the next occurrence and returns its id."""
        with self.db.transaction():
            return self._complete(task_id, actor, batch_id)

    def _complete(self, task_id: int, actor: str, batch_id: str) -> int | None:
        task = self.get(task_id)
        if task is None:
            raise KeyError(f"Task T-{task_id} does not exist")
        self.update(
            task_id,
            {"status": "Completed", "completed_at": now_iso(self.tz_name)},
            actor=actor, batch_id=batch_id, action="completed",
        )
        if task.is_recurring and task.recurrence_rule in ("daily", "weekly", "monthly"):
            base = task.planned_date or task.deadline or date.today()
            step = {"daily": timedelta(days=1), "weekly": timedelta(weeks=1), "monthly": timedelta(days=30)}[
                task.recurrence_rule
            ]
            nxt = Task(**{k: v for k, v in asdict(task).items() if k not in ("id",)})
            nxt.status, nxt.completed_at, nxt.created_at = "Pending", "", ""
            nxt.planned_date = base + step if task.planned_date else None
            nxt.deadline = task.deadline + step if task.deadline else None
            nxt.notes = (task.notes + f"\nNext occurrence of T-{task_id}.").strip()
            return self.add_task(nxt, actor="system", batch_id=batch_id)
        return None

    def reopen(self, task_id: int, actor: str = "user") -> None:
        self.update(task_id, {"status": "Pending", "completed_at": ""}, actor=actor, action="reopened")

    def delete(self, task_id: int, actor: str = "user") -> None:
        task = self.get(task_id)
        if task is None:
            return
        ts = now_iso(self.tz_name)
        with self.db.transaction():
            self.db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            self._audit(task_id, "deleted", {"title": [task.title, None]}, actor, "", ts)
            # Remove dangling dependency references
            for row in self.db.execute("SELECT id, dependencies FROM tasks").fetchall():
                deps = json.loads(row["dependencies"] or "[]")
                if task_id in deps:
                    deps.remove(task_id)
                    self.db.execute("UPDATE tasks SET dependencies = ? WHERE id = ?", (json.dumps(deps), row["id"]))

    # ------------------------------------------------------------------ audit
    def _audit(self, task_id, action, changes, actor, batch_id, ts) -> None:
        self.db.execute(
            "INSERT INTO audit_log(task_id, action, changes, actor, batch_id, at) VALUES (?,?,?,?,?,?)",
            (task_id, action, json.dumps(changes, default=str), actor, batch_id, ts),
        )

    def audit_for(self, task_id: int) -> list[dict]:
        rows = self.db.execute(
            "SELECT * FROM audit_log WHERE task_id = ? ORDER BY id DESC", (task_id,)
        ).fetchall()
        return [{**dict(r), "changes": json.loads(r["changes"] or "{}")} for r in rows]

    def recent_audit(self, limit: int = 50) -> list[dict]:
        rows = self.db.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [{**dict(r), "changes": json.loads(r["changes"] or "{}")} for r in rows]

    # ------------------------------------------------------------------ inbox
    def add_inbox(self, kind: str, text: str, source: str = "", batch_id: str = "") -> None:
        with self.db.transaction():
            self.db.execute(
                "INSERT INTO inbox_items(kind, text, source, batch_id, created_at) VALUES (?,?,?,?,?)",
                (kind, text, source, batch_id, now_iso(self.tz_name)),
            )

    def inbox(self, include_archived: bool = False) -> list[dict]:
        q = "SELECT * FROM inbox_items" + ("" if include_archived else " WHERE archived = 0") + " ORDER BY id DESC"
        return [dict(r) for r in self.db.execute(q).fetchall()]

    def archive_inbox(self, item_id: int) -> None:
        with self.db.transaction():
            self.db.execute("UPDATE inbox_items SET archived = 1 WHERE id = ?", (item_id,))

    # --------------------------------------------------------------- settings
    def load_settings(self) -> Settings:
        s = Settings()
        for row in self.db.execute("SELECT key, value FROM settings").fetchall():
            if hasattr(s, row["key"]):
                try:
                    setattr(s, row["key"], json.loads(row["value"]))
                except ValueError:
                    pass
        return s

    def save_settings(self, s: Settings) -> None:
        with self.db.transaction():
            for k, v in asdict(s).items():
                self.db.execute(
                    "INSERT INTO settings(key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (k, json.dumps(v)),
                )

    # -------------------------------------------------------------- plan runs
    def record_plan_run(self, batch_id: str, start: date, end: date, summary: dict) -> None:
        with self.db.transaction():
            self.db.execute(
                "INSERT INTO plan_runs(batch_id, horizon_start, horizon_end, summary, created_at) VALUES (?,?,?,?,?)",
                (batch_id, start.isoformat(), end.isoformat(), json.dumps(summary, default=str), now_iso(self.tz_name)),
            )

    def plan_runs(self, limit: int = 20) -> list[dict]:
        rows = self.db.execute("SELECT * FROM plan_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [{**dict(r), "summary": json.loads(r["summary"] or "{}")} for r in rows]

    # ---------------------------------------------------------- backup/restore
    def export_json(self) -> dict:
        out = {"format": "dayframe-backup", "version": 1, "exported_at": now_iso(self.tz_name)}
        for table in ("tasks", "audit_log", "inbox_items", "settings", "plan_runs"):
            out[table] = [dict(r) for r in self.db.execute(f"SELECT * FROM {table}").fetchall()]
        return out

    def import_json(self, data: dict) -> dict[str, int]:
        if data.get("format") != "dayframe-backup":
            raise ValueError("This file is not a DAYFRAME backup.")
        counts = {}
        with self.db.transaction():
            for table in ("tasks", "audit_log", "inbox_items", "settings", "plan_runs"):
                rows = data.get(table, [])
                self.db.execute(f"DELETE FROM {table}")
                for row in rows:
                    cols = list(row.keys())
                    self.db.execute(
                        f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                        [row[c] for c in cols],
                    )
                counts[table] = len(rows)
            self.db.reset_sequences()
        return counts

    # ------------------------------------------------------------------- meta
    def get_meta(self, key: str) -> str | None:
        row = self.db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def set_meta(self, key: str, value: str) -> None:
        self.db.execute(
            "INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    def reset_all(self) -> None:
        with self.db.transaction():
            for table in ("tasks", "audit_log", "inbox_items", "plan_runs"):
                self.db.execute(f"DELETE FROM {table}")
