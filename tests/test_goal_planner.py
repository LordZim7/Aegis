"""Phase 5 Planning Engine: goals break into tasks, progress tracks
from conversation, blockers replan, everything persists."""

import pytest

from aegis.core.goal_planner import (
    GoalPlanner,
    parse_blocked_statement,
    parse_done_statement,
    parse_plan_request,
)
from aegis.interface.engine import AegisEngine

from test_chat_session import make_session
from test_curiosity import FakeConfig


class PlanningProvider:
    """Scripted planner-role provider."""

    def __init__(self, breakdown=None, replan=None):
        self.breakdown = breakdown
        self.replan = replan

    def _chat(self, prompt, role="default"):
        if "blocked" in prompt.lower() and self.replan:
            return self.replan

        if self.breakdown:
            return self.breakdown

        raise RuntimeError("nothing scripted")


# -- parsing ----------------------------------------------------------------


def test_plan_request_parsing():
    assert parse_plan_request(
        "help me plan learning piano"
    ) == "learning piano"
    assert parse_plan_request(
        "make a plan for the garden shed"
    ) == "the garden shed"
    assert parse_plan_request("how are you?") is None


def test_done_and_blocked_parsing():
    assert parse_done_statement(
        "I've finished the first practice session"
    ) == "the first practice session"
    assert parse_blocked_statement(
        "I'm stuck on buying a piano"
    ) == "buying a piano"


# -- goal lifecycle ------------------------------------------------------------


def test_create_goal_with_llm_breakdown(store):
    provider = PlanningProvider(
        breakdown="Buy a keyboard\nLearn basic chords\n"
        "Practice 20 minutes daily"
    )
    planner = GoalPlanner(store, FakeConfig(), provider=provider)

    goal = planner.create_goal("learn piano")

    assert goal["status"] == "active"
    assert len(goal["tasks"]) == 3
    assert goal["tasks"][0]["description"] == "Buy a keyboard"


def test_bad_breakdown_falls_back(store):
    provider = PlanningProvider(breakdown="x")  # one 1-char task
    planner = GoalPlanner(store, FakeConfig(), provider=provider)

    goal = planner.create_goal("learn piano")

    assert len(goal["tasks"]) == 3  # mechanical fallback
    assert "learn piano" in goal["tasks"][0]["description"]


def test_no_provider_falls_back(store):
    planner = GoalPlanner(store, FakeConfig())

    goal = planner.create_goal("learn piano")

    assert len(goal["tasks"]) >= 2


def test_progress_and_completion(store):
    provider = PlanningProvider(breakdown="Step one\nStep two")
    planner = GoalPlanner(store, FakeConfig(), provider=provider)
    goal = planner.create_goal("small goal")

    outcome = planner.complete_task(goal["tasks"][0], goal)
    assert outcome == "progressed"

    goal = planner.get_goal(goal["id"])
    outcome = planner.complete_task(goal["tasks"][1], goal)
    assert outcome == "completed"

    assert planner.get_goal(goal["id"])["status"] == "completed"
    assert planner.active_goals() == []


def test_match_task_by_overlap(store):
    provider = PlanningProvider(
        breakdown="Buy a digital keyboard\nLearn basic chords"
    )
    planner = GoalPlanner(store, FakeConfig(), provider=provider)
    planner.create_goal("learn piano")

    match = planner.match_task("I finished buying the digital keyboard")

    assert match is not None
    task, goal = match
    assert "keyboard" in task["description"].lower()


def test_replan_blocked(store):
    provider = PlanningProvider(
        breakdown="Buy a piano\nPractice daily",
        replan="Rent a keyboard from the music shop instead",
    )
    planner = GoalPlanner(store, FakeConfig(), provider=provider)
    goal = planner.create_goal("learn piano")

    planner.block_task(goal["tasks"][0], "pianos are too expensive")
    added = planner.replan_blocked(planner.get_goal(goal["id"]))

    assert added == ["Rent a keyboard from the music shop instead"]

    refreshed = planner.get_goal(goal["id"])
    assert len(refreshed["tasks"]) == 3
    assert refreshed["tasks"][0]["status"] == "blocked"  # kept


# -- conversational flow ---------------------------------------------------------


@pytest.fixture
def engine(tmp_path):
    return AegisEngine(make_session(tmp_path, provider_name="spy"))


def test_help_me_plan_creates_goal(engine):
    result = engine.send("help me plan learning the piano")

    text = " ".join(t for k, t in result.events if k == "notice")
    assert "Goal: learning the piano" in text

    goals = engine.session.goal_planner.active_goals()
    assert len(goals) == 1


def test_finished_statement_marks_task(engine):
    engine.send("help me plan learning the piano")

    goal = engine.session.goal_planner.active_goals()[0]
    first_task = goal["tasks"][0]["description"]

    result = engine.send(f"I finished {first_task}")

    context = engine.session.provider.last_context
    assert any(
        "Marked task done" in action
        for action in context.memory_actions
    )

    refreshed = engine.session.goal_planner.get_goal(goal["id"])
    assert refreshed["tasks"][0]["status"] == "done"


def test_goals_in_reply_context(engine):
    engine.send("help me plan learning the piano")
    engine.send("hello there")

    context = engine.session.provider.last_context
    assert context.active_goals
    assert context.active_goals[0]["title"] == "learning the piano"
    assert context.active_goals[0]["next"] is not None


def test_goals_command(engine):
    engine.send("/goal learn woodworking")
    result = engine.send("/goals")

    text = " ".join(t for k, t in result.events if k == "notice")
    assert "learn woodworking" in text
    assert "[ ]" in text
