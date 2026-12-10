"""CSV, printable agenda and database backup exports."""
from __future__ import annotations

import html
import json
from datetime import date

import pandas as pd

from dayframe.core.dates import fmt
from dayframe.core.scheduler import day_timeline
from dayframe.models import Settings, Task

_COLUMNS = ["id", "title", "priority", "status", "category", "deadline", "planned_date", "estimated_minutes",
            "dependencies", "source", "description", "notes", "original_text", "created_at", "updated_at",
            "completed_at"]


def tasks_frame(tasks: list[Task]) -> pd.DataFrame:
    rows = []
    for t in tasks:
        d = t.to_dict()
        d["dependencies"] = ", ".join(f"T-{x}" for x in t.dependencies)
        rows.append({k: d.get(k) for k in _COLUMNS})
    return pd.DataFrame(rows, columns=_COLUMNS)


def tasks_csv(tasks: list[Task]) -> bytes:
    return tasks_frame(tasks).to_csv(index=False).encode("utf-8-sig")


def agenda_csv(tasks: list[Task], start: date, end: date, settings: Settings) -> bytes:
    rows = []
    d = start
    from datetime import timedelta
    while d <= end:
        day_tasks = [t for t in tasks if t.planned_date == d and t.is_active]
        for s in day_timeline(day_tasks, d, settings.work_start, settings.work_end):
            rows.append({"date": d.isoformat(), "start": s.start.strftime("%H:%M"), "end": s.end.strftime("%H:%M"),
                         "task_id": f"T-{s.task.id}", "title": s.task.title, "priority": s.task.priority,
                         "deadline": s.task.deadline.isoformat() if s.task.deadline else "",
                         "minutes": s.task.estimated_minutes, "after_hours": "yes" if s.overflow else ""})
        d += timedelta(days=1)
    cols = ["date", "start", "end", "task_id", "title", "priority", "deadline", "minutes", "after_hours"]
    return pd.DataFrame(rows, columns=cols).to_csv(index=False).encode("utf-8-sig")


def printable_day(day: date, tasks: list[Task], settings: Settings) -> bytes:
    slots = day_timeline([t for t in tasks if t.planned_date == day and t.is_active], day,
                         settings.work_start, settings.work_end)
    total = sum(s.task.estimated_minutes for s in slots)
    rows = "".join(
        f"<tr><td class='t'>{s.start:%H:%M}–{s.end:%H:%M}</td>"
        f"<td><span class='box'></span></td>"
        f"<td><b>{html.escape(s.task.title)}</b>"
        f"{'<div class=d>' + html.escape(s.task.description) + '</div>' if s.task.description else ''}</td>"
        f"<td>{s.task.priority}</td><td>{fmt(s.task.deadline) if s.task.deadline else ''}</td></tr>"
        for s in slots
    ) or "<tr><td colspan=5 class='empty'>Nothing planned for this day.</td></tr>"
    page = f"""<!doctype html><html><head><meta charset="utf-8"><title>DAYFRAME — {day:%d %b %Y}</title>
<style>
body{{font-family:Inter,-apple-system,Segoe UI,sans-serif;color:#1f1f1d;margin:40px;}}
h1{{font-size:22px;margin:0}} .sub{{color:#6b6a66;margin:4px 0 24px;font-size:13px}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
th{{text-align:left;font-weight:600;color:#6b6a66;border-bottom:1px solid #ddd;padding:8px 6px;font-size:11px;text-transform:uppercase;letter-spacing:.04em}}
td{{border-bottom:1px solid #eee;padding:10px 6px;vertical-align:top}} .t{{white-space:nowrap;color:#6b6a66}}
.box{{display:inline-block;width:12px;height:12px;border:1.5px solid #888;border-radius:3px}}
.d{{color:#6b6a66;font-size:12px;margin-top:2px}} .empty{{color:#999;text-align:center;padding:30px}}
.notes{{margin-top:32px;border-top:1px solid #ddd;padding-top:12px;color:#6b6a66;font-size:12px;height:120px}}
@media print{{body{{margin:16mm}}}}
</style></head><body>
<h1>{day:%A, %d %B %Y}</h1>
<div class="sub">{len(slots)} tasks · {total // 60}h {total % 60:02d}m planned · working hours {settings.work_start}–{settings.work_end}</div>
<table><tr><th>Time</th><th></th><th>Task</th><th>Priority</th><th>Deadline</th></tr>{rows}</table>
<div class="notes">Notes</div>
<script>window.onload=()=>window.print()</script>
</body></html>"""
    return page.encode("utf-8")


def json_backup_bytes(data: dict) -> bytes:
    return json.dumps(data, ensure_ascii=False, indent=1, default=str).encode("utf-8")
