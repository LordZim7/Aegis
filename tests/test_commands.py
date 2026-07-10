import json

import pytest

from aegis.config import Config
from aegis.interface.chat import ChatSession
from aegis.interface.commands import CommandHandler

from test_chat_session import make_session


@pytest.fixture
def session(tmp_path):
    return make_session(tmp_path)


@pytest.fixture
def commands(session):
    return CommandHandler(session, ChatSession(session))


def test_non_command_falls_through(commands):
    assert commands.handle("hello aegis") is False


def test_quit(commands):
    assert commands.handle("/quit") == "quit"
    assert commands.handle("exit") == "quit"


def test_unknown_command_handled(commands, capsys):
    assert commands.handle("/bogus") is True
    assert "Unknown command" in capsys.readouterr().out


def test_help_lists_commands(commands, capsys):
    commands.handle("/help")

    output = capsys.readouterr().out
    for name in ["/beliefs", "/reflect", "/tool", "/provider"]:
        assert name in output


def test_mode_change_persists(session, commands, capsys):
    commands.handle("/mode full_access")

    assert session.access_mode == "full_access"

    reloaded = Config.load(
        session.config.path, project_root=session.config.project_root
    )
    assert reloaded.access_mode == "full_access"


def test_invalid_mode_rejected(session, commands, capsys):
    commands.handle("/mode superuser")

    assert session.access_mode == "safe"
    assert "Unknown mode" in capsys.readouterr().out


def test_model_change_persists(session, commands, capsys):
    commands.handle("/model new-model")

    reloaded = Config.load(
        session.config.path, project_root=session.config.project_root
    )
    assert (
        reloaded.model_for("default", provider="mock") == "new-model"
    )


def test_provider_switch_failure_rolls_back(
    session, commands, capsys
):
    commands.handle("/provider nonexistent")

    assert session.config.provider_name == "mock"
    assert "Unknown provider" in capsys.readouterr().out


def test_tool_command_runs(commands, capsys):
    commands.handle("/tool list_files .")

    output = capsys.readouterr().out
    assert "Tool: list_files" in output
    assert "sample.txt" in output


def test_write_tool_command_blocked_without_flag(commands, capsys):
    commands.handle("/tool write_file out.txt :: hi")

    assert "permission" in capsys.readouterr().out


def test_plan_then_run_plan(session, commands, capsys):
    commands.handle("/plan check the project health")

    assert session.pending_plan is not None
    output = capsys.readouterr().out
    assert "has not run yet" in output

    commands.handle("/run_plan")

    assert session.pending_plan is None
    assert "Plan Summary" in capsys.readouterr().out


def test_reflect_daily_command(session, commands, capsys):
    commands.handle("/reflect daily")

    output = capsys.readouterr().out
    assert "Reflection Report" in output
    assert "Evidence processed" in output
    assert "Identity changed" in output
    assert session.store.last_reflection_run("daily") is not None
