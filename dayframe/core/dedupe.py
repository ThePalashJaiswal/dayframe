"""Local duplicate detection — a safety net on top of the AI's own merging."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from dayframe.models import Task

_STOP = {"the", "a", "an", "to", "for", "of", "on", "with", "and", "re", "regarding", "about", "in", "at", "my"}


def _norm(text: str) -> str:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return " ".join(w for w in words if w not in _STOP)


def similarity(a: str, b: str) -> float:
    na, nb = _norm(a), _norm(b)
    if not na or not nb:
        return 0.0
    seq = SequenceMatcher(None, na, nb).ratio()
    sa, sb = set(na.split()), set(nb.split())
    jacc = len(sa & sb) / len(sa | sb)
    return max(seq, jacc)


def find_duplicate(title: str, existing: list[Task], threshold: float = 0.78) -> Task | None:
    best, best_score = None, threshold
    for t in existing:
        if not t.is_active:
            continue
        s = similarity(title, t.title)
        if s >= best_score:
            best, best_score = t, s
    return best


def flag_duplicates(change_set, existing: list[Task]) -> None:
    """Annotates proposed tasks in-place; never drops anything."""
    seen: list[tuple[str, str]] = []
    for p in change_set.new_tasks:
        dup = find_duplicate(p.task.title, existing)
        if dup:
            p.possible_duplicate_of = dup.id
            p.warnings.append(f"Looks like existing task T-{dup.id} “{dup.title}”")
        for temp, title in seen:
            if similarity(p.task.title, title) >= 0.85:
                p.warnings.append(f"Similar to {temp} in this batch")
        seen.append((p.temp_id, p.task.title))
