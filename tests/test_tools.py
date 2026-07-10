import pytest

from aegis.core.belief_matcher import BeliefMatcher
from aegis.core.mind import Mind
from aegis.core.models import Experience
from aegis.tools.base import ToolContext
from aegis.tools.registry import build_default_registry


@pytest.fixture
def project(tmp_path):
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "todo.md").write_text(
        "line one\nline two\nline three\n", encoding="utf-8"
    )
    (tmp_path / "main.py").write_text(
        "print('hello')\n", encoding="utf-8"
    )
    return tmp_path


@pytest.fixture
def registry():
    return build_default_registry()


@pytest.fixture
def context(project):
    return ToolContext(project)


def test_registry_has_all_builtins(registry):
    names = {tool.name for tool in registry.list()}

    assert names == {
        "list_files",
        "read_file",
        "find_files",
        "search_text",
        "move_file",
        "delete_file",
        "write_file",
        "append_file",
        "replace_text",
        "project_status",
        "project_summary",
        "run_tests",
        "memory_search",
        "web_search",
    }


def test_list_files(registry, context):
    result = registry.run("list_files", context, argument=".")

    assert result.success
    assert any("main.py" in detail for detail in result.details)


def test_list_files_by_extension(registry, context):
    result = registry.run("list_files", context, argument=". .py")

    assert result.success
    assert all(detail.endswith(".py") for detail in result.details)


def test_read_file(registry, context):
    result = registry.run(
        "read_file", context, argument="notes/todo.md"
    )

    assert result.success
    assert "line one" in result.details


def test_read_file_line_limit(registry, context):
    result = registry.run(
        "read_file", context, argument="notes/todo.md --lines 1"
    )

    assert result.success
    assert result.details[0] == "line one"
    assert "truncated" in result.details[-1]


def test_read_file_unique_name_search(registry, context):
    result = registry.run("read_file", context, argument="todo.md")

    assert result.success


def test_sandbox_blocks_escape_on_read(registry, context):
    result = registry.run(
        "read_file", context, argument="../outside.txt"
    )

    assert not result.success
    assert "inside" in result.summary


def test_sandbox_blocks_escape_on_write(registry, context):
    result = registry.run(
        "write_file",
        context,
        argument="../evil.txt :: bad",
        allow_write=True,
    )

    assert not result.success
    assert "inside" in result.summary


def test_sandbox_blocks_absolute_path(registry, context, tmp_path):
    outside = tmp_path.parent / "absolute-escape.txt"

    result = registry.run(
        "write_file",
        context,
        argument=f"{outside} :: bad",
        allow_write=True,
    )

    assert not result.success


def test_write_blocked_without_permission(registry, context):
    result = registry.run(
        "write_file", context, argument="new.txt :: hello"
    )

    assert not result.success
    assert "permission" in result.summary


def test_write_with_permission(registry, context, project):
    result = registry.run(
        "write_file",
        context,
        argument="new.txt :: hello",
        allow_write=True,
    )

    assert result.success
    assert result.changed
    assert (project / "new.txt").read_text(
        encoding="utf-8"
    ) == "hello\n"


def test_malformed_write_message_is_honest(registry, context):
    """Problem 2: when permission IS granted but the argument is
    malformed (no '::'), the failure must be about the argument format —
    not echo '--allow-write', which wrongly implicates permission."""
    result = registry.run(
        "write_file", context, argument="justapath", allow_write=True
    )

    assert not result.success
    assert "--allow-write" not in result.summary
    assert "::" in result.summary


def test_blocked_message_explains_how_to_grant(registry, context):
    result = registry.run(
        "write_file", context, argument="new.txt :: hello"
    )

    assert not result.success
    assert "permission" in result.summary.lower()
    joined = result.summary + " " + " ".join(result.details)
    assert "--allow-write" in joined or "full_access" in joined


def test_write_end_to_end_from_top_level_params(project):
    """The whole Problem 2 chain: LLM emits top-level params, the planner
    encodes via the contract, the registry writes the file."""
    from aegis.tools.planner import ToolPlanner

    registry = build_default_registry()
    planner = ToolPlanner(registry)
    context = ToolContext(project)

    request = planner.sanitize_tool_request(
        {
            "tool": "write_file",
            "path": "generated.txt",
            "content": "it works",
            "allow_write": True,
        },
        user_allowed_write=True,
    )
    result = registry.run(
        "write_file",
        context,
        argument=request["argument"],
        allow_write=request["allow_write"],
    )

    assert result.success
    assert (project / "generated.txt").read_text(
        encoding="utf-8"
    ) == "it works\n"


def test_append_with_permission(registry, context, project):
    registry.run(
        "append_file",
        context,
        argument="notes/todo.md :: line four",
        allow_write=True,
    )

    content = (project / "notes" / "todo.md").read_text(
        encoding="utf-8"
    )
    assert content.endswith("line four\n")


def test_replace_text_unique(registry, context, project):
    result = registry.run(
        "replace_text",
        context,
        argument="notes/todo.md :: line two => line 2",
        allow_write=True,
    )

    assert result.success
    assert "line 2" in (project / "notes" / "todo.md").read_text(
        encoding="utf-8"
    )


def test_replace_text_ambiguous_refuses(registry, context, project):
    (project / "dup.txt").write_text("same\nsame\n", encoding="utf-8")

    result = registry.run(
        "replace_text",
        context,
        argument="dup.txt :: same => different",
        allow_write=True,
    )

    assert not result.success
    assert "ambiguous" in result.summary


def test_memory_search_uses_mind(registry, project):
    mind = Mind(BeliefMatcher())
    mind.knowledge.add_experience(
        Experience("Gavin started learning woodworking")
    )
    context = ToolContext(project, mind=mind)

    result = registry.run(
        "memory_search", context, argument="woodworking"
    )

    assert result.success
    assert any("woodworking" in detail for detail in result.details)


def test_unknown_tool_raises(registry, context):
    with pytest.raises(ValueError, match="Unknown tool"):
        registry.run("no_such_tool", context)
