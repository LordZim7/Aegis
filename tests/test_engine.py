import pytest

from aegis.interface.engine import AegisEngine

from test_chat_session import make_session


@pytest.fixture
def engine(tmp_path):
    return AegisEngine(make_session(tmp_path, provider_name="spy"))


def test_send_returns_reply_event(engine):
    result = engine.send("hello there")

    kinds = [kind for kind, _ in result.events]
    assert "reply" in kinds
    assert not result.is_command
    assert not result.quit


def test_send_does_not_print(engine, capsys):
    engine.send("hello there")

    # The engine is headless — nothing leaks to stdout.
    assert capsys.readouterr().out == ""


def test_explicit_fact_reports_memory_and_recall(engine):
    engine.send("I'm 32 years old.")
    result = engine.send("How old am I?")

    reply_text = " ".join(result.replies)
    assert "Gavin is 32 years old." in reply_text


def test_command_is_flagged(engine):
    result = engine.send("/beliefs")

    assert result.is_command
    kinds = [kind for kind, _ in result.events]
    assert "notice" in kinds


def test_quit(engine):
    result = engine.send("/quit")

    assert result.quit


def test_tool_produces_tool_and_activity_events(engine):
    result = engine.send("list files in the project folder")

    kinds = [kind for kind, _ in result.events]
    assert "tool" in kinds
    assert "activity" in kinds
    assert any(
        "list_files" in label for label in result.activities
    )


def test_snapshot_reflects_beliefs(engine):
    engine.send("I'm 32 years old.")

    snapshot = engine.snapshot()

    titles = [belief["title"] for belief in snapshot["beliefs"]]
    assert "Gavin's Age" in titles
    assert snapshot["counts"]["beliefs"] >= 1
    assert snapshot["provider"] == "spy"


def test_providers_lists_registered(engine):
    providers = engine.providers()

    assert "openai" in providers
    assert any(name.startswith("ollama") for name in providers)


def test_startup_reflection_runs(engine):
    reports = engine.run_startup_reflection()

    kinds = [report["kind"] for report in reports]
    assert kinds == ["daily", "weekly"]
