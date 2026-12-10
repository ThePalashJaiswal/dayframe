"""DAYFRAME — entry point. Run with:  streamlit run app.py"""
import hmac

import streamlit as st

st.set_page_config(page_title="DAYFRAME", page_icon="◧", layout="wide", initial_sidebar_state="expanded")

from dayframe import config  # noqa: E402
from dayframe.ai import engine  # noqa: E402
from dayframe.db.database import DatabaseError  # noqa: E402
from dayframe.ui import state, theme  # noqa: E402

theme.inject()


def _gate() -> bool:
    """Optional password gate. Set APP_PASSWORD in Streamlit Secrets to enable."""
    pw = config.app_password()
    if not pw or st.session_state.get("authed"):
        return True
    st.markdown("<div style='max-width:360px;margin:12vh auto 0'>"
                "<div class='df-brand'>DAY<span>FRAME</span></div>"
                "<div class='df-sub'>Private workspace</div></div>", unsafe_allow_html=True)
    _, mid, _ = st.columns([1, 1, 1])
    with mid.form("login"):
        entered = st.text_input("Password", type="password")
        if st.form_submit_button("Sign in", type="primary", use_container_width=True):
            if hmac.compare_digest(entered.encode(), pw.encode()):
                st.session_state["authed"] = True
                st.rerun()
            st.error("Incorrect password.")
    return False


if _gate():
    def _db_down(exc: Exception) -> None:
        st.markdown("<div class='df-title'>Can't reach your database</div>", unsafe_allow_html=True)
        st.error(str(exc))
        st.caption("DAYFRAME will not switch to temporary storage on its own, so nothing gets split or lost. "
                   "A sleeping cloud database usually wakes within seconds.")
        if st.button("Try again", type="primary", key="db-retry"):
            st.rerun()
        st.stop()

    try:
        state.repo().db.execute("SELECT 1")  # wakes a sleeping Neon compute / re-opens a dropped connection
    except DatabaseError as exc:
        _db_down(exc)

    if not state.repo().db.is_persistent_backend and state.on_streamlit_cloud():
        st.error("Temporary storage: tasks will be deleted on the next restart. Set DATABASE_URL in Secrets.", icon="⛔")

    with st.sidebar:
        st.markdown("<div class='df-brand'>DAY<span>FRAME</span></div>"
                    "<div class='df-tagline'>Work planning, framed by day</div>", unsafe_allow_html=True)

    pages = [
        st.Page("screens/dashboard.py", title="Dashboard", icon=":material/space_dashboard:", url_path="dashboard", default=True),
        st.Page("screens/plan.py", title="Plan My Work", icon=":material/edit_note:", url_path="plan"),
        st.Page("screens/agenda.py", title="Daily Agenda", icon=":material/calendar_view_day:", url_path="agenda"),
        st.Page("screens/all_tasks.py", title="All Tasks", icon=":material/checklist:", url_path="tasks"),
        st.Page("screens/completed.py", title="Completed Tasks", icon=":material/task_alt:", url_path="completed"),
        st.Page("screens/settings_page.py", title="Settings", icon=":material/tune:", url_path="settings"),
    ]
    nav = st.navigation(pages, position="sidebar")
    with st.sidebar:
        st.markdown("<div style='height:24px'></div>", unsafe_allow_html=True)
        mode = ("Claude " + (state.settings().model or config.default_model()).removeprefix("claude-")) if engine.is_live() else "Demo mode"
        st.caption(f"{state.today():%a %d %b %Y} · {mode}")
        st.caption(("🟢 " if state.repo().db.is_persistent_backend else "⚪ ") + state.repo().db.describe())
    try:
        nav.run()
    except DatabaseError as exc:
        _db_down(exc)
