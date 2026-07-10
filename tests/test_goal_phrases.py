"""Baseline-session fixes (2026-07-10 chat log):

- "set this as a goal" actually creates a goal (from conversation
  context) instead of the model claiming it did.
- "I'm starting a project called X" never triggers an inspection of
  the Aegis codebase.
- Conversation-meta observations never become candidates.
"""

from aegis.core.belief_filter import is_transient
from aegis.core.goal_planner import parse_goal_request
from aegis.interface.chat import ChatSession
from aegis.tools.plan import AgentAction, ToolPlan

from test_chat_session import make_session


# -- goal phrase parsing ---------------------------------------------------


def test_parse_explicit_goal_title():
    assert parse_goal_request(
        "set cutting admin time as a goal"
    ) == "cutting admin time"
    assert parse_goal_request(
        "add a goal to learn the guitar solo"
    ) == "learn the guitar solo"


def test_parse_context_goal_returns_empty():
    assert parse_goal_request(
        "yea set this as a goal for this project please"
    ) == ""
    assert parse_goal_request(
        "remember this as something to come back on"
    ) == ""


def test_parse_non_goal_returns_none():
    assert parse_goal_request("my goal is to get fit") is None
    assert parse_goal_request("how are you today?") is None


# -- the log scenario: goal created from conversation context ---------------


def test_set_this_as_a_goal_creates_a_goal(tmp_path, capsys):
    session = make_session(tmp_path)
    chat = ChatSession(session)

    chat.handle(
        "so i want to build something that enables someone in "
        "construction work to calculate costs quickly"
    )
    capsys.readouterr()

    chat.handle("yea set this as a goal for this project please")

    output = capsys.readouterr().out
    goals = session.goal_planner.active_goals()

    assert len(goals) == 1
    assert "i want to build something" in goals[0]["title"]
    assert "Goal:" in output


def test_goal_with_no_context_asks(tmp_path, capsys):
    session = make_session(tmp_path)
    chat = ChatSession(session)

    chat.handle("set this as a goal")

    output = capsys.readouterr().out
    assert "what should it be" in output
    assert session.goal_planner.active_goals() == []


# -- project tools stay out of the user's own projects -----------------------


def test_users_own_project_never_triggers_codebase_tools(
    tmp_path, capsys
):
    session = make_session(tmp_path, provider_name="spy")
    session.provider.scripted_action = AgentAction(
        action="tool", tool="project_summary", argument=""
    )
    chat = ChatSession(session)

    chat.handle(
        "i was thinking of starting a project called Builders Book "
        "to help people in the trades"
    )

    output = capsys.readouterr().out
    assert "Tool: project_summary" not in output


def test_project_plan_also_gated(tmp_path, capsys):
    session = make_session(tmp_path, provider_name="spy")
    session.provider.scripted_action = AgentAction(
        action="plan",
        plan=ToolPlan(
            name="inspect",
            steps=[
                {
                    "tool": "project_summary",
                    "argument": "",
                    "allow_write": False,
                }
            ],
        ),
    )
    chat = ChatSession(session)

    chat.handle("lets map out the initial blueprint for this tool")

    output = capsys.readouterr().out
    assert "Tool: project_summary" not in output


def test_explicit_codebase_question_still_works(tmp_path, capsys):
    session = make_session(tmp_path, provider_name="spy")
    session.provider.scripted_action = AgentAction(
        action="tool", tool="project_status", argument=""
    )
    chat = ChatSession(session)

    chat.handle("whats the project status of your codebase?")

    output = capsys.readouterr().out
    assert "Tool: project_status" in output


# -- conversation-meta titles are transient ---------------------------------


def test_meta_conversation_titles_filtered():
    for title in (
        "The speaker is initiating a conversation",
        "User agrees with the prior statement",
        "Positive reception of a proposal",
        "User checking on system status",
        "User is seeking assistance",
        "Permission Granted",
        "User has no immediate experience to share",
        "User is excited for upcoming sports event",
    ):
        assert is_transient(title), title


def test_real_knowledge_titles_survive():
    for title in (
        "Gavin's Children",
        "Keeps tropical fish",
        "Enjoys playing chess",
        "Interest in developing business solutions for tradespeople",
        "Supports the English national team",
    ):
        assert not is_transient(title), title
