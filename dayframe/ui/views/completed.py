import streamlit as st

from dayframe.ui import components as ui
from dayframe.ui import state


def render() -> None:
    repo = state.repo()
    today = state.today()
    ui.page_header("Completed Tasks", "A record of finished work.")
    done = sorted(repo.list_tasks(["Completed", "Cancelled"]), key=lambda t: t.completed_at or t.updated_at, reverse=True)
    if not done:
        st.markdown("<div class='df-empty'>No completed tasks yet.</div>", unsafe_allow_html=True)
    last = None
    for t in done:
        day = (t.completed_at or t.updated_at)[:10]
        if day != last:
            ui.section(day)
            last = day
        ui.task_row(t, today, "done")

    with st.expander("Recent activity (audit trail)"):
        for a in repo.recent_audit(60):
            ch = "; ".join(f"{k}: {v[0]} → {v[1]}" for k, v in a["changes"].items())
            st.markdown(f"<div class='df-muted'>{ui.esc(a['at'][:16].replace('T', ' '))} · T-{a['task_id']} · "
                        f"{ui.esc(a['actor'])} · <b>{ui.esc(a['action'])}</b> {ui.esc(ch[:160])}</div>",
                        unsafe_allow_html=True)
