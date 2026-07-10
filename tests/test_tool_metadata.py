"""Phase 6: self-describing tools.

These lock in the contract that makes a tool plug-and-play: it declares
its inputs, outputs, side effects, and capabilities, and it owns the
encoding of its own arguments — no tool-specific code lives in the
planner or anywhere central.
"""

import pytest

from aegis.prompts import render_tools
from aegis.tools.base import CAPABILITIES, Tool, ToolParam
from aegis.tools.planner import ToolPlanner
from aegis.tools.registry import build_default_registry


@pytest.fixture
def registry():
    return build_default_registry()


@pytest.fixture
def planner(registry):
    return ToolPlanner(registry)


# -- every builtin tool is well-described --------------------------------


def test_every_tool_has_a_valid_spec(registry):
    for tool in registry.list():
        spec = tool.spec()

        assert spec["name"], "tool is missing a name"
        assert spec["description"], f"{spec['name']} has no description"

        for capability in spec["capabilities"]:
            assert capability in CAPABILITIES, (
                f"{spec['name']} declares unknown capability "
                f"'{capability}'"
            )

        for param in spec["inputs"]:
            assert param["name"]
            assert param["type"]


def test_write_capability_matches_permission(registry):
    """A tool needs write permission exactly when it can write."""
    for tool in registry.list():
        writes = "write" in tool.capabilities
        assert writes == tool.requires_write_permission, (
            f"{tool.name}: 'write' capability and "
            "requires_write_permission disagree"
        )


def test_read_only_tools_report_no_side_effects(registry):
    read_only = [
        tool
        for tool in registry.list()
        if not tool.capabilities
        or set(tool.capabilities) <= {"read", "filesystem", "memory"}
    ]

    for tool in read_only:
        assert "None" in tool.side_effects()


# -- tools own their argument encoding -----------------------------------


@pytest.mark.parametrize(
    "name,mapping,expected",
    [
        ("list_files", {"folder": "src", "extension": "py"}, "src .py"),
        (
            "list_files",
            {"path": "src", "suffix": ".md", "count": 5},
            "src .md --limit 5",
        ),
        (
            "read_file",
            {"path": "web.py", "lines": 20, "code_lines": True},
            "web.py --lines 20 --code-lines",
        ),
        ("read_file", {"file": "a.py"}, "a.py"),
        (
            "write_file",
            {"path": "notes/x.txt", "content": "hi there"},
            "notes/x.txt :: hi there",
        ),
        (
            "replace_text",
            {"file": "a.py", "find": "foo", "replace_with": "bar"},
            "a.py :: foo => bar",
        ),
        ("memory_search", {"q": "guitar"}, "guitar"),
        ("web_search", {"search": "python 3.14"}, "python 3.14"),
        ("run_tests", {}, ""),
    ],
)
def test_planner_encodes_dict_via_the_tool(
    planner, name, mapping, expected
):
    request = planner.sanitize_tool_request(
        {"tool": name, "argument": mapping, "allow_write": True},
        user_allowed_write=True,
    )

    assert request["argument"] == expected


def test_string_and_list_arguments_pass_through(planner):
    as_string = planner.sanitize_tool_request(
        {"tool": "read_file", "argument": "web.py --lines 5"}
    )
    assert as_string["argument"] == "web.py --lines 5"

    as_list = planner.sanitize_tool_request(
        {"tool": "list_files", "argument": ["src", ".py"]}
    )
    assert as_list["argument"] == "src .py"


def test_a_brand_new_tool_needs_no_central_code():
    """The whole point of Phase 6: define a tool with metadata only and
    its arguments encode correctly with zero planner changes."""

    class GreetTool(Tool):
        name = "greet"
        description = "Say hello to someone."
        capabilities = ("read",)
        inputs = (
            ToolParam("name", required=True, aliases=("person",)),
            ToolParam("loud", type="boolean", flag=True),
        )

    encoded = GreetTool().encode_arguments(
        {"person": "Gavin", "loud": True}
    )

    assert encoded == "Gavin --loud"


# -- LLM-facing rendering -------------------------------------------------


def test_render_tools_lists_inputs_and_effects(planner):
    text = render_tools(planner.available_tools())

    assert "write_file" in text
    assert "inputs:" in text
    assert "effects:" in text
    # write tools are flagged so the model knows they need permission
    assert "needs permission" in text


def test_render_tools_accepts_a_plain_string():
    # Back-compat: old callers passing a pre-rendered string are fine.
    assert render_tools("already rendered") == "already rendered"


def test_describe_is_human_readable(registry):
    text = registry.get("read_file").describe()

    assert text.startswith("read_file:")
    assert "inputs:" in text
    assert "effects:" in text
