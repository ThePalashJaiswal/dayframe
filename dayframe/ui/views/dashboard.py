from datetime import date, timedelta

import streamlit as st

from dayframe.models import PRIORITY_RANK
from dayframe.ui import components as ui
from dayframe.ui import state


def _sort(tasks):
    return sorted(tasks, key=lambda t: (PRIORITY_RANK.get(t.priority, 2), t.deadline or date.max, t.id))


def render() -> None:
    repo = state.repo()
    today = state.today()
    tasks = repo.list_tasks()
    active = [t for t in tasks if t.is_active]
    completed = [t for t in tasks if t.status == "Completed"]
    overdue = [t for t in active if t.deadline and t.deadline < today]
    week_end = today + timedelta(days=7)
    upcoming_deadlines = [t for t in active if t.deadline and today <= t.deadline <= week_end]
    todays = [t for t in active if t.planned_date == today]
    slipped = [t for t in active if t.planned_date and t.planned_date < today and t not in overdue]
    upcoming = sorted([t for t in active if t.planned_date and today < t.planned_date <= week_end],
                      key=lambda t: (t.planned_date, PRIORITY_RANK.get(t.priority, 2)))

    ui.page_header(today.strftime("%A, %d %B %Y"),
                   f"{len(todays)} task(s) planned today · "
                   f"{sum(t.estimated_minutes for t in todays) // 60}h {sum(t.estimated_minutes for t in todays) % 60:02d}m of work")
    ui.stat_strip([
        ("Active", len(active), False),
        ("Pending", len([t for t in active if t.status == "Pending"]), False),
        ("Completed", len(completed), False),
        ("Overdue", len(overdue), bool(overdue)),
        ("Deadlines in 7 days", len(upcoming_deadlines), False),
    ])

    if not tasks:
        st.info("No tasks yet. Go to **Plan My Work** to upload notes or type instructions — "
                "or load sample data from **Settings** to explore.")
        return

    tab_today, tab_up, tab_over = st.tabs([f"Today · {len(todays)}", f"Upcoming · {len(upcoming)}",
                                           f"Overdue · {len(overdue)}"])
    with tab_today:
        ui.task_list(_sort(todays), today, "today", "Nothing planned for today.")
        if slipped:
            ui.section(f"Carried over · planned earlier, not done ({len(slipped)})")
            ui.task_list(_sort(slipped), today, "slipped")
            st.caption("Re-plan from **Daily Agenda** to give these new dates.")
    with tab_up:
        last = None
        for t in upcoming:
            if t.planned_date != last:
                ui.section(t.planned_date.strftime("%A %d %b"))
                last = t.planned_date
            ui.task_row(t, today, "up")
        if not upcoming:
            ui.task_list([], today, "up", "Nothing planned for the next 7 days.")
    with tab_over:
        ui.task_list(sorted(overdue, key=lambda t: t.deadline), today, "over", "No overdue tasks.")

    attention = [t for t in active if t.needs_clarification]
    unplanned = [t for t in active if not t.planned_date]
    inbox = repo.inbox()
    if attention or unplanned or inbox:
        ui.section("Needs your attention")
        c1, c2 = st.columns(2)
        with c1:
            if attention:
                st.markdown(f"**{len(attention)} task(s) need clarification**")
                for t in attention[:6]:
                    st.markdown(f"<div class='df-note'>T-{t.id} {ui.esc(t.title)}<br>"
                                f"<span class='df-muted'>{ui.esc(t.clarification_note)}</span></div>",
                                unsafe_allow_html=True)
            if unplanned:
                st.markdown(f"**{len(unplanned)} task(s) have no planned date** — re-plan from Daily Agenda.")
        with c2:
            if inbox:
                st.markdown(f"**Notes, ideas & reminders ({len(inbox)})**")
                for item in inbox[:6]:
                    cc1, cc2 = st.columns([0.85, 0.15])
                    cc1.markdown(f"<div class='df-note'><span class='df-badge'>{ui.esc(item['kind'])}</span> "
                                 f"{ui.esc(item['text'])}</div>", unsafe_allow_html=True)
                    if cc2.button("✕", key=f"arch-{item['id']}", help="Dismiss"):
                        repo.archive_inbox(item["id"])
                        st.rerun()
