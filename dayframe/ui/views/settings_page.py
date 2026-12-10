import json
from datetime import time

import streamlit as st

from dayframe import config, export, sample_data
from dayframe.ai import engine
from dayframe.core.dates import WEEKDAYS, parse_date
from dayframe.ui import components as ui
from dayframe.ui import state

TIMEZONES = ["Asia/Kolkata", "Asia/Dubai", "Asia/Singapore", "Europe/London", "America/New_York", "UTC"]


def _t(s: str) -> time:
    h, m = (int(x) for x in s.split(":"))
    return time(h, m)


def render() -> None:
    repo = state.repo()
    s = state.settings()
    ui.page_header("Settings", "Planning rules, AI configuration and your data.")

    with st.form("settings"):
        ui.section("Working pattern")
        days = st.multiselect("Working days", list(range(7)), default=s.working_days, format_func=lambda i: WEEKDAYS[i])
        c1, c2, c3, c4 = st.columns(4)
        start = c1.time_input("Day starts", _t(s.work_start), step=900)
        end = c2.time_input("Day ends", _t(s.work_end), step=900)
        cap = c3.number_input("Task capacity (hours/day)", 1.0, 14.0, float(s.daily_capacity_hours), step=0.5,
                              help="Hours of planned task work per day — not your total office hours.")
        buf = c4.slider("Buffer for unexpected work", 0, 50, int(s.buffer_percent), step=5, format="%d%%")
        st.caption(f"Usable for planned tasks: {ui.duration(int(cap * 60 * (100 - buf) / 100))} per working day.")

        ui.section("Planning defaults")
        c5, c6, c7, c8 = st.columns(4)
        horizon = c5.selectbox("Default horizon", [7, 15, 30], index=[7, 15, 30].index(s.default_horizon_days)
                               if s.default_horizon_days in (7, 15, 30) else 0, format_func=lambda n: f"Next {n} days")
        dur = c6.number_input("Default task minutes", 5, 240, int(s.default_duration_minutes), step=5)
        tz = c7.selectbox("Time zone", TIMEZONES, index=TIMEZONES.index(s.timezone) if s.timezone in TIMEZONES else 0)
        agenda_start = c8.date_input("Agenda start date", parse_date(s.agenda_start) or state.today(),
                                     format="DD/MM/YYYY", help="Plans start from this date (or today, whichever is later).")

        ui.section("AI model")
        model = st.text_input("Claude model", s.model or config.default_model(),
                              help="Any vision-capable Claude model. Default comes from DAYFRAME_MODEL.")
        saved = st.form_submit_button("Save settings", type="primary")
    if saved:
        if not days:
            st.error("Select at least one working day.")
        elif end <= start:
            st.error("The working day must end after it starts.")
        else:
            s.working_days, s.work_start, s.work_end = sorted(days), start.strftime("%H:%M"), end.strftime("%H:%M")
            s.daily_capacity_hours, s.buffer_percent = float(cap), int(buf)
            s.default_horizon_days, s.default_duration_minutes, s.timezone = int(horizon), int(dur), tz
            s.agenda_start = agenda_start.isoformat() if agenda_start > state.today() else ""
            s.model = model.strip()
            repo.save_settings(s)
            st.success("Settings saved.")

    key_ok = bool(config.anthropic_api_key())
    st.markdown(f"<div class='df-muted'>API key: <b>{'configured' if key_ok else 'not configured'}</b> · "
                f"Engine: <b>{'Claude (live)' if engine.is_live() else 'Demo'}</b> · "
                f"Access password: <b>{'on' if config.app_password() else 'off'}</b></div>", unsafe_allow_html=True)

    ui.section("Storage")
    db = repo.db
    if db.is_persistent_backend:
        st.success(f"Connected to **{db.describe()}** — your data survives redeploys and restarts.", icon="✅")
    elif state.on_streamlit_cloud():
        st.error("**Temporary storage.** No DATABASE_URL is set, so tasks live in a local file that Streamlit "
                 "Cloud deletes on every restart or redeploy. Add DATABASE_URL in Secrets (see README).", icon="⛔")
    else:
        st.info(f"Using **{db.describe()}** on this computer. Set DATABASE_URL to use a cloud database.")

    ui.section("Backup & export")
    last = repo.get_meta("last_backup_at")
    st.caption(f"Last backup downloaded: {last[:16].replace('T', ' ') if last else 'never'}. "
               "A weekly backup is cheap insurance even with a cloud database.")

    def _mark_backup():
        from dayframe.core.dates import now_iso
        repo.set_meta("last_backup_at", now_iso(s.timezone))

    c1, c2, c3 = st.columns(3)
    stamp = state.today().isoformat()
    c1.download_button("Backup (JSON, restorable)", export.json_backup_bytes(repo.export_json()),
                       file_name=f"dayframe-backup-{stamp}.json", mime="application/json",
                       use_container_width=True, on_click=_mark_backup)
    c2.download_button("All tasks (CSV)", export.tasks_csv(repo.list_tasks()),
                       file_name=f"dayframe-tasks-{stamp}.csv", mime="text/csv", use_container_width=True)
    raw = db.sqlite_file_bytes()
    if raw is not None:
        c3.download_button("Database file (.db)", raw, file_name=f"dayframe-{stamp}.db",
                           mime="application/octet-stream", use_container_width=True)

    up = st.file_uploader("Restore from a JSON backup", type=["json"])
    if up is not None:
        st.warning("Restoring replaces every task, note and setting in the connected database with the backup's "
                   "contents. Use this to move data from an old setup into the cloud database.")
        if st.button("Restore this backup", type="primary"):
            try:
                counts = repo.import_json(json.loads(up.getvalue()))
                st.success(f"Restored {counts.get('tasks', 0)} tasks.")
            except Exception as exc:  # malformed file or DB error — transaction already rolled back
                st.error(f"Restore failed — nothing changed. {exc}")

    ui.section("Sample data & reset")
    c1, c2 = st.columns(2)
    if c1.button("Load sample data", use_container_width=True):
        n = sample_data.load(repo, state.today())
        st.success(f"Added {n} sample tasks. Plan them from Daily Agenda → Propose re-plan.")
    if c2.button("Erase all tasks…", use_container_width=True):
        st.session_state["confirm_reset"] = True
    if st.session_state.get("confirm_reset"):
        st.error("This permanently deletes all tasks, notes, history and plans. Settings are kept.")
        if st.button("Yes, erase everything", type="primary"):
            repo.reset_all()
            st.session_state.pop("confirm_reset")
            st.rerun()
