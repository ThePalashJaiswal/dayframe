from datetime import timedelta

from dayframe.ai import demo
from dayframe.core.changes import apply_change_set
from dayframe.core.dedupe import flag_duplicates
from dayframe.core.normalise import normalise
from dayframe.core.scheduler import day_timeline, schedule
from dayframe.models import Task
from tests.conftest import MONDAY

D = lambda n: MONDAY + timedelta(days=n)  # noqa: E731


# ---------------------------------------------------------------- repository
def test_crud_and_audit(repo):
    tid = repo.add_task(Task("Draft report", deadline=D(3)))
    repo.update(tid, {"priority": "High", "deadline": D(4)})
    t = repo.get(tid)
    assert t.priority == "High" and t.deadline == D(4)
    actions = [a["action"] for a in repo.audit_for(tid)]
    assert actions == ["updated", "created"]
    assert repo.update(tid, {"priority": "High"}) == {}  # no-op is not audited


def test_recurring_completion_spawns_next(repo):
    tid = repo.add_task(Task("Weekly MIS", is_recurring=True, recurrence_rule="weekly", planned_date=D(0)))
    nxt = repo.complete(tid)
    assert repo.get(tid).status == "Completed"
    assert repo.get(nxt).planned_date == D(7) and repo.get(nxt).status == "Pending"


def test_backup_roundtrip(repo):
    repo.add_task(Task("A"))
    repo.add_inbox("idea", "Something")
    data = repo.export_json()
    repo.reset_all()
    assert repo.list_tasks() == []
    repo.import_json(data)
    assert [t.title for t in repo.list_tasks()] == ["A"] and len(repo.inbox()) == 1


def test_delete_cleans_dependencies(repo):
    a = repo.add_task(Task("A"))
    b = repo.add_task(Task("B", dependencies=[a]))
    repo.delete(a)
    assert repo.get(b).dependencies == []


# ----------------------------------------------------------------- scheduler
def _tasks(repo, *tasks):
    for t in tasks:
        repo.add_task(t)
    return repo.list_tasks()


def test_never_skips_locked_and_respects_sunday(repo, settings):
    tasks = _tasks(repo, Task("Fixed", planned_date=D(2), planned_locked=True, estimated_minutes=60),
                   Task("Sunday fixed", planned_date=D(6), planned_locked=True))
    res = schedule(tasks, settings, D(0), D(6))
    assert tasks[0].id not in res.assignments  # locked tasks are never moved
    assert res.load[D(2)] == 60
    assert D(6) not in res.days  # Sunday is non-working by default
    assert "non-working" in res.flags[tasks[1].id]


def test_deadline_and_dependency_order(repo, settings):
    tasks = _tasks(repo, Task("Collect numbers", priority="High", estimated_minutes=120),
                   Task("Board deck", priority="Critical", estimated_minutes=150, deadline=D(3)))
    repo.update(tasks[1].id, {"dependencies": [tasks[0].id]})
    tasks = repo.list_tasks()
    res = schedule(tasks, settings, D(0), D(6))
    a, b = res.assignments[tasks[0].id], res.assignments[tasks[1].id]
    assert a <= b <= D(3)
    assert b > a  # 120 + 150 exceeds a 180-minute day, so the deck moves to the next day


def test_no_overload_and_spreading(repo, settings):
    tasks = _tasks(repo, *[Task(f"Medium {i}", priority="Medium", estimated_minutes=60) for i in range(9)])
    res = schedule(tasks, settings, D(0), D(6))
    assert max(res.load.values()) <= settings.usable_minutes_per_day
    assert len({d for d in res.assignments.values()}) >= 3  # not everything on day one


def test_unfit_task_is_flagged_not_dropped(repo, settings):
    tasks = _tasks(repo, *[Task(f"Low {i}", priority="Low", estimated_minutes=170) for i in range(4)])
    res = schedule(tasks, settings, D(0), D(1))  # two working days only
    assert len(res.unscheduled) == 2
    assert all("Does not fit" in res.flags[i] for i in res.unscheduled)


def test_incremental_keeps_existing_dates(repo, settings):
    tasks = _tasks(repo, Task("Existing", planned_date=D(1), estimated_minutes=60), Task("New"))
    res = schedule(tasks, settings, D(0), D(6))
    assert tasks[0].id not in res.assignments and tasks[1].id in res.assignments
    full = schedule(tasks, settings, D(0), D(6), full_replan=True)
    assert tasks[0].id in full.assignments


def test_overdue_flag(repo, settings):
    tasks = _tasks(repo, Task("Late", deadline=D(-2)))
    res = schedule(tasks, settings, D(0), D(6))
    assert res.assignments[tasks[0].id] == D(0) and "Overdue" in res.flags[tasks[0].id]


def test_timeline_flags_after_hours(settings):
    ts = [Task("A", id=1, estimated_minutes=300), Task("B", id=2, estimated_minutes=300)]
    slots = day_timeline(ts, D(0), "10:00", "19:00")
    assert slots[0].start.hour == 10 and not slots[0].overflow and slots[1].overflow


# ----------------------------------------------- interpretation (demo engine)
def test_normalise_rejects_invalid_dates_and_unknown_ids(repo):
    raw = {"new_tasks": [{"title": "X", "deadline": "2026-02-31", "original_text": "x by 31 Feb"}],
           "updates": [{"task_id": 999, "action": "complete", "original_text": "mark ghost done"}]}
    cs = normalise(raw, [], MONDAY)
    assert cs.new_tasks[0].task.deadline is None and cs.new_tasks[0].task.needs_clarification
    assert cs.updates == [] and cs.unmatched_instructions == ["mark ghost done"]


def test_typed_and_image_combined_and_merged(repo, settings):
    text = "Call regional head about Indore admissions numbers by Friday\nIdea: monthly town hall\nUrgent: prepare board note"
    raw = demo.interpret([object()], text, [], settings, MONDAY)
    cs = normalise(raw, [], MONDAY)
    sources = {p.task.source for p in cs.new_tasks}
    assert "Handwritten + typed" in sources  # duplicate merged, not doubled
    assert any(n["kind"] == "idea" for n in cs.non_tasks)
    merged = next(p for p in cs.new_tasks if p.task.source == "Handwritten + typed")
    assert merged.task.deadline == D(4)
    assert next(p for p in cs.new_tasks if "board" in p.task.title.lower()).task.priority == "Critical"
    assert any(p.legibility == "uncertain" and p.task.needs_clarification for p in cs.new_tasks)


def test_updates_against_existing(repo, settings):
    repo.add_task(Task("Marketing review", planned_date=D(1)))
    repo.add_task(Task("University proposal"))
    repo.add_task(Task("Board meeting preparation"))
    existing = repo.active_tasks()
    text = ("Move the marketing review to Friday. Mark the university proposal as completed. "
            "Prioritise the board meeting preparation over all non-urgent tasks. "
            "Add a follow-up with HR regarding the pending hiring.")
    cs = normalise(demo.interpret([], text, existing, settings, MONDAY), existing, MONDAY)
    flag_duplicates(cs, existing)
    actions = {u.action for u in cs.updates}
    assert actions == {"reschedule", "complete", "reprioritise"}
    assert len(cs.new_tasks) == 1 and "HR" in cs.new_tasks[0].task.title
    res = apply_change_set(repo, cs)
    by_title = {t.title: t for t in repo.list_tasks()}
    assert by_title["Marketing review"].planned_date == D(4) and by_title["Marketing review"].planned_locked
    assert by_title["University proposal"].status == "Completed"
    assert by_title["Board meeting preparation"].priority == "Critical"
    assert len(repo.list_tasks()) == 4 and res.created


def test_duplicate_flagged_not_dropped(repo):
    repo.add_task(Task("Review Lucknow centre performance"))
    existing = repo.active_tasks()
    cs = normalise({"new_tasks": [{"title": "Review the Lucknow centre's performance", "original_text": "x"}]},
                   existing, MONDAY)
    flag_duplicates(cs, existing)
    assert cs.new_tasks[0].possible_duplicate_of == existing[0].id and cs.new_tasks[0].include


def test_unmatched_instruction_saved_to_inbox(repo, settings):
    cs = normalise(demo.interpret([], "Move the nonexistent thing to Friday", [], settings, MONDAY), [], MONDAY)
    apply_change_set(repo, cs)
    assert any("Unprocessed" in i["text"] for i in repo.inbox())
