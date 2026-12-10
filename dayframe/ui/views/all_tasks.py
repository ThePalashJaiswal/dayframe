from datetime import date

import streamlit as st

from dayframe import export
from dayframe.models import CATEGORIES, PRIORITIES, PRIORITY_RANK, STATUSES, Task
from dayframe.ui import components as ui
from dayframe.ui import state

SORTS = {
    "Planned date": lambda t: (t.planned_date or date.max, PRIORITY_RANK[t.priority]),
    "Deadline": lambda t: (t.deadline or date.max, PRIORITY_RANK[t.priority]),
    "Priority": lambda t: (PRIORITY_RANK[t.priority], t.deadline or date.max),
    "Newest first": lambda t: -t.id,
    "Longest first": lambda t: -t.estimated_minutes,
}


def render() -> None:
    repo = state.repo()
    today = state.today()
    s = state.settings()
    ui.page_header("All Tasks", "The complete task repository.")

    with st.expander("Add a task manually"):
        with st.form("add-task", clear_on_submit=True):
            title = st.text_input("Title")
            c1, c2, c3, c4 = st.columns(4)
            priority = c1.selectbox("Priority", PRIORITIES, index=2)
            category = c2.selectbox("Category", CATEGORIES, index=len(CATEGORIES) - 1)
            minutes = c3.number_input("Minutes", 5, 480, s.default_duration_minutes, step=5)
            has_dl = c4.checkbox("Has deadline")
            deadline = c4.date_input("Deadline", today, format="DD/MM/YYYY", label_visibility="collapsed")
            desc = st.text_area("Description", height=70)
            if st.form_submit_button("Add task", type="primary"):
                if title.strip():
                    tid = repo.add_task(Task(title=title.strip(), priority=priority, category=category,
                                             estimated_minutes=int(minutes), description=desc, source="Manual",
                                             deadline=deadline if has_dl else None))
                    st.toast(f"Added T-{tid}. It will be placed at the next re-plan.")
                else:
                    st.warning("A title is required.")

    tasks = repo.list_tasks()
    c1, c2, c3, c4, c5 = st.columns([0.26, 0.2, 0.18, 0.18, 0.18])
    q = c1.text_input("Search", placeholder="Search title, notes, source text…")
    statuses = c2.multiselect("Status", STATUSES, default=["Pending", "In progress"])
    prios = c3.multiselect("Priority", PRIORITIES)
    cats = c4.multiselect("Category", sorted({t.category for t in tasks}))
    sort = c5.selectbox("Sort by", list(SORTS))

    def match(t: Task) -> bool:
        if statuses and t.status not in statuses:
            return False
        if prios and t.priority not in prios:
            return False
        if cats and t.category not in cats:
            return False
        if q:
            hay = " ".join([t.title, t.description, t.notes, t.original_text]).lower()
            return q.lower() in hay
        return True

    shown = sorted(filter(match, tasks), key=SORTS[sort])
    st.markdown(f"<div class='df-muted'>{len(shown)} of {len(tasks)} tasks</div>", unsafe_allow_html=True)
    view = st.segmented_control("View", ["Cards", "Table"], default="Cards", label_visibility="collapsed")
    if view == "Table":
        df = export.tasks_frame(shown)
        st.dataframe(df[["id", "title", "priority", "status", "category", "deadline", "planned_date",
                         "estimated_minutes", "dependencies", "source"]], hide_index=True, use_container_width=True)
    else:
        ui.task_list(shown, today, "all", "No tasks match these filters.")

    ui.section("Export")
    st.download_button("Tasks as CSV (filtered)", export.tasks_csv(shown), file_name="dayframe-tasks.csv", mime="text/csv")
