import pytest

from aegis.config import Config
from aegis.interface import workspace as ws
from aegis.tools.base import ToolContext

from test_chat_session import make_session


# -- ToolContext: two roots, relocatable workspace -----------------------

def test_workspace_defaults_to_project_root(tmp_path):
    context = ToolContext(tmp_path)

    assert context.workspace_root == tmp_path.resolve()
    assert context.project_root == tmp_path.resolve()


def test_set_workspace_relocates_file_resolution(tmp_path):
    project = tmp_path / "aegis"
    project.mkdir()
    elsewhere = tmp_path / "documents"
    elsewhere.mkdir()

    context = ToolContext(project)
    context.set_workspace(elsewhere)

    resolved = context.resolve_path("notes.txt")
    assert resolved == (elsewhere / "notes.txt").resolve()
    # project root is unchanged — project/testing tools still use it.
    assert context.project_root == project.resolve()


def test_resolve_path_refuses_escape(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    context = ToolContext(tmp_path, workspace_root=workspace)

    with pytest.raises(ValueError, match="inside the active workspace"):
        context.resolve_path("../outside.txt")


# -- grant guardrails ----------------------------------------------------

def test_validate_accepts_a_normal_folder(tmp_path):
    folder = tmp_path / "projects"
    folder.mkdir()

    assert ws.validate(folder) == folder.resolve()


def test_validate_rejects_missing_folder(tmp_path):
    with pytest.raises(ws.WorkspaceError):
        ws.validate(tmp_path / "does-not-exist")


def test_validate_rejects_drive_or_filesystem_root(tmp_path):
    from pathlib import Path

    root = Path(tmp_path.anchor)  # C:\ on Windows, / on POSIX

    with pytest.raises(ws.WorkspaceError):
        ws.validate(root)


def test_validate_rejects_home_itself():
    from pathlib import Path

    with pytest.raises(ws.WorkspaceError):
        ws.validate(Path.home())


def test_resolve_request_named_folder():
    from pathlib import Path

    resolved = ws.resolve_request("documents")

    assert resolved == (Path.home() / "Documents").resolve()


def test_resolve_request_literal_path(tmp_path):
    resolved = ws.resolve_request(str(tmp_path))

    assert resolved == tmp_path.resolve()


# -- config persistence --------------------------------------------------

def test_config_workspace_defaults_to_project_root(tmp_path):
    config = Config({}, path=None, project_root=tmp_path)

    assert config.workspace_root == tmp_path


def test_config_set_workspace_persists_and_grants(tmp_path):
    config = Config({}, path=None, project_root=tmp_path)
    target = tmp_path / "docs"

    config.set_workspace(target)

    assert config.workspace_root == target
    assert str(target) in config.granted_roots


# -- end to end via a session -------------------------------------------

def test_session_switches_workspace_and_writes_there(tmp_path):
    session = make_session(tmp_path)
    session.set_access_mode("full_access")

    documents = tmp_path / "documents"
    documents.mkdir()
    session.set_workspace(documents)

    result = session.tools.run(
        "write_file",
        session.tool_context,
        argument="ideas.txt :: buy milk",
        allow_write=True,
    )

    assert result.success
    assert (documents / "ideas.txt").read_text(
        encoding="utf-8"
    ).strip() == "buy milk"


def test_startup_falls_back_when_saved_workspace_is_gone(tmp_path):
    session = make_session(tmp_path)
    gone = tmp_path / "removed"
    gone.mkdir()
    session.set_workspace(gone)
    gone.rmdir()  # folder disappears between sessions

    restarted = make_session(tmp_path)

    # Startup must not wedge; it falls back to the project root.
    assert (
        restarted.tool_context.workspace_root
        == restarted.tool_context.project_root
    )
