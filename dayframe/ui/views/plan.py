"""Plan My Work: UPLOAD → INTERPRET → REVIEW → PLAN."""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import streamlit as st

from dayframe.ai import engine
from dayframe.core.changes import apply_change_set
from dayframe.core.dates import fmt, parse_date
from dayframe.core.dedupe import flag_duplicates
from dayframe.core.images import ImageError, prepare
from dayframe.core.normalise import ChangeSet, normalise
from dayframe.core.scheduler import schedule
from dayframe.models import CATEGORIES, PRIORITIES
from dayframe.ui import components as ui
from dayframe.ui import state

PLACEHOLDER = "Add tasks, instructions, deadlines, updates or additional context here..."
HORIZONS = {"Next 7 days": 7, "Next 15 days": 15, "Next 30 days": 30, "Custom range": 0}


def horizon_picker(key: str) -> tuple[date, date]:
    s = state.settings()
    start_default = state.agenda_start()
    labels = list(HORIZONS)
    default_label = next((k for k, v in HORIZONS.items() if v == s.default_horizon_days), "Next 7 days")
    c1, c2 = st.columns([0.4, 0.6])
    choice = c1.selectbox("Planning horizon", labels, index=labels.index(default_label), key=f"{key}-h")
    if HORIZONS[choice]:
        start = start_default
        end = start + timedelta(days=HORIZONS[choice] - 1)
        c2.markdown(f"<div class='df-muted' style='padding-top:34px'>{fmt(start)} → {fmt(end)}</div>",
                    unsafe_allow_html=True)
    else:
        rng = c2.date_input("Date range", (start_default, start_default + timedelta(days=13)),
                            min_value=state.today(), format="DD/MM/YYYY", key=f"{key}-range")
        if isinstance(rng, (tuple, list)) and len(rng) == 2:
            start, end = rng
        else:
            start = rng[0] if isinstance(rng, (tuple, list)) else rng
            end = start + timedelta(days=6)
    return start, end


def _reset(keep_message: str | None = None) -> None:
    for k in ("plan_stage", "plan_cs", "plan_images", "plan_image_warnings", "plan_sched", "plan_batch",
              "plan_apply", "plan_range"):
        st.session_state.pop(k, None)
    st.session_state["plan_ver"] = st.session_state.get("plan_ver", 0) + 1
    if keep_message:
        st.session_state["plan_flash"] = keep_message


def render() -> None:
    st.session_state.setdefault("plan_stage", "input")
    stage = st.session_state["plan_stage"]
    ui.page_header("Plan My Work", "Upload handwritten notes and add instructions. Review what DAYFRAME understood, then plan.")
    if flash := st.session_state.pop("plan_flash", None):
        st.success(flash)
    if not engine.is_live():
        st.markdown("<span class='df-badge'>Demo mode</span> <span class='df-muted'>No API key configured — a rule-based "
                    "parser handles typed text, and image uploads return labelled sample tasks.</span>",
                    unsafe_allow_html=True)
    {"input": _input_stage, "review": _review_stage, "schedule": _schedule_stage}[stage]()


# ------------------------------------------------------------------ 1. input
def _input_stage() -> None:
    v = st.session_state.get("plan_ver", 0)
    left, right = st.columns([0.45, 0.55], gap="large")
    with left:
        ui.section("Handwritten notes")
        files = st.file_uploader("Upload images of handwritten notes", type=["jpg", "jpeg", "png"],
                                 accept_multiple_files=True, key=f"uploads-{v}", label_visibility="collapsed")
        if files:
            cols = st.columns(3)
            for i, f in enumerate(files):
                cols[i % 3].image(f, caption=f.name, use_container_width=True)
            st.caption("Remove or replace an image with the ✕ next to its name above.")
    with right:
        ui.section("Instructions")
        text = st.text_area("Instructions", key=f"plan_text-{v}", placeholder=PLACEHOLDER, height=230,
                            label_visibility="collapsed")
        st.caption("Type, paste, or dictate with Wispr Flow straight into this box. "
                   "Updates to existing tasks work here too — e.g. “Move the marketing review to Friday.”")
    ui.section("Horizon")
    start, end = horizon_picker("plan")

    if st.button("Generate My Work Plan", type="primary", use_container_width=True):
        if not files and not (text or "").strip():
            st.warning("Add at least one image or some instructions first.")
            return
        prepared, warnings, raw_images = [], [], []
        for f in files or []:
            raw = f.getvalue()
            try:
                p = prepare(f.name, raw)
            except ImageError as exc:
                st.error(str(exc))
                return
            prepared.append(p)
            warnings += p.warnings
            raw_images.append((f.name, raw))
        repo = state.repo()
        settings = state.settings()
        existing = repo.active_tasks()
        with st.spinner("Reading your notes and instructions…"):
            try:
                raw = engine.interpret(prepared, text or "", existing, settings, state.today())
            except engine.AIError as exc:
                st.error(f"Interpretation failed — nothing was changed. {exc}")
                return
            except Exception as exc:  # never pretend success
                st.error(f"Unexpected error during interpretation — nothing was changed. ({exc.__class__.__name__})")
                return
        cs = normalise(raw, existing, state.today(), settings.default_duration_minutes)
        flag_duplicates(cs, existing)
        if cs.is_empty and not (cs.conflicts or cs.clarifications or cs.unreadable):
            st.warning("The engine found nothing to act on. Your input was not changed — try rephrasing.")
            return
        st.session_state.update(plan_stage="review", plan_cs=cs, plan_images=raw_images,
                                plan_image_warnings=warnings, plan_range=(start, end))
        st.rerun()


# ----------------------------------------------------------------- 2. review
def _review_stage() -> None:
    cs: ChangeSet = st.session_state["plan_cs"]
    repo = state.repo()
    existing = {t.id: t for t in repo.list_tasks()}
    st.markdown(f"<div class='df-note'><b>{ui.esc(cs.summary or 'Interpretation complete.')}</b><br>"
                f"<span class='df-muted'>Engine: {ui.esc(cs.engine)} · Nothing is saved until you apply.</span></div>",
                unsafe_allow_html=True)

    for w in st.session_state.get("plan_image_warnings", []):
        st.warning(w)
    for c in cs.conflicts:
        st.error(f"Conflict: {c}")
    for u in cs.unreadable:
        st.warning(f"Unreadable: {u}")
    for q in cs.clarifications:
        st.info(f"Question: {q}")
    if cs.unmatched_instructions:
        st.warning("Could not act on these — they will be saved to your notes so nothing is lost:\n\n"
                   + "\n".join(f"- {x}" for x in cs.unmatched_instructions))

    images = st.session_state.get("plan_images") or []
    if images:
        with st.expander(f"Original images ({len(images)}) — for checking the extraction"):
            cols = st.columns(min(3, len(images)))
            for i, (name, raw) in enumerate(images):
                cols[i % len(cols)].image(raw, caption=name, use_container_width=True)

    edited = None
    if cs.new_tasks:
        ui.section(f"New tasks · {len(cs.new_tasks)}")
        rows = []
        for p in cs.new_tasks:
            t = p.task
            flags = list(p.warnings)
            if t.needs_clarification and t.clarification_note:
                flags.append(t.clarification_note)
            rows.append({
                "Add": p.include, "Ref": p.temp_id, "Title": t.title, "Priority": t.priority,
                "Category": t.category, "Deadline": t.deadline, "Do on (requested)": t.planned_date,
                "Minutes": t.estimated_minutes, "Source": t.source,
                "Flags": " · ".join(flags), "Original text": t.original_text,
            })
        df = pd.DataFrame(rows)
        edited = st.data_editor(
            df, hide_index=True, use_container_width=True, key="review-editor",
            column_config={
                "Add": st.column_config.CheckboxColumn(width="small"),
                "Ref": st.column_config.TextColumn(disabled=True, width="small"),
                "Title": st.column_config.TextColumn(width="large", required=True),
                "Priority": st.column_config.SelectboxColumn(options=PRIORITIES, required=True),
                "Category": st.column_config.SelectboxColumn(options=sorted(set(CATEGORIES) | set(df["Category"]))),
                "Deadline": st.column_config.DateColumn(format="DD MMM YYYY",
                                                        help="Only dates you actually gave. Leave blank if none."),
                "Do on (requested)": st.column_config.DateColumn(format="DD MMM YYYY",
                                                                 help="A date you asked to do it on — the scheduler keeps it fixed."),
                "Minutes": st.column_config.NumberColumn(min_value=5, max_value=480, step=5),
                "Source": st.column_config.TextColumn(disabled=True),
                "Flags": st.column_config.TextColumn(disabled=True, width="medium"),
                "Original text": st.column_config.TextColumn(disabled=True, width="medium"),
            },
        )
        deps = [(p.temp_id, p.depends_on) for p in cs.new_tasks if p.depends_on]
        if deps:
            st.caption("Dependencies: " + "; ".join(f"{a} after {', '.join(b)}" for a, b in deps))

    if cs.updates:
        ui.section(f"Changes to existing tasks · {len(cs.updates)}")
        for i, u in enumerate(cs.updates):
            t = existing.get(u.task_id)
            if not t:
                continue
            if u.action == "complete":
                desc = "mark as <b>completed</b>"
            elif u.action == "cancel":
                desc = "mark as <b>cancelled</b>"
            else:
                bits = []
                for k, v in u.fields.items():
                    old = getattr(t, k, None) if k != "notes_append" else None
                    if k in ("deadline", "planned_date"):
                        bits.append(f"{k.replace('_', ' ')}: {fmt(old) if old else '—'} → <b>{fmt(v) if v else '—'}</b>")
                    elif k == "notes_append":
                        bits.append(f"add note: “{ui.esc(v)}”")
                    else:
                        bits.append(f"{k.replace('_', ' ')}: {ui.esc(old)} → <b>{ui.esc(v)}</b>")
                desc = "; ".join(bits) or "no field changes"
            c1, c2 = st.columns([0.06, 0.94])
            u.include = c1.checkbox("Apply", value=u.include, key=f"upd-{i}", label_visibility="collapsed")
            warn = "".join(f"<div class='df-flag'>{ui.esc(w)}</div>" for w in u.warnings)
            c2.markdown(f"<div><span class='df-id'>T-{t.id}</span><b>{ui.esc(t.title)}</b> — {desc}"
                        f"<div class='df-muted'>From: “{ui.esc(u.original_text)}”</div>{warn}</div>",
                        unsafe_allow_html=True)

    if cs.non_tasks:
        ui.section(f"Not tasks · saved to notes · {len(cs.non_tasks)}")
        for n in cs.non_tasks:
            st.markdown(f"<div class='df-note'><span class='df-badge'>{ui.esc(n['kind'])}</span> {ui.esc(n['text'])}</div>",
                        unsafe_allow_html=True)

    st.divider()
    c1, c2, c3 = st.columns([0.2, 0.4, 0.4])
    if c1.button("← Back"):
        st.session_state["plan_stage"] = "input"
        st.rerun()
    full = c2.toggle("Re-plan all flexible tasks", value=False,
                     help="Off: only new and changed tasks are placed; existing dates stay as they are.")
    if c3.button("Apply and plan →", type="primary", use_container_width=True):
        if edited is not None:
            for p, row in zip(cs.new_tasks, edited.to_dict("records")):
                p.include = bool(row["Add"])
                p.task.title = str(row["Title"] or "").strip() or p.task.title
                p.task.priority = row["Priority"] or p.task.priority
                p.task.category = row["Category"] or p.task.category
                p.task.deadline = parse_date(row["Deadline"]) if pd.notna(row["Deadline"]) else None
                req = parse_date(row["Do on (requested)"]) if pd.notna(row["Do on (requested)"]) else None
                p.task.planned_date, p.task.planned_locked = req, req is not None
                p.task.estimated_minutes = int(row["Minutes"] or p.task.estimated_minutes)
        try:
            result = apply_change_set(repo, cs)
        except Exception as exc:
            st.error(f"Could not save the changes — nothing partial is shown as done. ({exc})")
            return
        start, end = st.session_state.get("plan_range", (state.agenda_start(), state.agenda_start() + timedelta(days=6)))
        tasks = repo.list_tasks()
        sched = schedule(tasks, state.settings(), start, end, full_replan=full, affected_ids=result.affected)
        st.session_state.update(plan_stage="schedule", plan_sched=sched, plan_apply=result)
        st.rerun()


# --------------------------------------------------------------- 3. schedule
def _schedule_stage() -> None:
    result = st.session_state["plan_apply"]
    sched = st.session_state["plan_sched"]
    repo = state.repo()
    tasks = {t.id: t for t in repo.list_tasks()}
    st.success(f"Saved: {len(result.created)} new · {len(result.updated)} updated · {len(result.completed)} completed"
               + (f" · {result.inbox_saved} note(s)" if result.inbox_saved else ""))
    st.markdown("**Proposed schedule.** Review the dates below, then confirm. Fixed dates (📌) are never moved.")
    ui.schedule_preview(sched, tasks, state.today())
    st.divider()
    c1, c2 = st.columns(2)
    if c1.button("Keep tasks without scheduling"):
        _reset("Tasks saved. Dates were not changed.")
        st.rerun()
    if c2.button("Confirm schedule", type="primary", use_container_width=True):
        n = ui.apply_schedule(sched, tasks, result.batch_id)
        start, end = st.session_state.get("plan_range", (None, None))
        if start:
            repo.record_plan_run(result.batch_id, start, end, {
                "created": result.created, "updated": result.updated, "completed": result.completed,
                "placed": {k: (v.isoformat() if v else None) for k, v in sched.assignments.items()},
                "flags": sched.flags})
        _reset(f"Plan confirmed — {n} task(s) scheduled. Open Daily Agenda or Dashboard to work from it.")
        st.rerun()
