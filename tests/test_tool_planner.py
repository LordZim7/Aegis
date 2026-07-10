import pytest

from aegis.tools.plan import ToolPlan
from aegis.tools.planner import ToolPlanner
from aegis.tools.registry import build_default_registry


@pytest.fixture
def planner():
    return ToolPlanner(build_default_registry())


def test_available_tools_shape(planner):
    tools = planner.available_tools()

    assert all(
        {"name", "description", "requires_write_permission"}
        <= set(tool)
        for tool in tools
    )


def test_unknown_tools_dropped_from_plan(planner):
    plan = ToolPlan(
        name="mixed",
        steps=[
            {"tool": "list_files", "argument": "."},
            {"tool": "made_up_tool", "argument": "x"},
        ],
    )

    sanitized = planner.sanitize_plan(plan)

    assert [step["tool"] for step in sanitized.steps] == ["list_files"]


def test_unknown_single_request_returns_none(planner):
    assert (
        planner.sanitize_tool_request({"tool": "made_up"}) is None
    )


def test_read_only_tool_never_gets_write(planner):
    request = planner.sanitize_tool_request(
        {"tool": "list_files", "argument": ".", "allow_write": True},
        user_allowed_write=True,
    )

    assert request["allow_write"] is False


def test_write_tool_needs_both_llm_and_user(planner):
    base = {
        "tool": "write_file",
        "argument": "a.txt :: hi",
        "allow_write": True,
    }

    granted = planner.sanitize_tool_request(
        dict(base), user_allowed_write=True
    )
    denied = planner.sanitize_tool_request(
        dict(base), user_allowed_write=False
    )
    not_requested = planner.sanitize_tool_request(
        dict(base, allow_write=False), user_allowed_write=True
    )

    assert granted["allow_write"] is True
    assert denied["allow_write"] is False
    assert not_requested["allow_write"] is False


def test_dict_argument_list_files(planner):
    request = planner.sanitize_tool_request(
        {
            "tool": "list_files",
            "argument": {"folder": "src", "extension": ".py"},
        }
    )

    assert request["argument"] == "src .py"


def test_dict_argument_replace_text(planner):
    request = planner.sanitize_tool_request(
        {
            "tool": "replace_text",
            "argument": {
                "path": "a.txt",
                "old": "foo",
                "new": "bar",
            },
        }
    )

    assert request["argument"] == "a.txt :: foo => bar"


def test_dict_argument_generic_path_content(planner):
    request = planner.sanitize_tool_request(
        {
            "tool": "write_file",
            "argument": {"path": "a.txt", "content": "hello"},
        }
    )

    assert request["argument"] == "a.txt :: hello"


def test_top_level_params_are_encoded(planner):
    """Problem 2: the LLM often emits tool params at the top level of a
    step instead of nesting them under 'argument'. The planner must still
    encode them via the tool's own contract, or the write is doomed with
    an empty argument."""
    request = planner.sanitize_tool_request(
        {
            "tool": "write_file",
            "path": "notes.txt",
            "content": "hello there",
            "allow_write": True,
        },
        user_allowed_write=True,
    )

    assert request["argument"] == "notes.txt :: hello there"
    assert request["allow_write"] is True


def test_top_level_params_in_plan_step(planner):
    plan = ToolPlan(
        name="Folder Access Plan",
        steps=[
            {
                "tool": "append_file",
                "path": "prototypes.txt",
                "content": "idea one",
                "allow_write": True,
            }
        ],
    )

    sanitized = planner.sanitize_plan(plan, user_allowed_write=True)

    assert sanitized.steps[0]["argument"] == (
        "prototypes.txt :: idea one"
    )
