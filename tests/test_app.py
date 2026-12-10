"""End-to-end UI tests with Streamlit's AppTest, plus image and live-API path tests."""
import io
import json
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw
from streamlit.testing.v1 import AppTest

from dayframe.ai import engine
from dayframe.core.images import ImageError, prepare
from dayframe.models import Settings
from tests.conftest import MONDAY

from pathlib import Path
APP = str(Path(__file__).resolve().parents[1] / "app.py")


from tests.conftest import PG_URL, wipe_postgres


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch, backend):
    monkeypatch.setenv("DAYFRAME_DB_PATH", str(tmp_path / "t.db"))
    if backend == "postgres":
        wipe_postgres(PG_URL)
        monkeypatch.setenv("DATABASE_URL", PG_URL)
    else:
        monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    from dayframe.ui import state
    state._connection.clear()
    yield
    state._connection.clear()


def _run(page=None):
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    if page:
        at.switch_page(page)
        at.run()
    assert not at.exception, at.exception
    return at


def _btn(at, label):
    return next(b for b in at.button if b.label == label)


def test_every_page_renders():
    at = _run()
    assert any("Active" in m.value for m in at.markdown)
    for title in ["Plan My Work", "Daily Agenda", "All Tasks", "Completed Tasks", "Settings"]:
        at = AppTest.from_file(APP, default_timeout=30)
        at.run()
        at.switch_page(_page_path(title))
        at.run()
        assert not at.exception, (title, at.exception)


def _page_path(title):
    # st.Page objects built from callables are addressed by url_path in AppTest
    return {"Plan My Work": "screens/plan.py", "Daily Agenda": "screens/agenda.py", "All Tasks": "screens/all_tasks.py",
            "Completed Tasks": "screens/completed.py", "Settings": "screens/settings_page.py"}[title]


def test_typed_plan_flow_persists_across_refresh():
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    at.switch_page("screens/plan.py")
    at.run()
    at.text_area[0].input("Prepare board note by Friday\nCall HR about hiring tomorrow\nIdea: quarterly offsite").run()
    _btn(at, "Generate My Work Plan").click().run()
    assert not at.exception, at.exception
    assert any("New tasks" in m.value for m in at.markdown)
    _btn(at, "Apply and plan →").click().run()
    assert not at.exception, at.exception
    assert any("Saved: 2 new" in s.value for s in at.success)
    _btn(at, "Confirm schedule").click().run()
    assert not at.exception, at.exception

    # brand-new session = browser refresh
    fresh = _run()
    page_text = " ".join(m.value for m in fresh.markdown)
    assert "Prepare board note" in page_text or "Call HR" in page_text
    fresh.switch_page("screens/all_tasks.py")
    fresh.run()
    all_text = " ".join(m.value for m in fresh.markdown)
    assert "Prepare board note" in all_text and "Call HR about hiring" in all_text


def test_update_existing_and_dashboard_reflects():
    at = _run("screens/settings_page.py")
    _btn(at, "Load sample data").click().run()
    at.switch_page("screens/plan.py")
    at.run()
    at.text_area[0].input("Mark the marketing review with agency as completed").run()
    _btn(at, "Generate My Work Plan").click().run()
    assert any("Changes to existing tasks" in m.value for m in at.markdown)
    _btn(at, "Apply and plan →").click().run()
    _btn(at, "Keep tasks without scheduling").click().run()
    fresh = _run("screens/completed.py")
    assert "Marketing review with agency" in " ".join(m.value for m in fresh.markdown)


def test_agenda_replan_confirm():
    at = _run("screens/settings_page.py")
    _btn(at, "Load sample data").click().run()
    at.switch_page("screens/agenda.py")
    at.run()
    _btn(at, "Propose re-plan").click().run()
    assert not at.exception
    _btn(at, "Confirm re-plan").click().run()
    assert not at.exception
    assert any("T-" in m.value and "–" in m.value for m in at.markdown)  # timeline slots rendered


def test_empty_input_is_rejected():
    at = _run("screens/plan.py")
    _btn(at, "Generate My Work Plan").click().run()
    assert any("Add at least one image" in w.value for w in at.warning)


def test_password_gate(monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "s3cret")
    at = _run()
    assert any("Private workspace" in m.value for m in at.markdown)
    at.text_input[0].input("wrong")
    at.button[0].click().run()
    assert at.error
    at.text_input[0].input("s3cret")
    at.button[0].click().run()
    assert any("Active" in m.value for m in at.markdown)


# --------------------------------------------------------------- images
def _png(w=900, h=700) -> bytes:
    img = Image.new("RGB", (w, h), "white")
    ImageDraw.Draw(img).text((40, 40), "1. call HR\n2. board deck", fill="black")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_image_upload_validation_and_extraction():
    p = prepare("notes.png", _png())
    assert p.media_type == "image/jpeg" and p.width <= 1568
    with pytest.raises(ImageError):
        prepare("notes.gif", _png())
    with pytest.raises(ImageError):
        prepare("fake.png", b"not an image")
    small = prepare("tiny.png", _png(200, 150))
    assert any("low resolution" in w for w in small.warnings)
    raw = engine.interpret([p], "", [], Settings(), MONDAY)
    assert raw["new_tasks"] and raw["new_tasks"][0]["source"] == "Handwritten image"


def _bad_request(msg):
    import anthropic
    err = anthropic.BadRequestError.__new__(anthropic.BadRequestError)  # SDK-agnostic: skip HTTP response object
    Exception.__init__(err, msg)
    err.message, err.status_code, err.body = msg, 400, None
    return err


GOOD = {"summary": "ok", "new_tasks": [{"temp_id": "N1", "title": "KK tasks - declutter", "priority": "Medium",
        "source": "Handwritten + typed", "original_text": "KK tasks - declutter", "estimated_minutes": 30,
        "deadline": "", "requested_date": ""}],
        "updates": [], "non_tasks": [], "conflicts": [], "clarifications": [], "unreadable": [],
        "unmatched_instructions": []}


class Sonnet55:
    """Mimics Claude Sonnet 5.5: rejects forced tool_choice, thinks by default, supports JSON outputs."""
    def __init__(self, json_supported=True):
        self.calls, self.json_supported = [], json_supported

    def create(self, **kw):
        self.calls.append(kw)
        if (kw.get("tool_choice") or {}).get("type") in ("tool", "any"):
            raise _bad_request('tool_choice: type "tool" and "any" are not supported for this model.')
        thinking = SimpleNamespace(type="thinking", thinking="...")
        if "output_config" in (kw.get("extra_body") or {}):
            if not self.json_supported:
                raise _bad_request("output_config: Extra inputs are not permitted")
            return SimpleNamespace(content=[thinking, SimpleNamespace(type="text", text=json.dumps(GOOD))],
                                   stop_reason="end_turn")
        return SimpleNamespace(content=[thinking, SimpleNamespace(type="tool_use", input=GOOD)], stop_reason="tool_use")


def _live(monkeypatch, fake):
    import anthropic
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kw: SimpleNamespace(messages=fake))


def test_live_json_output_path_on_sonnet_55(monkeypatch):
    fake = Sonnet55()
    _live(monkeypatch, fake)
    out = engine.interpret([prepare("notes.png", _png())], "KK Tasks - declutter", [], Settings(model="claude-sonnet-5-5"), MONDAY)
    assert out["new_tasks"][0]["title"] == "KK tasks - declutter"
    kw = fake.calls[0]
    assert len(fake.calls) == 1 and "tool_choice" not in kw
    assert kw["extra_body"]["output_config"]["format"]["type"] == "json_schema"
    assert kw["messages"][0]["content"][1]["type"] == "image"
    from dayframe.core.normalise import normalise
    cs = normalise(out, [], MONDAY)
    assert cs.new_tasks[0].task.deadline is None and cs.new_tasks[0].task.planned_date is None


def test_live_fallback_never_forces_tool_choice(monkeypatch):
    fake = Sonnet55(json_supported=False)
    _live(monkeypatch, fake)
    out = engine.interpret([], "something", [], Settings(), MONDAY)
    assert out["summary"] == "ok" and len(fake.calls) == 2
    assert fake.calls[1]["tool_choice"] == {"type": "auto"}


def test_schema_is_strict_compatible():
    from dayframe.ai.prompts import OUTPUT_SCHEMA

    def walk(n):
        if isinstance(n, dict):
            if n.get("type") == "object" and "properties" in n:
                assert n["additionalProperties"] is False and set(n["required"]) == set(n["properties"])
            assert not isinstance(n.get("type"), list)
            [walk(v) for v in n.values()]
        elif isinstance(n, list):
            [walk(v) for v in n]
    walk(OUTPUT_SCHEMA)


def test_update_blank_fields_mean_unchanged(repo):
    from dayframe.core.normalise import normalise
    from dayframe.models import Task
    tid = repo.add_task(Task("Marketing review", deadline=MONDAY))
    raw = {"new_tasks": [], "updates": [{"task_id": tid, "action": "reprioritise", "original_text": "x",
           "fields": {"title": "", "priority": "High", "deadline": "", "planned_date": "", "estimated_minutes": 0,
                      "notes_append": ""}}]}
    cs = normalise(raw, repo.active_tasks(), MONDAY)
    assert cs.updates[0].fields == {"priority": "High"}


def test_live_claude_failure_is_not_success(monkeypatch):
    class FakeMessages:
        def create(self, **kw):
            return SimpleNamespace(content=[SimpleNamespace(type="text", text="sorry, I can't")], stop_reason="end_turn")

    _live(monkeypatch, FakeMessages())
    with pytest.raises(engine.AIError):
        engine.interpret([], "something", [], Settings(), MONDAY)
