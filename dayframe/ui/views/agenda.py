from datetime import timedelta

import streamlit as st

from dayframe import export
from dayframe.core.dates import working_days_between
from dayframe.core.scheduler import day_timeline, schedule
from dayframe.ui import components as ui
from dayframe.ui import state
from dayframe.ui.views.plan import horizon_picker


def render() -> None:
    repo = state.repo()
    s = state.settings()
    today = state.today()
    ui.page_header("Daily Agenda", "Your execution plan, day by day. Re-plan any time — you confirm every change.")
    start, end = horizon_picker("agenda")
    tasks = repo.list_tasks()
    active = [t for t in tasks if t.is_active]
    cap = s.usable_minutes_per_day

    c1, c2, c3 = st.columns([0.34, 0.33, 0.33])
    full = c1.toggle("Re-plan all flexible tasks", value=False,
                     help="Off: only unscheduled and slipped tasks are placed.")
    if c2.button("Propose re-plan", use_container_width=True):
        st.session_state["agenda_sched"] = schedule(tasks, s, start, end, full_replan=full)
    pick_day = c3.selectbox("Printable day", working_days_between(start, end, s.working_days) or [today],
                            format_func=lambda d: d.strftime("%a %d %b"))
    st.download_button("Download printable agenda", export.printable_day(pick_day, tasks, s),
                       file_name=f"dayframe-agenda-{pick_day.isoformat()}.html", mime="text/html")

    if sched := st.session_state.get("agenda_sched"):
        with st.container(border=True):
            ui.schedule_preview(sched, {t.id: t for t in tasks}, today)
            b1, b2 = st.columns(2)
            if b1.button("Discard proposal"):
                st.session_state.pop("agenda_sched")
                st.rerun()
            if b2.button("Confirm re-plan", type="primary", use_container_width=True):
                n = ui.apply_schedule(sched, {t.id: t for t in tasks})
                repo.record_plan_run("replan", start, end, {"placed": {k: str(v) for k, v in sched.assignments.items()}})
                st.session_state.pop("agenda_sched")
                st.toast(f"{n} task(s) updated")
                st.rerun()

    slipped = [t for t in active if t.planned_date and t.planned_date < start]
    if slipped:
        st.warning(f"{len(slipped)} task(s) were planned before {start:%d %b} and are not done. "
                   "Use **Propose re-plan** to give them new dates.")

    d = start
    while d <= end:
        day_tasks = [t for t in active if t.planned_date == d]
        working = d.weekday() in s.working_days
        if not working and not day_tasks:
            d += timedelta(days=1)
            continue
        total = sum(t.estimated_minutes for t in day_tasks)
        pct = min(100, int(total / cap * 100)) if cap else 0
        label = "Today · " if d == today else ""
        note = "" if working else " · non-working day"
        st.markdown(
            f"<div class='df-day'><span class='d'>{label}{d:%A %d %b}</span>"
            f"<span class='c'>{ui.duration(total)} of {ui.duration(cap)}{note}</span></div>"
            f"<div class='df-bar{' over' if total > cap else ''}'><div style='width:{pct}%'></div></div>",
            unsafe_allow_html=True)
        if not day_tasks:
            st.markdown("<div class='df-empty'>Open — buffer for unexpected work.</div>", unsafe_allow_html=True)
        for slot in day_timeline(day_tasks, d, s.work_start, s.work_end):
            t = slot.task
            dl = f" · due {t.deadline:%d %b}" if t.deadline else ""
            c1, c2 = st.columns([0.9, 0.1], vertical_alignment="center")
            c1.markdown(
                f"<div class='df-slot{' over' if slot.overflow else ''}'><span class='time'>{slot.start:%H:%M}–{slot.end:%H:%M}</span>"
                f"<span><span class='df-id'>T-{t.id}</span>{ui.esc(t.title)}"
                f"{'<div class=df-flag>' + ui.esc(t.schedule_flag) + '</div>' if t.schedule_flag else ''}</span>"
                f"<span>{ui.pill(t.priority)}<span class='df-muted'>{dl}</span></span></div>",
                unsafe_allow_html=True)
            if c2.button("✓", key=f"ag-done-{t.id}", help="Mark complete"):
                repo.complete(t.id)
                st.rerun()
        d += timedelta(days=1)

    unscheduled = [t for t in active if not t.planned_date]
    if unscheduled:
        ui.section(f"Not yet scheduled · {len(unscheduled)}")
        ui.task_list(unscheduled, today, "unsch")
    ui.section("Export")
    st.download_button("Agenda as CSV", export.agenda_csv(tasks, start, end, s),
                       file_name=f"dayframe-agenda-{start.isoformat()}-to-{end.isoformat()}.csv", mime="text/csv")
