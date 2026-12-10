"""Applies a user-approved change set to the repository."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from dayframe.core.normalise import ChangeSet
from dayframe.db.repository import Repository


@dataclass
class ApplyResult:
    batch_id: str
    created: list[int] = field(default_factory=list)
    updated: list[int] = field(default_factory=list)
    completed: list[int] = field(default_factory=list)
    inbox_saved: int = 0

    @property
    def affected(self) -> set[int]:
        return set(self.created) | set(self.updated)


def new_batch_id() -> str:
    return uuid.uuid4().hex[:10]


def apply_change_set(repo: Repository, cs: ChangeSet, batch_id: str | None = None) -> ApplyResult:
    """Atomic: either every approved change is saved, or none is."""
    with repo.db.transaction():
        return _apply(repo, cs, batch_id or new_batch_id())


def _apply(repo: Repository, cs: ChangeSet, batch_id: str) -> ApplyResult:
    result = ApplyResult(batch_id=batch_id)
    temp_map: dict[str, int] = {}

    # 1. create tasks (dependencies resolved in a second pass, because they may point forward)
    included = [p for p in cs.new_tasks if p.include]
    for p in included:
        p.task.dependencies = []
        tid = repo.add_task(p.task, actor="ai", batch_id=batch_id)
        temp_map[p.temp_id] = tid
        result.created.append(tid)
    for p in included:
        deps = []
        for ref in p.depends_on:
            if ref in temp_map:
                deps.append(temp_map[ref])
            else:
                try:
                    deps.append(int(ref.replace("T-", "")))
                except ValueError:
                    continue
        deps = [d for d in deps if d != temp_map[p.temp_id] and repo.get(d) is not None]
        if deps:
            repo.update(temp_map[p.temp_id], {"dependencies": deps}, actor="ai", batch_id=batch_id)

    # 2. updates to existing tasks
    for u in cs.updates:
        if not u.include:
            continue
        if u.action == "complete":
            repo.complete(u.task_id, actor="ai", batch_id=batch_id)
            result.completed.append(u.task_id)
            continue
        fields = dict(u.fields)
        if "notes_append" in fields:
            current = repo.get(u.task_id)
            extra = str(fields.pop("notes_append") or "").strip()
            if extra and current:
                fields["notes"] = (current.notes + "\n" + extra).strip()
        if u.lock_planned_date:
            fields["planned_locked"] = True
        action = {"reschedule": "rescheduled", "reprioritise": "reprioritised", "cancel": "cancelled"}.get(
            u.action, "updated"
        )
        if repo.update(u.task_id, fields, actor="ai", batch_id=batch_id, action=action):
            result.updated.append(u.task_id)

    # 3. nothing is silently discarded: non-tasks and unmatched text go to the inbox
    for item in cs.non_tasks:
        repo.add_inbox(item["kind"], item["text"], item.get("source", ""), batch_id)
        result.inbox_saved += 1
    for text in cs.unmatched_instructions:
        repo.add_inbox("context", f"Unprocessed instruction: {text}", "engine", batch_id)
        result.inbox_saved += 1
    for c in cs.conflicts:
        repo.add_inbox("reminder", f"Conflict: {c}", "engine", batch_id)
        result.inbox_saved += 1
    for q in cs.clarifications:
        repo.add_inbox("reminder", f"Clarify: {q}", "engine", batch_id)
        result.inbox_saved += 1
    return result
