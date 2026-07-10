"""B3: move/rename and trash-not-delete.

Destructive file ops are sandboxed, never overwrite, and always go
through the B2 confirmation gate in conversation. Deletes land in
.aegis_trash so nothing important is ever truly gone.
"""

import pytest

from aegis.interface.chat import ChatSession
from aegis.tools.base import ToolContext
from aegis.tools.builtin.files import (
    DeleteFileTool,
    FindFilesTool,
    MoveFileTool,
)
from aegis.tools.router import NaturalToolRouter

from test_chat_session import make_session


@pytest.fixture
def workspace(tmp_path):
    (tmp_path / "notes.txt").write_text("keep me\n", encoding="utf-8")
    (tmp_path / "old.txt").write_text("bye\n", encoding="utf-8")
    return ToolContext(tmp_path)


# -- move_file ---------------------------------------------------------------


def test_move_renames_the_file(workspace, tmp_path):
    result = MoveFileTool().run(workspace, "notes.txt :: final.txt")

    assert result.success and result.changed
    assert not (tmp_path / "notes.txt").exists()
    assert (tmp_path / "final.txt").read_text(
        encoding="utf-8"
    ) == "keep me\n"


def test_move_creates_destination_folders(workspace, tmp_path):
    result = MoveFileTool().run(
        workspace, "notes.txt :: archive/2026/notes.txt"
    )

    assert result.success
    assert (tmp_path / "archive" / "2026" / "notes.txt").exists()


def test_move_never_overwrites(workspace, tmp_path):
    result = MoveFileTool().run(workspace, "notes.txt :: old.txt")

    assert not result.success
    assert "won't overwrite" in result.summary
    assert (tmp_path / "notes.txt").exists()


def test_move_stays_in_sandbox(workspace):
    result = MoveFileTool().run(workspace, "notes.txt :: ../escape.txt")

    assert not result.success


def test_move_missing_inputs():
    tool = MoveFileTool()

    assert tool.missing_inputs("") == ["source", "destination"]
    assert tool.missing_inputs("a.txt ::") == ["destination"]
    assert tool.missing_inputs("a.txt :: b.txt") == []


# -- delete_file -------------------------------------------------------------


def test_delete_moves_to_trash(workspace, tmp_path):
    result = DeleteFileTool().run(workspace, "old.txt")

    assert result.success and result.changed
    assert not (tmp_path / "old.txt").exists()
    assert (tmp_path / ".aegis_trash" / "old.txt").read_text(
        encoding="utf-8"
    ) == "bye\n"
    assert "recoverable" in result.summary or "move it back" in (
        result.summary
    )


def test_delete_collision_gets_a_new_name(workspace, tmp_path):
    DeleteFileTool().run(workspace, "old.txt")
    (tmp_path / "old.txt").write_text("second\n", encoding="utf-8")

    result = DeleteFileTool().run(workspace, "old.txt")

    assert result.success
    assert (tmp_path / ".aegis_trash" / "old-1.txt").read_text(
        encoding="utf-8"
    ) == "second\n"


def test_trash_is_invisible_to_find(workspace):
    DeleteFileTool().run(workspace, "old.txt")

    result = FindFilesTool().run(workspace, "*.txt")

    assert not any("old.txt" in line for line in result.details)


# -- router phrases ------------------------------------------------------------


def test_router_rename_phrase():
    request = NaturalToolRouter().parse("rename notes.txt to final.txt")

    assert request["tool"] == "move_file"
    assert request["argument"] == "notes.txt :: final.txt"


def test_router_delete_phrase():
    request = NaturalToolRouter().parse("please delete old.txt")

    assert request["tool"] == "delete_file"
    assert request["argument"] == "old.txt"


def test_router_delete_without_a_file_stays_chat():
    assert NaturalToolRouter().parse("delete my doubts") is None


# -- conversation: always confirm ------------------------------------------------


def test_delete_confirms_then_trashes(tmp_path, capsys):
    session = make_session(tmp_path)  # sample.txt exists
    chat = ChatSession(session)

    chat.handle("delete sample.txt allow write")

    output = capsys.readouterr().out
    assert "trash" in output.lower()
    assert (tmp_path / "sample.txt").exists()  # nothing yet

    chat.handle("yes")

    assert not (tmp_path / "sample.txt").exists()
    assert (tmp_path / ".aegis_trash" / "sample.txt").exists()


def test_move_confirms_first(tmp_path, capsys):
    session = make_session(tmp_path)
    chat = ChatSession(session)

    chat.handle("rename sample.txt to hello.txt allow write")

    output = capsys.readouterr().out
    assert "Move sample.txt to hello.txt?" in output
    assert (tmp_path / "sample.txt").exists()

    chat.handle("go ahead")

    assert (tmp_path / "hello.txt").exists()
    assert not (tmp_path / "sample.txt").exists()
