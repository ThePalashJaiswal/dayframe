"""Deterministic agenda scheduler.

Design decision: the AI interprets *what* needs doing; this module decides *when*.
Placement is rule-based, so it is repeatable, testable and never invents dates.
Every placement it cannot make cleanly is flagged rather than forced silently.
"""
from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from dayframe.core.dates import fmt, working_days_between
from dayframe.models import PRIORITY_RANK, Settings, Task


@dataclass
class ScheduleResult:
    assignments: dict[int, date | None] = field(default_factory=dict)  # proposed planned dates
    flags: dict[int, str] = field(default_factory=dict)
    load: dict[date, int] = field(default_factory=dict)  # minutes per working day
    capacity: int = 0
    days: list[date] = field(default_factory=list)
    unscheduled: list[int] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def changes_against(self, tasks: dict[int, Task]) -> list[tuple[Task, date | None, date | None]]:
        out = []
        for tid, new in self.assignments.items():
            t = tasks[tid]
            if t.planned_date != new:
                out.append((t, t.planned_date, new))
        return out


def _order(tasks: list[Task], flags: dict[int, str]) -> list[Task]:
    """Dependency-respecting order; among ready tasks: deadline, then priority, then age."""
    by_id = {t.id: t for t in tasks}
    indeg = {t.id: 0 for t in tasks}
    children: dict[int, list[int]] = {t.id: [] for t in tasks}
    for t in tasks:
        for dep in t.dependencies:
            if dep in by_id and dep != t.id:
                indeg[t.id] += 1
                children[dep].append(t.id)

    def key(t: Task):
        return (t.deadline or date.max, PRIORITY_RANK.get(t.priority, 2), t.id)

    heap = [(key(t), t.id) for t in tasks if indeg[t.id] == 0]
    heapq.heapify(heap)
    ordered: list[Task] = []
    while heap:
        _, tid = heapq.heappop(heap)
        ordered.append(by_id[tid])
        for c in children[tid]:
            indeg[c] -= 1
            if indeg[c] == 0:
                heapq.heappush(heap, (key(by_id[c]), c))
    leftover = [t for t in tasks if t not in ordered]
    for t in sorted(leftover, key=key):
        flags[t.id] = "Circular dependency — check the dependency links"
        ordered.append(t)
    return ordered


def schedule(
    tasks: list[Task],
    settings: Settings,
    start: date,
    end: date,
    *,
    full_replan: bool = False,
    affected_ids: set[int] | None = None,
) -> ScheduleResult:
    """Propose planned dates for active tasks within [start, end].

    - Locked dates (explicitly requested by the user) are never moved; conflicts are flagged.
    - In incremental mode only new/affected/unscheduled/slipped tasks are placed;
      everything else keeps its date and counts as existing load.
    """
    affected_ids = affected_ids or set()
    res = ScheduleResult(capacity=settings.usable_minutes_per_day)
    res.days = working_days_between(start, end, settings.working_days)
    res.load = {d: 0 for d in res.days}
    active = [t for t in tasks if t.is_active]
    by_id = {t.id: t for t in tasks}
    if not res.days:
        res.warnings.append("No working days in the selected range. Check Settings → Working days.")
        for t in active:
            if not t.planned_locked:
                res.flags[t.id] = "No working days in planning horizon"
        return res

    to_place: list[Task] = []
    for t in active:
        if t.planned_locked:
            if t.planned_date in res.load:
                res.load[t.planned_date] += t.estimated_minutes
            elif t.planned_date and t.planned_date < start:
                res.flags[t.id] = f"Your requested date ({fmt(t.planned_date)}) has passed — pick a new date"
            elif t.planned_date and start <= t.planned_date <= end:
                res.flags[t.id] = f"Requested date {fmt(t.planned_date)} is a non-working day"
            continue
        keep = (
            not full_replan
            and t.id not in affected_ids
            and t.planned_date is not None
            and t.planned_date >= start
            and (t.planned_date > end or t.planned_date in res.load)
        )
        if keep:
            if t.planned_date in res.load:
                res.load[t.planned_date] += t.estimated_minutes
        else:
            to_place.append(t)

    cap = res.capacity
    planned: dict[int, date | None] = {t.id: t.planned_date for t in active}
    group_day: dict[str, date] = {}
    for t in active:
        if t not in to_place and t.group_key and t.planned_date:
            group_day.setdefault(t.group_key, t.planned_date)

    horizon_len = len(res.days)
    for t in _order(to_place, res.flags):
        dur = t.estimated_minutes
        earliest = start
        for dep_id in t.dependencies:
            dep = by_id.get(dep_id)
            if dep is None or not dep.is_active:
                continue
            dep_date = planned.get(dep_id)
            if dep_date is None:
                res.flags[t.id] = f"Waiting on T-{dep_id}, which is not scheduled yet"
            else:
                earliest = max(earliest, dep_date)
        latest = min(end, t.deadline) if t.deadline else end
        candidates = [d for d in res.days if earliest <= d <= latest]
        fits = [d for d in candidates if res.load[d] + dur <= cap]

        choice: date | None = None
        if t.deadline and t.deadline < start:
            pool = [d for d in res.days if d >= earliest]
            choice = next((d for d in pool if res.load[d] + dur <= cap), pool[0] if pool else None)
            res.flags[t.id] = f"Overdue — deadline was {fmt(t.deadline)}"
        elif t.deadline and not candidates:
            pool = [d for d in res.days if d >= earliest]
            choice = pool[0] if pool else None
            res.flags[t.id] = f"Deadline {fmt(t.deadline)} cannot be met — a dependency finishes later"
        elif fits:
            grouped = group_day.get(t.group_key) if t.group_key else None
            if grouped in fits:
                choice = grouped
            elif t.priority in ("Critical", "High"):
                choice = fits[0]
            else:
                pool = fits
                if t.deadline:  # keep the deadline day itself as buffer when possible
                    pre = [d for d in fits if d < t.deadline]
                    pool = pre or fits
                elif t.priority == "Medium":
                    window = max(2, int(horizon_len * 0.6))
                    early = [d for d in fits if d in res.days[:window]]
                    pool = early or fits
                choice = min(pool, key=lambda d: (res.load[d], d))
        elif candidates:
            if dur > cap:
                choice = min(candidates, key=lambda d: (res.load[d], d))
                res.flags[t.id] = "Longer than one day's capacity — consider splitting this task"
            elif t.deadline:
                choice = min(candidates, key=lambda d: (res.load[d], d))
                res.flags[t.id] = f"Day is over capacity to meet the {fmt(t.deadline)} deadline"
            else:
                res.flags[t.id] = "Does not fit in this planning horizon — extend the range or lower load"
        else:
            res.flags[t.id] = "Does not fit in this planning horizon — extend the range or lower load"

        res.assignments[t.id] = choice
        planned[t.id] = choice
        if choice is None:
            res.unscheduled.append(t.id)
        else:
            res.load[choice] = res.load.get(choice, 0) + dur
            if t.group_key:
                group_day.setdefault(t.group_key, choice)

    overloaded = [d for d, m in res.load.items() if m > cap]
    if overloaded:
        res.warnings.append(
            "Over capacity on " + ", ".join(fmt(d) for d in overloaded) + "."
        )
    return res


@dataclass
class Slot:
    start: datetime
    end: datetime
    task: Task
    overflow: bool


def day_timeline(tasks: list[Task], day: date, work_start: str, work_end: str) -> list[Slot]:
    """Lay a day's tasks out back-to-back from the start of working hours."""
    ordered = _order(sorted(tasks, key=lambda t: t.id), {})
    sh, sm = (int(x) for x in work_start.split(":"))
    eh, em = (int(x) for x in work_end.split(":"))
    cursor = datetime(day.year, day.month, day.day, sh, sm)
    close = datetime(day.year, day.month, day.day, eh, em)
    slots = []
    for t in ordered:
        finish = cursor + timedelta(minutes=t.estimated_minutes)
        slots.append(Slot(cursor, finish, t, finish > close))
        cursor = finish
    return slots
