"""Turns raw engine output (Claude or demo) into a validated, reviewable change set.

Nothing the engine returns reaches the database without passing through here and
then through the user's review screen.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from dayframe.core.dates import parse_date
from dayframe.models import CATEGORIES, PRIORITIES, RECURRENCE, Task

UPDATE_ACTIONS = ("update", "complete", "reschedule", "reprioritise", "cancel")
_ALLOWED_UPDATE_FIELDS = {
    "title", "description", "priority", "deadline", "planned_date",
    "estimated_minutes", "category", "notes_append", "delegable", "needs_followup",
}


@dataclass
class ProposedTask:
    temp_id: str
    task: Task
    depends_on: list[str] = field(default_factory=list)  # temp ids ("N2") or existing ids ("12")
    deadline_phrase: str = ""
    requested_date_phrase: str = ""
    legibility: str = "clear"
    merged_from: list[str] = field(default_factory=list)
    possible_duplicate_of: int | None = None
    warnings: list[str] = field(default_factory=list)
    include: bool = True


@dataclass
class ProposedUpdate:
    task_id: int
    action: str
    fields: dict[str, Any]
    reason: str = ""
    original_text: str = ""
    lock_planned_date: bool = False
    warnings: list[str] = field(default_factory=list)
    include: bool = True


@dataclass
class ChangeSet:
    new_tasks: list[ProposedTask] = field(default_factory=list)
    updates: list[ProposedUpdate] = field(default_factory=list)
    non_tasks: list[dict] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    clarifications: list[str] = field(default_factory=list)
    unreadable: list[str] = field(default_factory=list)
    unmatched_instructions: list[str] = field(default_factory=list)
    summary: str = ""
    engine: str = "claude"

    @property
    def is_empty(self) -> bool:
        return not (self.new_tasks or self.updates or self.non_tasks or self.unmatched_instructions)


def _priority(v: Any) -> str:
    s = str(v or "").strip().capitalize()
    return s if s in PRIORITIES else "Medium"


def _category(v: Any) -> str:
    s = str(v or "").strip()
    for c in CATEGORIES:
        if c.lower() == s.lower():
            return c
    return "Other" if not s else s[:40]


def _minutes(v: Any, default: int) -> int:
    try:
        m = int(float(v))
    except (TypeError, ValueError):
        return default
    return min(max(m, 5), 8 * 60)


def _date_field(raw: Any, label: str, today: date, warnings: list[str], allow_past: bool = False) -> date | None:
    if raw in (None, "", "null"):
        return None
    d = parse_date(raw)
    if d is None:
        warnings.append(f"{label} '{raw}' was not a valid date and was left blank — please confirm")
        return None
    if d < today and not allow_past:
        warnings.append(f"{label} {d.isoformat()} is in the past")
    return d


def normalise(raw: dict, existing: list[Task], today: date, default_minutes: int = 30) -> ChangeSet:
    cs = ChangeSet(summary=str(raw.get("summary", "") or ""), engine=str(raw.get("engine", "claude")))
    existing_ids = {t.id for t in existing}

    for i, item in enumerate(raw.get("new_tasks", []) or []):
        title = str(item.get("title", "") or "").strip()
        if not title:
            text = str(item.get("original_text", "")).strip()
            if text:
                cs.unmatched_instructions.append(text)
            continue
        warnings: list[str] = []
        deadline = _date_field(item.get("deadline"), "Deadline", today, warnings)
        requested = _date_field(item.get("requested_date"), "Requested date", today, warnings)
        rec = str(item.get("recurrence_rule", "") or "").lower()
        rec = rec if rec in RECURRENCE else ""
        legibility = str(item.get("legibility", "clear") or "clear").lower()
        needs_clar = bool(item.get("needs_clarification")) or legibility != "clear" or bool(warnings)
        clar_note = str(item.get("clarification_question", "") or "")
        if legibility != "clear" and not clar_note:
            clar_note = "Handwriting unclear — confirm the wording"
        if deadline and requested and requested > deadline:
            warnings.append("Requested date is after the deadline")
        task = Task(
            title=title[:200],
            description=str(item.get("description", "") or ""),
            category=_category(item.get("category")),
            priority=_priority(item.get("priority")),
            source=str(item.get("source", "") or "Typed instruction"),
            original_text=str(item.get("original_text", "") or ""),
            deadline=deadline,
            planned_date=requested,
            planned_locked=requested is not None,
            estimated_minutes=_minutes(item.get("estimated_minutes"), default_minutes),
            is_recurring=bool(item.get("recurring")) or bool(rec),
            recurrence_rule=rec,
            delegable=bool(item.get("delegable")),
            needs_followup=bool(item.get("needs_followup")),
            needs_clarification=needs_clar,
            clarification_note=clar_note,
            group_key=str(item.get("group_key", "") or "")[:40],
            notes=str(item.get("delegate_note", "") or ""),
        )
        cs.new_tasks.append(
            ProposedTask(
                temp_id=str(item.get("temp_id") or f"N{i + 1}"),
                task=task,
                depends_on=[str(x) for x in (item.get("depends_on") or [])],
                deadline_phrase=str(item.get("deadline_phrase", "") or ""),
                requested_date_phrase=str(item.get("requested_date_phrase", "") or ""),
                legibility=legibility,
                merged_from=[str(x) for x in (item.get("merged_from") or [])],
                warnings=warnings,
            )
        )

    for item in raw.get("updates", []) or []:
        try:
            tid = int(str(item.get("task_id", "")).replace("T-", "").strip())
        except ValueError:
            tid = -1
        action = str(item.get("action", "update")).lower()
        text = str(item.get("original_text", "") or "")
        if tid not in existing_ids or action not in UPDATE_ACTIONS:
            cs.unmatched_instructions.append(
                text or f"Instruction referencing an unknown task ({item.get('task_id')})"
            )
            continue
        warnings = []
        fields_in = item.get("fields", {}) or {}
        clean: dict[str, Any] = {}
        for k, v in fields_in.items():
            if k not in _ALLOWED_UPDATE_FIELDS:
                continue
            if v is None or v == "" or (k == "estimated_minutes" and not v) or v is False:
                continue  # "" / 0 / null = leave unchanged
            if k in ("deadline", "planned_date"):
                d = _date_field(v, k.replace("_", " ").capitalize(), today, warnings)
                if d is not None or v in (None, ""):
                    clean[k] = d
            elif k == "priority":
                clean[k] = _priority(v)
            elif k == "estimated_minutes":
                clean[k] = _minutes(v, default_minutes)
            elif k == "category":
                clean[k] = _category(v)
            else:
                clean[k] = v
        if action == "complete":
            clean = {"status": "Completed"}
        elif action == "cancel":
            clean = {"status": "Cancelled"}
        cs.updates.append(
            ProposedUpdate(
                task_id=tid, action=action, fields=clean,
                reason=str(item.get("reason", "") or ""), original_text=text,
                lock_planned_date="planned_date" in clean and clean["planned_date"] is not None,
                warnings=warnings,
            )
        )

    for item in raw.get("non_tasks", []) or []:
        text = str(item.get("text", "") or "").strip()
        if text:
            kind = str(item.get("kind", "context")).lower()
            cs.non_tasks.append({"kind": kind if kind in ("reminder", "idea", "context") else "context",
                                 "text": text, "source": str(item.get("source", ""))})

    cs.conflicts = [str(c.get("description", c) if isinstance(c, dict) else c) for c in raw.get("conflicts", []) or []]
    cs.clarifications = [str(c.get("question", c) if isinstance(c, dict) else c) for c in raw.get("clarifications", []) or []]
    cs.unreadable = [
        str(u.get("note") or u.get("text_guess") or u) if isinstance(u, dict) else str(u)
        for u in raw.get("unreadable", []) or []
    ]
    cs.unmatched_instructions += [str(x) for x in raw.get("unmatched_instructions", []) or []]
    return cs
