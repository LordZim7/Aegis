"""A3: natural-language workspace switching through conversation.

A new root states the resolved path and waits for a yes/no; a
previously granted root switches silently; casual phrasing never grants
anything.
"""

import pytest

from aegis.interface.chat import ChatSession

from test_chat_session import make_session


@pytest.fixture
def external(tmp_path):
    folder = tmp_path / "external"
    folder.mkdir()
    return folder.resolve()


def test_new_root_asks_then_grants(tmp_path, external, capsys):
    session = make_session(tmp_path)
    chat = ChatSession(session)

    chat.handle(f"set working directory to {external}")

    output = capsys.readouterr().out
    assert "shall I make it my working directory" in output
    assert session.pending_workspace == external
    assert session.tool_context.workspace_root == session.config.project_root

    chat.handle("yes")

    output = capsys.readouterr().out
    assert "Granted" in output
    assert session.tool_context.workspace_root == external
    assert str(external) in session.config.granted_roots


def test_granted_root_switches_silently(tmp_path, external, capsys):
    session = make_session(tmp_path)
    session.config.data["workspace"] = {
        "root": None,
        "granted_roots": [str(external)],
    }
    chat = ChatSession(session)

    chat.handle(f"set your workspace to {external}")

    output = capsys.readouterr().out
    assert "I'm now working in" in output
    assert "shall I" not in output
    assert session.tool_context.workspace_root == external


def test_no_declines_the_grant(tmp_path, external, capsys):
    session = make_session(tmp_path)
    chat = ChatSession(session)

    chat.handle(f"set working directory to {external}")
    chat.handle("no")

    output = capsys.readouterr().out
    assert "I'll stay in" in output
    assert session.pending_workspace is None
    assert session.tool_context.workspace_root == session.config.project_root
    assert str(external) not in session.config.granted_roots


def test_unrelated_message_clears_pending(tmp_path, external, capsys):
    session = make_session(tmp_path)
    chat = ChatSession(session)

    chat.handle(f"set working directory to {external}")
    chat.handle("actually, tell me about guitars")
    chat.handle("yes")  # must NOT grant — the offer expired

    assert session.tool_context.workspace_root == session.config.project_root
    assert str(external) not in session.config.granted_roots


def test_work_in_peace_stays_conversation(tmp_path, capsys):
    session = make_session(tmp_path)
    chat = ChatSession(session)

    chat.handle("I like to work in peace")

    assert session.pending_workspace is None
    assert session.tool_context.workspace_root == session.config.project_root


def test_forbidden_root_refused(tmp_path, capsys):
    session = make_session(tmp_path)
    chat = ChatSession(session)

    chat.handle("set working directory to C:\\")

    output = capsys.readouterr().out
    assert "system or top-level" in output
    assert session.pending_workspace is None
    assert session.tool_context.workspace_root == session.config.project_root


def test_named_folder_with_suffix_resolves(tmp_path, capsys, monkeypatch):
    fake_home = tmp_path / "home"
    documents = fake_home / "Documents"
    documents.mkdir(parents=True)
    monkeypatch.setattr(
        "aegis.interface.workspace.Path.home",
        staticmethod(lambda: fake_home),
    )

    session = make_session(tmp_path)
    chat = ChatSession(session)

    chat.handle("set working directory to my documents folder")

    output = capsys.readouterr().out
    assert str(documents.resolve()) in output
    assert session.pending_workspace == documents.resolve()

    chat.handle("go ahead")

    assert session.tool_context.workspace_root == documents.resolve()
