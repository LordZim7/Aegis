"""M5 + M4: required-input validation and the clarifying ask.

A proposed tool call missing required inputs is guaranteed to fail, so
Aegis asks one clarifying question instead of dispatching it. Weak-tier
models get the same treatment for every step of a proposed plan; strong
tiers keep their latitude.
"""

from aegis.interface.chat import ChatSession
from aegis.tools.builtin.files import (
    ReplaceTextTool,
    WriteFileTool,
)
from aegis.tools.plan import AgentAction, ToolPlan
from aegis.tools.planner import ToolPlanner
from aegis.tools.registry import build_default_registry

from test_chat_session import make_session


# -- Tool.missing_inputs ------------------------------------------------


def test_write_file_missing_everything():
    assert WriteFileTool().missing_inputs("") == ["path", "content"]


def test_write_file_missing_content():
    assert WriteFileTool().missing_inputs("notes.txt ::") == ["content"]
    assert WriteFileTool().missing_inputs("notes.txt") == ["content"]


def test_write_file_missing_path():
    assert WriteFileTool().missing_inputs(":: hello") == ["path"]


def test_write_file_complete():
    assert WriteFileTool().missing_inputs("notes.txt :: hi") == []


def test_write_file_mapping_validation():
    tool = WriteFileTool()

    assert tool.missing_inputs({"path": "notes.txt"}) == ["content"]
    assert tool.missing_inputs(
        {"path": "notes.txt", "content": "hi"}
    ) == []


def test_replace_text_requires_path_and_old_text():
    tool = ReplaceTextTool()

    assert tool.missing_inputs("") == ["path", "old_text"]
    assert tool.missing_inputs("a.txt :: old => new") == []
    # Empty new_text is a legitimate deletion, so it never blocks.
    assert tool.missing_inputs("a.txt :: old =>") == []


def test_read_file_empty_argument_flags_required():
    planner = ToolPlanner(build_default_registry())

    assert planner.validate("read_file", "") == ["path"]
    assert planner.validate("read_file", "sample.txt") == []


def test_unknown_tool_validates_clean():
    planner = ToolPlanner(build_default_registry())

    assert planner.validate("no_such_tool", "") == []


# -- the clarifying ask (chat integration) --------------------------------


def test_doomed_write_action_asks_instead_of_failing(tmp_path, capsys):
    session = make_session(tmp_path, provider_name="spy")
    session.provider.scripted_action = AgentAction(
        action="tool", tool="write_file", argument="", allow_write=True
    )
    chat = ChatSession(session)

    chat.handle("make me a file please, you have my permission")

    output = capsys.readouterr().out
    assert "what should the file be called" in output
    assert "Tool: write_file" not in output


def test_complete_write_action_dispatches(tmp_path, capsys):
    session = make_session(tmp_path, provider_name="spy")
    session.provider.scripted_action = AgentAction(
        action="tool",
        tool="write_file",
        argument="notes.txt :: remember the milk",
        allow_write=True,
    )
    chat = ChatSession(session)

    chat.handle("make me a file please, you have my permission")

    output = capsys.readouterr().out
    assert "Tool: write_file" in output
    assert (tmp_path / "notes.txt").exists()


def test_weak_tier_plan_with_doomed_step_asks(tmp_path, capsys):
    session = make_session(tmp_path, provider_name="spy")
    # No model_tiers block -> tier defaults to weak.
    session.provider.scripted_action = AgentAction(
        action="plan",
        plan=ToolPlan(
            name="doomed",
            steps=[
                {
                    "tool": "write_file",
                    "argument": "",
                    "allow_write": True,
                }
            ],
        ),
    )
    chat = ChatSession(session)

    chat.handle("sort out that file for me, you have my permission")

    output = capsys.readouterr().out
    assert "what should the file be called" in output
    assert "Tool: write_file" not in output
    assert session.pending_plan is None


def test_strong_tier_plan_keeps_latitude(tmp_path, capsys):
    session = make_session(tmp_path, provider_name="spy")
    session.config.data["model_tiers"] = {"spy": "strong"}
    session.provider.scripted_action = AgentAction(
        action="plan",
        plan=ToolPlan(
            name="doomed",
            steps=[
                {
                    "tool": "write_file",
                    "argument": "",
                    "allow_write": True,
                }
            ],
        ),
    )
    chat = ChatSession(session)

    chat.handle("sort out that file for me, you have my permission")

    output = capsys.readouterr().out
    # Unchanged behaviour: the mutating plan waits for /run_plan.
    assert "has not run yet" in output
    assert session.pending_plan is not None
