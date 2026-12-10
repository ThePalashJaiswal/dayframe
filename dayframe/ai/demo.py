"""Demo engine: lets the whole interface be explored without an API key.

It is a transparent rule-based parser, not an imitation of the AI. Image "extraction"
returns clearly labelled sample tasks — it does not read the uploaded image.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from dayframe.core.dedupe import find_duplicate
from dayframe.models import Settings, Task

_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}

SAMPLE_IMAGE_TASKS = [
    {"title": "Call regional head re: Indore admissions numbers", "priority": "High", "category": "Follow-up",
     "estimated_minutes": 20, "original_text": "Call RH — Indore admns nos", "group_key": "calls"},
    {"title": "Approve vendor invoice for printed material", "priority": "Medium", "category": "Finance",
     "estimated_minutes": 15, "original_text": "Approve vendor inv. (printing)"},
    {"title": "Draft faculty schedule for January batch", "priority": "High", "category": "Planning",
     "estimated_minutes": 90, "original_text": "Faculty sched — Jan batch"},
    {"title": "Check with Ravi on centre lease (word unclear)", "priority": "Medium", "category": "Operations",
     "estimated_minutes": 15, "original_text": "Ravi — lease ??", "legibility": "uncertain",
     "clarification_question": "The word after 'Ravi' is unclear — is it 'lease' or 'leave'?", "group_key": "calls"},
]


def _next_weekday(today: date, idx: int) -> date:
    delta = (idx - today.weekday()) % 7
    return today + timedelta(days=delta or 7)


def parse_phrase_date(text: str, today: date) -> tuple[date | None, str]:
    t = text.lower()
    if m := re.search(r"\b(\d{4}-\d{2}-\d{2})\b", t):
        try:
            return date.fromisoformat(m.group(1)), m.group(1)
        except ValueError:
            return None, m.group(1)
    if re.search(r"\btomorrow\b", t):
        return today + timedelta(days=1), "tomorrow"
    if re.search(r"\btoday\b|\btonight\b", t):
        return today, "today"
    if m := re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", t):
        day, mon = int(m.group(1)), _MONTHS[m.group(2)]
        year = today.year + (1 if mon < today.month else 0)
        try:
            return date(year, mon, day), m.group(0)
        except ValueError:
            return None, m.group(0)
    if m := re.search(r"\b(?:by|on|before)\s+(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)\b", t):
        day = int(m.group(1))
        y, mo = today.year, today.month
        if day < today.day:
            mo = mo % 12 + 1
            y += 1 if mo == 1 else 0
        try:
            return date(y, mo, day), m.group(0)
        except ValueError:
            return None, m.group(0)
    for i, wd in enumerate(_WEEKDAYS):
        if re.search(rf"\b{wd}\b", t):
            return _next_weekday(today, i), wd
    return None, ""


def _priority(t: str) -> str:
    t = t.lower()
    if re.search(r"\b(urgent|asap|critical|immediately|top priority)\b", t):
        return "Critical"
    if re.search(r"\b(important|priority|board|ceo|deadline)\b", t):
        return "High"
    if re.search(r"\b(sometime|when possible|low priority|eventually)\b", t):
        return "Low"
    return "Medium"


def _category(t: str) -> str:
    t = t.lower()
    rules = [("Meetings", "meeting|board|call with|discussion"), ("Review", "review|audit|check|assess"),
             ("Follow-up", "follow[- ]?up|remind|chase|call"), ("Reporting", "report|mis|dashboard"),
             ("People / HR", "hr|hiring|recruit|interview|appraisal"), ("Finance", "invoice|budget|payment|p&l"),
             ("Communication", "email|mail|message|whatsapp|letter"), ("Planning", "plan|schedule|proposal")]
    for cat, pat in rules:
        if re.search(rf"\b({pat})", t):
            return cat
    return "Other"


def _minutes(t: str, default: int) -> int:
    t = t.lower()
    if re.search(r"\b(call|email|reply|approve|remind)\b", t):
        return 20
    if re.search(r"\b(review|meeting)\b", t):
        return 60
    if re.search(r"\b(prepare|preparation|draft|proposal|report|presentation)\b", t):
        return 120
    return default


def _clean_title(seg: str) -> str:
    s = re.sub(r"^(please\s+)?(add\s+(a\s+)?task\s+(to\s+)?|i\s+need\s+to\s+|need\s+to\s+|remember\s+to\s+|todo:?\s*)", "", seg.strip(), flags=re.I)
    s = re.sub(r"\s+(by|on|before)\s+(tomorrow|today|the\s+\d+\w*|\d+\w*\s+\w+|monday|tuesday|wednesday|thursday|friday|saturday|sunday|\d{4}-\d{2}-\d{2})\b.*$", "", s, flags=re.I)
    s = re.sub(r"\s+(tomorrow|today)\b", "", s, flags=re.I)
    s = re.sub(r"\b(urgent(ly)?|asap)\b[,:]?\s*", "", s, flags=re.I).strip(" .,-")
    return s[:1].upper() + s[1:] if s else s


def _segments(text: str) -> list[str]:
    parts = re.split(r"[\n;]+|(?<=[.!?])\s+", text)
    return [p.strip(" -•*\t") for p in parts if len(p.strip(" -•*\t")) > 2]


def interpret(images, text: str, existing: list[Task], settings: Settings, today: date) -> dict:
    out: dict = {"engine": "demo", "new_tasks": [], "updates": [], "non_tasks": [], "conflicts": [],
                 "clarifications": [], "unreadable": [], "unmatched_instructions": []}
    n = 0
    if images:
        for item in SAMPLE_IMAGE_TASKS:
            n += 1
            out["new_tasks"].append({**item, "temp_id": f"N{n}", "source": "Handwritten image",
                                     "description": "Demo sample — not read from your image."})

    for seg in _segments(text):
        low = seg.lower()
        if re.match(r"^(idea|thought)\b[:\-]?", low):
            out["non_tasks"].append({"kind": "idea", "text": re.sub(r"^(idea|thought)\W*", "", seg, flags=re.I),
                                     "source": "Typed instruction"})
            continue
        if re.match(r"^(fyi|note|context|background)\b[:\-]?", low):
            out["non_tasks"].append({"kind": "context", "text": seg, "source": "Typed instruction"})
            continue

        if m := re.search(r"mark\s+(?:the\s+)?(.+?)\s+(?:as\s+)?(?:completed|complete|done)", low):
            target = find_duplicate(m.group(1), existing, threshold=0.45)
            if target:
                out["updates"].append({"task_id": target.id, "action": "complete", "original_text": seg,
                                       "reason": "You asked to mark it complete"})
            else:
                out["unmatched_instructions"].append(seg)
            continue
        if m := re.search(r"(?:move|reschedule|shift|push)\s+(?:the\s+)?(.+?)\s+(?:to|for)\s+(.+)$", low):
            target = find_duplicate(m.group(1), existing, threshold=0.45)
            new_date, phrase = parse_phrase_date(m.group(2), today)
            if target and new_date:
                out["updates"].append({"task_id": target.id, "action": "reschedule", "original_text": seg,
                                       "fields": {"planned_date": new_date.isoformat()},
                                       "reason": f"Requested: {phrase}"})
            else:
                out["unmatched_instructions"].append(seg)
            continue
        if m := re.search(r"priori[ts]i[sz]e\s+(?:the\s+)?(.+?)(?:\s+over\b.*)?$", low):
            target = find_duplicate(m.group(1), existing, threshold=0.45)
            if target:
                out["updates"].append({"task_id": target.id, "action": "reprioritise", "original_text": seg,
                                       "fields": {"priority": "Critical"}, "reason": "You asked to prioritise it"})
            else:
                out["unmatched_instructions"].append(seg)
            continue

        title = _clean_title(seg)
        if not title:
            out["unmatched_instructions"].append(seg)
            continue
        d, phrase = parse_phrase_date(seg, today)
        is_deadline = bool(re.search(r"\b(by|before|deadline|due)\b", low))
        n += 1
        out["new_tasks"].append({
            "temp_id": f"N{n}", "title": title, "priority": _priority(seg), "category": _category(seg),
            "estimated_minutes": _minutes(seg, settings.default_duration_minutes),
            "deadline": d.isoformat() if d and is_deadline else None,
            "deadline_phrase": phrase if is_deadline else "",
            "requested_date": d.isoformat() if d and not is_deadline else None,
            "requested_date_phrase": phrase if not is_deadline else "",
            "needs_followup": bool(re.search(r"follow[- ]?up|chase|pending", low)),
            "delegable": bool(re.search(r"\b(collect|compile|send|share|book|arrange)\b", low)),
            "recurring": bool(re.search(r"\bevery\b|\bweekly\b|\bdaily\b|\bmonthly\b", low)),
            "recurrence_rule": ("daily" if "daily" in low or "every day" in low else
                                "weekly" if "weekly" in low or re.search(r"every\s+(mon|tue|wed|thu|fri|sat|week)", low) else
                                "monthly" if "monthly" in low or "every month" in low else ""),
            "source": "Typed instruction", "original_text": seg,
        })

    # merge typed tasks that duplicate image tasks
    image_tasks = [t for t in out["new_tasks"] if t["source"] == "Handwritten image"]
    typed = [t for t in out["new_tasks"] if t["source"] == "Typed instruction"]
    from dayframe.core.dedupe import similarity
    for t in typed:
        for it in image_tasks:
            if similarity(t["title"], it["title"]) >= 0.6:
                it["source"] = "Handwritten + typed"
                it["original_text"] += f"\n{t['original_text']}"
                for k in ("deadline", "deadline_phrase", "requested_date", "requested_date_phrase"):
                    it[k] = it.get(k) or t.get(k)
                it["merged_from"] = [t["temp_id"]]
                out["new_tasks"].remove(t)
                break

    bits = []
    if out["new_tasks"]:
        bits.append(f"{len(out['new_tasks'])} new task(s)")
    if out["updates"]:
        bits.append(f"{len(out['updates'])} update(s) to existing tasks")
    if out["non_tasks"]:
        bits.append(f"{len(out['non_tasks'])} note(s)")
    out["summary"] = "Demo engine found " + (", ".join(bits) if bits else "nothing actionable") + "."
    return out
