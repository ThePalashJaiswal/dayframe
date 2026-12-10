"""Date helpers. Every 'today' in the app comes from here so the time zone is respected."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def tz(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("Asia/Kolkata")


def now(tz_name: str = "Asia/Kolkata") -> datetime:
    return datetime.now(tz(tz_name))


def today(tz_name: str = "Asia/Kolkata") -> date:
    return now(tz_name).date()


def now_iso(tz_name: str = "Asia/Kolkata") -> str:
    return now(tz_name).isoformat(timespec="seconds")


def parse_date(value) -> date | None:
    """Strict ISO parser. Returns None for anything invalid — never guesses."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        return None


def working_days_between(start: date, end: date, working: list[int]) -> list[date]:
    days, d = [], start
    while d <= end:
        if d.weekday() in working:
            days.append(d)
        d += timedelta(days=1)
    return days


def fmt(d: date | None, with_weekday: bool = True) -> str:
    if not d:
        return "—"
    return d.strftime("%a %d %b") if with_weekday else d.strftime("%d %b %Y")


def relative_label(d: date | None, ref: date) -> str:
    if not d:
        return "—"
    delta = (d - ref).days
    if delta == 0:
        return "Today"
    if delta == 1:
        return "Tomorrow"
    if delta == -1:
        return "Yesterday"
    if 1 < delta < 7:
        return d.strftime("%A")
    return fmt(d)
