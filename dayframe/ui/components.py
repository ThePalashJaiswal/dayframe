"""Reusable UI components."""
from __future__ import annotations

import html
from datetime import date

import streamlit as st

from dayframe.core.dates import fmt, relative_label
from dayframe.core.scheduler import ScheduleResult
from dayframe.models import CATEGORIES, PRIORITIES, RECURRENCE, STATUSES, Task
from dayframe.ui import state
from dayframe.ui.theme import PRIORITY_COLOR


def esc(s) -> str:
    return html.escape("" if s is None else str(s))


def page_header(title: str, subtitle: str = "") -> None:
    st.markdown(f"<div class='df-title'>{esc(title)}</div><div class='df-sub'>{esc(subtitle)}</div>", unsafe_allow_html=True)


def section(label: str) -> None:
    st.markdown(f"<div class='df-section'>{esc(label)}</div>", unsafe_allow_html=True)


def stat_strip(items: list[tuple[str, str | int, bool]]) -> None:
    cells = "".join(
        f"<div class='df-stat{' warn' if warn else ''}'><div class='v'>{esc(v)}</div><div class='l'>{esc(l)}</div></div>"
        for l, v, warn in items
    )
    st.markdown(f"<div class='df-stats'>{cells}</div>", unsafe_allow_html=True)


def pill(priority: str) -> str:
    c = PRIORITY_COLOR.get(priority, "#888")
    return f"<span class='df-pill'><span class='df-dot' style='background:{c}'></span>{esc(priority)}</span>"


def duration(m: int) -> str:
    h, mm = divmod(int(m or 0), 60)
    return f"{h}h {mm:02d}m" if h else f"{mm}m"


def task_meta_html(t: Task, ref: date) -> str:
    parts = [pill(t.priority)]
    if t.deadline:
        overdue = t.is_active and t.deadline < ref
        style = " style='color:#B42318'" if overdue else ""
        parts.append(f"<span{style}>Due <b{style}>{esc(relative_label(t.deadline, ref))}</b></span>")
    parts.append(
        f"<span>Planned <b>{esc(relative_label(t.planned_date, ref))}</b>{' 📌' if t.planned_locked else ''}</span>"
    )
    parts.append(f"<span>{duration(t.estimated_minutes)}</span>")
    if t.status not in ("Pending",):
        parts.append(f"<span>{esc(t.status)}</span>")
    if t.category and t.category != "Other":
        parts.append(f"<span>{esc(t.category)}</span>")
    if t.dependencies:
        parts.append("<span>After " + ", ".join(f"T-{d}" for d in t.dependencies) + "</span>")
    if t.delegable:
        parts.append("<span>Delegable</span>")
    if t.needs_followup:
        parts.append("<span>External follow-up</span>")
    if t.is_recurring:
        parts.append(f"<span>Repeats {esc(t.recurrence_rule or '')}</span>")
    return "<div class='df-meta'>" + "".join(parts) + "</div>"


def task_row(t: Task, ref: date, key: str, show_actions: bool = True) -> None:
    with st.container(border=True):
        c1, c2 = st.columns([0.82, 0.18], vertical_alignment="center")
        done = t.status == "Completed"
        flag = ""
        if t.needs_clarification:
            flag += f"<div class='df-flag'>Needs clarification{': ' + esc(t.clarification_note) if t.clarification_note else ''}</div>"
        if t.schedule_flag and t.is_active:
            flag += f"<div class='df-flag'>{esc(t.schedule_flag)}</div>"
        c1.markdown(
            f"<div class='df-task-title{' done' if done else ''}'><span class='df-id'>T-{t.id}</span>{esc(t.title)}</div>"
            f"{task_meta_html(t, ref)}{flag}",
            unsafe_allow_html=True,
        )
        if show_actions:
            b1, b2 = c2.columns(2)
            if t.is_active:
                if b1.button("✓", key=f"{key}-done-{t.id}", help="Mark complete", use_container_width=True):
                    nxt = state.repo().complete(t.id)
                    st.toast(f"Completed T-{t.id}" + (f" · next occurrence T-{nxt} created" if nxt else ""))
                    st.rerun()
            else:
                if b1.button("↺", key=f"{key}-reopen-{t.id}", help="Reopen", use_container_width=True):
                    state.repo().reopen(t.id)
                    st.rerun()
            if b2.button("✎", key=f"{key}-edit-{t.id}", help="Edit", use_container_width=True):
                edit_task_dialog(t.id)


def task_list(tasks: list[Task], ref: date, key: str, empty: str = "Nothing here.") -> None:
    if not tasks:
        st.markdown(f"<div class='df-empty'>{esc(empty)}</div>", unsafe_allow_html=True)
        return
    for t in tasks:
        task_row(t, ref, key)


@st.dialog("Edit task", width="large")
def edit_task_dialog(task_id: int) -> None:
    repo = state.repo()
    t = repo.get(task_id)
    if t is None:
        st.error("This task no longer exists.")
        return
    others = [o for o in repo.list_tasks() if o.id != t.id and (o.is_active or o.id in t.dependencies)]
    with st.form(f"edit-{task_id}"):
        title = st.text_input("Title", t.title)
        description = st.text_area("Description", t.description, height=80)
        c1, c2, c3 = st.columns(3)
        priority = c1.selectbox("Priority", PRIORITIES, index=PRIORITIES.index(t.priority))
        status = c2.selectbox("Status", STATUSES, index=STATUSES.index(t.status))
        cats = CATEGORIES if t.category in CATEGORIES else [*CATEGORIES, t.category]
        category = c3.selectbox("Category", cats, index=cats.index(t.category))
        c4, c5, c6 = st.columns(3)
        has_deadline = c4.checkbox("Has a deadline", value=t.deadline is not None)
        deadline = c4.date_input("Deadline", t.deadline or state.today(), format="DD/MM/YYYY")
        has_planned = c5.checkbox("Planned date", value=t.planned_date is not None)
        planned = c5.date_input("Planned for", t.planned_date or state.today(), format="DD/MM/YYYY")
        locked = c5.checkbox("Keep this date fixed (📌)", value=t.planned_locked,
                             help="The scheduler will never move a fixed date.")
        minutes = c6.number_input("Estimated minutes", 5, 480, int(t.estimated_minutes), step=5)
        deps = st.multiselect("Depends on", [o.id for o in others], default=[d for d in t.dependencies if d in {o.id for o in others}],
                              format_func=lambda i: f"T-{i} · {next((o.title for o in others if o.id == i), '')}")
        c7, c8, c9 = st.columns(3)
        delegable = c7.checkbox("Can be delegated", t.delegable)
        followup = c8.checkbox("Needs external follow-up", t.needs_followup)
        recur = c9.selectbox("Repeats", RECURRENCE, index=RECURRENCE.index(t.recurrence_rule) if t.recurrence_rule in RECURRENCE else 0,
                             format_func=lambda r: r or "Does not repeat")
        clarified = st.checkbox("Clarification resolved", value=not t.needs_clarification) if t.needs_clarification else True
        notes = st.text_area("Notes", t.notes, height=70)
        if t.original_text:
            st.caption(f"Original source ({t.source}): “{t.original_text}”")
        save = st.form_submit_button("Save changes", type="primary")
    if save:
        if not title.strip():
            st.error("Title cannot be empty.")
            return
        changes = dict(
            title=title.strip(), description=description, priority=priority, status=status, category=category,
            deadline=deadline if has_deadline else None, planned_date=planned if has_planned else None,
            planned_locked=locked and has_planned, estimated_minutes=int(minutes), dependencies=deps,
            delegable=delegable, needs_followup=followup, recurrence_rule=recur, is_recurring=bool(recur),
            needs_clarification=not clarified, notes=notes,
        )
        if status == "Completed" and t.status != "Completed":
            changes.pop("status")
            repo.update(t.id, changes)
            repo.complete(t.id)
        else:
            if status != "Completed":
                changes["completed_at"] = ""
            repo.update(t.id, changes)
        st.rerun()

    with st.expander("History"):
        for a in repo.audit_for(t.id):
            ch = "; ".join(f"{k}: {v[0]} → {v[1]}" for k, v in a["changes"].items())
            st.markdown(f"<div class='df-muted'>{esc(a['at'][:16].replace('T', ' '))} · {esc(a['actor'])} · "
                        f"<b>{esc(a['action'])}</b> {esc(ch)}</div>", unsafe_allow_html=True)
    if st.button("Delete task", key=f"del-{t.id}"):
        st.session_state[f"confirm-del-{t.id}"] = True
    if st.session_state.get(f"confirm-del-{t.id}"):
        st.warning("Delete permanently? This is recorded in the audit log.")
        if st.button("Yes, delete", type="primary", key=f"del-yes-{t.id}"):
            repo.delete(t.id)
            st.session_state.pop(f"confirm-del-{t.id}", None)
            st.rerun()


def schedule_preview(result: ScheduleResult, tasks: dict[int, Task], ref: date) -> None:
    """Show a proposed schedule: day loads, moves, and flags."""
    for w in result.warnings:
        st.warning(w)
    changes = result.changes_against(tasks)
    cap = result.capacity
    section(f"Workload · {duration(cap)} usable per day after buffer")
    cols = st.columns(min(7, max(1, len(result.days))))
    for i, d in enumerate(result.days[:14]):
        m = result.load.get(d, 0)
        pct = min(100, int(m / cap * 100)) if cap else 0
        with cols[i % len(cols)]:
            st.markdown(
                f"<div class='df-muted'>{d:%a %d}</div><div class='df-bar{' over' if m > cap else ''}'>"
                f"<div style='width:{pct}%'></div></div><div class='df-muted'>{duration(m)}</div>",
                unsafe_allow_html=True)
    section(f"Proposed placements · {len(changes)} change(s)")
    if not changes:
        st.markdown("<div class='df-empty'>No date changes needed.</div>", unsafe_allow_html=True)
    for t, old, new in changes:
        flag = result.flags.get(t.id, "")
        st.markdown(
            f"<div class='df-slot'><span class='time'>T-{t.id}</span><span>{esc(t.title)}"
            f"{'<div class=df-flag>' + esc(flag) + '</div>' if flag else ''}</span>"
            f"<span class='df-muted'>{esc(fmt(old) if old else 'unscheduled')} → <b>{esc(fmt(new) if new else 'not placed')}</b></span></div>",
            unsafe_allow_html=True)
    other_flags = {k: v for k, v in result.flags.items() if k not in {t.id for t, _, _ in changes}}
    if other_flags:
        section("Flags on tasks that were not moved")
        for tid, f in other_flags.items():
            if tid in tasks:
                st.markdown(f"<div class='df-note'><b>T-{tid}</b> {esc(tasks[tid].title)} — {esc(f)}</div>",
                            unsafe_allow_html=True)


def apply_schedule(result: ScheduleResult, tasks: dict[int, Task], batch_id: str = "") -> int:
    repo = state.repo()
    with repo.db.transaction():
        return _apply_schedule(repo, result, tasks, batch_id)


def _apply_schedule(repo, result: ScheduleResult, tasks: dict[int, Task], batch_id: str) -> int:
    n = 0
    for tid, new in result.assignments.items():
        t = tasks.get(tid)
        flag = result.flags.get(tid, "")
        changes = {"schedule_flag": flag}
        if t and t.planned_date != new:
            changes["planned_date"] = new
        action = "rescheduled" if "planned_date" in changes else "flagged"
        if repo.update(tid, changes, actor="scheduler", batch_id=batch_id, action=action):
            n += 1
    for tid, flag in result.flags.items():
        if tid not in result.assignments and tid in tasks:
            repo.update(tid, {"schedule_flag": flag}, actor="scheduler", batch_id=batch_id)
    return n
