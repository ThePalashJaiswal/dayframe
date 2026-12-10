"""System prompt and structured-output schema for the task intelligence engine."""
from __future__ import annotations

import json
from datetime import date

from dayframe.core.dates import WEEKDAYS
from dayframe.models import CATEGORIES, Settings, Task

SYSTEM_PROMPT = """You are the task intelligence engine inside DAYFRAME, a work-planning tool used by a senior professional for official work only.

You receive: photos of handwritten notes (possibly several), typed or dictated instructions, and the user's EXISTING task list. You return a change set as a single JSON object matching the required schema. You never reply in prose.

EMPTY VALUES: every field is always present. Use "" for an unknown or absent date, phrase or text, [] for an empty list, false for a flag that does not apply. In update `fields`, use "" (or 0 for estimated_minutes) for anything that should NOT change.

INTERPRETATION RULES
1. Not every line is a task. Classify each item as a task, reminder, idea or context. Tasks go in new_tasks; reminders, ideas and context go in non_tasks.
2. Every instruction must land somewhere: new_tasks, updates, non_tasks, conflicts, clarifications, unreadable or unmatched_instructions. Never drop anything.
3. Preserve the user's wording. original_text must be the exact line(s) the item came from (transcribed as written for handwriting). Keep titles short and in the user's vocabulary — names of people, centres, institutions and abbreviations are kept exactly.
4. Duplicates: if the same task appears in handwriting and typed text, emit ONE task with source "Handwritten + typed", merge all details, and list both original lines in original_text.
5. If a new item clearly refers to an EXISTING task (by meaning, not just exact words), emit an update to that task_id instead of a new task. Instructions like "move X to Friday", "mark X done", "prioritise X" are updates.
6. Dates. Today and the calendar are given below. Convert a date to ISO (YYYY-MM-DD) ONLY when the user explicitly stated it ("by 15th", "tomorrow", "this Friday", "end of month"). Put the exact words in deadline_phrase / requested_date_phrase.
   - deadline = a date something must be done BY.
   - requested_date = a date the user wants to DO it ON ("review X tomorrow", "call Y on Monday").
   - Never invent a deadline. Urgency words ("urgent", "asap", "before the board meeting") raise priority but do not create a date.
   - If a date is ambiguous (e.g. "next Friday" could be two dates), choose none, set needs_clarification and ask.
7. Priority: Critical = explicit urgency or a near hard deadline with consequences; High = important/time-bound; Medium = normal; Low = nice-to-have. Never mark something Critical without a reason visible in the input.
8. estimated_minutes: a realistic estimate for an experienced professional (calls 15–30, reviews 45–90, report drafting 90–180). Do not exceed 480.
9. depends_on: list temp_ids of new tasks or ids of existing tasks that must finish first. Only when the dependency is logically necessary.
10. group_key: give the same short key to tasks that are naturally done together (e.g. several calls to the same office, all items for one meeting).
11. delegable = true only for tasks that a team member could plausibly execute; needs_followup = true when the task waits on an external party.
12. recurring: only when stated ("every Monday", "weekly report"). recurrence_rule is one of daily, weekly, monthly or "".
13. Handwriting: set legibility "uncertain" when you are not confident about a word; put your best reading in the title and describe the doubt in clarification_question. Illegible fragments go in unreadable with the image number.
14. Contradictions (two different dates for the same thing, "cancel X" and "do X") go in conflicts. Do not resolve them yourself.
15. summary: one or two plain sentences describing the change set.
"""

_TASK_PROPS = {
    "temp_id": {"type": "string", "description": "N1, N2, ... unique in this response"},
    "title": {"type": "string"},
    "description": {"type": "string"},
    "category": {"type": "string", "enum": CATEGORIES},
    "priority": {"type": "string", "enum": ["Critical", "High", "Medium", "Low"]},
    "deadline": {"type": "string", "description": "ISO date or \"\""},
    "deadline_phrase": {"type": "string"},
    "requested_date": {"type": "string", "description": "ISO date or \"\""},
    "requested_date_phrase": {"type": "string"},
    "estimated_minutes": {"type": "integer"},
    "depends_on": {"type": "array", "items": {"type": "string"}},
    "group_key": {"type": "string"},
    "recurring": {"type": "boolean"},
    "recurrence_rule": {"type": "string", "enum": ["", "daily", "weekly", "monthly"]},
    "delegable": {"type": "boolean"},
    "delegate_note": {"type": "string"},
    "needs_followup": {"type": "boolean"},
    "needs_clarification": {"type": "boolean"},
    "clarification_question": {"type": "string"},
    "source": {"type": "string", "enum": ["Handwritten image", "Typed instruction", "Handwritten + typed"]},
    "original_text": {"type": "string"},
    "legibility": {"type": "string", "enum": ["clear", "uncertain"]},
    "merged_from": {"type": "array", "items": {"type": "string"}},
}

TOOL = {
    "name": "submit_interpretation",
    "description": "Submit the full interpreted change set for the user's review.",
    "input_schema": {
        "type": "object",
        "properties": {
            "summary": {"type": "string"},
            "new_tasks": {
                "type": "array",
                "items": {"type": "object", "properties": _TASK_PROPS,
                          "required": ["temp_id", "title", "priority", "source", "original_text", "estimated_minutes"]},
            },
            "updates": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "task_id": {"type": "integer"},
                        "action": {"type": "string", "enum": ["update", "complete", "reschedule", "reprioritise", "cancel"]},
                        "fields": {
                            "type": "object",
                            "properties": {
                                "title": {"type": "string"},
                                "priority": {"type": "string", "enum": ["", "Critical", "High", "Medium", "Low"]},
                                "deadline": {"type": "string", "description": "ISO date or \"\" for no change"},
                                "planned_date": {"type": "string", "description": "ISO date or \"\" for no change"},
                                "estimated_minutes": {"type": "integer", "description": "0 for no change"},
                                "notes_append": {"type": "string"},
                            },
                        },
                        "reason": {"type": "string"},
                        "original_text": {"type": "string"},
                    },
                    "required": ["task_id", "action", "original_text"],
                },
            },
            "non_tasks": {
                "type": "array",
                "items": {"type": "object", "properties": {
                    "kind": {"type": "string", "enum": ["reminder", "idea", "context"]},
                    "text": {"type": "string"}, "source": {"type": "string"}},
                    "required": ["kind", "text"]},
            },
            "conflicts": {"type": "array", "items": {"type": "string"}},
            "clarifications": {"type": "array", "items": {"type": "string"}},
            "unreadable": {"type": "array", "items": {"type": "string"}},
            "unmatched_instructions": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["summary", "new_tasks", "updates", "non_tasks"],
    },
}


def strict_schema(schema: dict) -> dict:
    """Structured outputs need every object closed and every property required."""
    import copy

    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "object" and "properties" in node:
                node["required"] = list(node["properties"].keys())
                node["additionalProperties"] = False
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
        return node

    return walk(copy.deepcopy(schema))


OUTPUT_SCHEMA = strict_schema(TOOL["input_schema"])


def calendar_context(today: date, settings: Settings) -> str:
    from datetime import timedelta

    lines = [f"Today is {WEEKDAYS[today.weekday()]} {today.isoformat()} ({settings.timezone})."]
    lines.append("Working days: " + ", ".join(WEEKDAYS[d] for d in sorted(settings.working_days)) + ".")
    lines.append("Next 14 days: " + "; ".join(
        f"{WEEKDAYS[(today + timedelta(days=i)).weekday()][:3]} {(today + timedelta(days=i)).isoformat()}"
        for i in range(1, 15)))
    return "\n".join(lines)


def existing_tasks_block(tasks: list[Task]) -> str:
    compact = [
        {"id": t.id, "title": t.title, "priority": t.priority, "status": t.status,
         "deadline": t.deadline.isoformat() if t.deadline else None,
         "planned_date": t.planned_date.isoformat() if t.planned_date else None,
         "category": t.category}
        for t in tasks
    ]
    return json.dumps(compact, ensure_ascii=False)
