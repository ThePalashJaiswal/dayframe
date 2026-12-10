"""Domain models shared by every layer."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import date
from typing import Any

PRIORITIES = ["Critical", "High", "Medium", "Low"]
PRIORITY_RANK = {p: i for i, p in enumerate(PRIORITIES)}
STATUSES = ["Pending", "In progress", "Completed", "Cancelled"]
ACTIVE_STATUSES = ("Pending", "In progress")
SOURCES = ["Handwritten image", "Typed instruction", "Handwritten + typed", "Manual"]
RECURRENCE = ["", "daily", "weekly", "monthly"]
CATEGORIES = [
    "Meetings", "Review", "Follow-up", "Reporting", "Planning",
    "Operations", "People / HR", "Finance", "Communication", "Admin", "Other",
]
INBOX_KINDS = ["reminder", "idea", "context"]


@dataclass
class Task:
    title: str
    id: int | None = None
    description: str = ""
    category: str = "Other"
    priority: str = "Medium"
    status: str = "Pending"
    source: str = "Typed instruction"
    original_text: str = ""
    deadline: date | None = None
    planned_date: date | None = None
    planned_locked: bool = False  # True when the user explicitly asked for this date
    estimated_minutes: int = 30
    dependencies: list[int] = field(default_factory=list)
    notes: str = ""
    is_recurring: bool = False
    recurrence_rule: str = ""
    delegable: bool = False
    needs_followup: bool = False
    needs_clarification: bool = False
    clarification_note: str = ""
    group_key: str = ""
    schedule_flag: str = ""
    created_at: str = ""
    updated_at: str = ""
    completed_at: str = ""

    @property
    def is_active(self) -> bool:
        return self.status in ACTIVE_STATUSES

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        for k in ("deadline", "planned_date"):
            d[k] = d[k].isoformat() if d[k] else None
        return d


@dataclass
class Settings:
    working_days: list[int] = field(default_factory=lambda: [0, 1, 2, 3, 4, 5])  # Mon=0
    work_start: str = "10:00"
    work_end: str = "19:00"
    daily_capacity_hours: float = 6.0
    buffer_percent: int = 20
    default_horizon_days: int = 7
    default_duration_minutes: int = 30
    timezone: str = "Asia/Kolkata"
    model: str = ""
    agenda_start: str = ""  # ISO date; blank = today

    @property
    def usable_minutes_per_day(self) -> int:
        return int(self.daily_capacity_hours * 60 * (100 - self.buffer_percent) / 100)
