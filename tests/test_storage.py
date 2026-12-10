"""Storage guarantees: persistence across processes, reconnects, atomicity, migration, no leaks."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from dayframe.core.changes import apply_change_set
from dayframe.core.normalise import normalise
from dayframe.db.database import DatabaseError, connect
from dayframe.db.repository import Repository
from dayframe.models import Task
from tests.conftest import MONDAY, PG_URL, wipe_postgres

ROOT = Path(__file__).resolve().parents[1]
needs_pg = pytest.mark.skipif(not PG_URL, reason="set TEST_DATABASE_URL to run Postgres tests")


def test_change_set_is_atomic(repo, monkeypatch):
    repo.add_task(Task("Existing"))
    tid = repo.list_tasks()[0].id
    raw = {"new_tasks": [{"title": "A", "original_text": "a"}, {"title": "B", "original_text": "b"}],
           "updates": [{"task_id": tid, "action": "update", "fields": {"priority": "High"}, "original_text": "x"}]}
    cs = normalise(raw, repo.active_tasks(), MONDAY)
    real_update = repo.update

    def boom(task_id, changes, **kw):
        if changes.get("priority") == "High":
            raise RuntimeError("simulated failure mid-save")
        return real_update(task_id, changes, **kw)

    monkeypatch.setattr(repo, "update", boom)
    with pytest.raises(RuntimeError):
        apply_change_set(repo, cs)
    assert [t.title for t in repo.list_tasks()] == ["Existing"]  # A and B rolled back too
    assert len(repo.recent_audit()) == 1


def test_restore_keeps_ids_and_continues_numbering(repo):
    for t in ("A", "B", "C"):
        repo.add_task(Task(t))
    repo.delete(2)
    data = repo.export_json()
    repo.reset_all()
    repo.import_json(data)
    assert [t.id for t in repo.list_tasks()] == [1, 3]
    assert repo.add_task(Task("D")) == 4  # sequence moved past restored ids


def test_settings_and_meta_roundtrip(repo):
    s = repo.load_settings()
    s.daily_capacity_hours, s.working_days = 7.5, [0, 1, 2, 3, 4]
    repo.save_settings(s)
    repo.save_settings(s)  # upsert path
    assert repo.load_settings().daily_capacity_hours == 7.5
    repo.set_meta("last_backup_at", "x")
    repo.set_meta("last_backup_at", "y")
    assert repo.get_meta("last_backup_at") == "y"


def _write_then_read_in_new_process(target: str) -> list[str]:
    db = connect(target)
    r = Repository(db)
    r.add_task(Task("Survives redeploy"))
    r.complete(r.add_task(Task("Done before redeploy")))
    db.close()
    code = (
        "import sys, json; sys.path.insert(0, %r)\n"
        "from dayframe.db.database import connect\nfrom dayframe.db.repository import Repository\n"
        "r = Repository(connect(%r)); print(json.dumps([[t.title, t.status] for t in r.list_tasks()]))"
    ) % (str(ROOT), target)
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@needs_pg
def test_postgres_survives_process_restart_and_local_wipe(tmp_path):
    """The redeploy scenario: new process, empty local disk, same DATABASE_URL."""
    wipe_postgres(PG_URL)
    rows = _write_then_read_in_new_process(PG_URL)
    assert ["Survives redeploy", "Pending"] in rows and ["Done before redeploy", "Completed"] in rows
    assert not list(tmp_path.iterdir())  # nothing was written locally


@needs_pg
def test_reconnects_after_server_drops_connection():
    """Neon closes idle connections when it scales to zero; the app must recover transparently."""
    import psycopg
    wipe_postgres(PG_URL)
    r = Repository(connect(PG_URL))
    r.add_task(Task("Before drop"))
    pid = r.db._conn.info.backend_pid
    with psycopg.connect(PG_URL, autocommit=True) as admin:
        admin.execute("SELECT pg_terminate_backend(%s)", (pid,))
    assert [t.title for t in r.list_tasks()] == ["Before drop"]  # read retried on a fresh connection
    pid2 = r.db._conn.info.backend_pid
    with psycopg.connect(PG_URL, autocommit=True) as admin:
        admin.execute("SELECT pg_terminate_backend(%s)", (pid2,))
    r.add_task(Task("After drop"))  # write: liveness probe reconnects before the transaction
    assert len(r.list_tasks()) == 2


def test_unreachable_database_fails_loudly_without_fallback(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    bad = "postgresql://pj:hunter2@127.0.0.1:1/nodb?connect_timeout=1"
    with pytest.raises(DatabaseError) as exc:
        connect(bad)
    assert "hunter2" not in str(exc.value)  # credentials never shown
    assert not list(tmp_path.rglob("*.db"))  # no silent local fallback


@needs_pg
def test_migration_script_sqlite_to_postgres(tmp_path):
    src = tmp_path / "old.db"
    old = Repository(connect(str(src)))
    a = old.add_task(Task("Old task A", priority="High"))
    b = old.add_task(Task("Old task B", dependencies=[a]))
    old.complete(a)
    old.add_inbox("idea", "Keep this idea")
    s = old.load_settings()
    s.buffer_percent = 35
    old.save_settings(s)
    old.db.close()

    wipe_postgres(PG_URL)
    run = lambda *extra: subprocess.run(  # noqa: E731
        [sys.executable, str(ROOT / "scripts" / "migrate.py"), "--from", str(src), "--to", PG_URL, *extra],
        capture_output=True, text=True, timeout=60)
    first = run()
    assert first.returncode == 0, first.stderr
    assert "verified" in first.stdout

    dest = Repository(connect(PG_URL))
    tasks = {t.id: t for t in dest.list_tasks()}
    assert tasks[a].status == "Completed" and tasks[b].dependencies == [a]
    assert dest.load_settings().buffer_percent == 35
    assert dest.inbox()[0]["text"] == "Keep this idea"
    assert len(dest.audit_for(a)) == 2
    assert dest.add_task(Task("New after migration")) == max(tasks) + 1

    second = run()  # target now has data: must refuse
    assert second.returncode != 0 and "--replace" in (second.stderr + second.stdout)
