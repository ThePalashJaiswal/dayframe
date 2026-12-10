"""End-to-end UI tests with Streamlit's AppTest, plus image and live-API path tests."""
import io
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


def test_live_claude_path_parses_tool_output(monkeypatch):
    """Mocks the Anthropic client to verify request construction and response handling."""
    captured = {}

    class FakeMessages:
        def create(self, **kw):
            captured.update(kw)
            block = SimpleNamespace(type="tool_use", input={"summary": "ok", "new_tasks": [
                {"temp_id": "N1", "title": "Call HR", "priority": "High", "source": "Handwritten image",
                 "original_text": "call HR", "estimated_minutes": 20}], "updates": [], "non_tasks": []})
            return SimpleNamespace(content=[block], stop_reason="tool_use")

    import anthropic
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kw: SimpleNamespace(messages=FakeMessages()))
    p = prepare("notes.png", _png())
    out = engine.interpret([p], "also call HR", [], Settings(model="claude-test"), MONDAY)
    assert out["new_tasks"][0]["title"] == "Call HR" and out["engine"] == "claude-test"
    content = captured["messages"][0]["content"]
    assert content[1]["type"] == "image" and captured["tool_choice"]["name"] == "submit_interpretation"


def test_live_claude_failure_is_not_success(monkeypatch):
    class FakeMessages:
        def create(self, **kw):
            return SimpleNamespace(content=[SimpleNamespace(type="text", text="sorry")], stop_reason="end_turn")

    import anthropic
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kw: SimpleNamespace(messages=FakeMessages()))
    with pytest.raises(engine.AIError):
        engine.interpret([], "something", [], Settings(), MONDAY)
