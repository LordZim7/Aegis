"""B2: act-don't-ask policy.

Reads and new files run immediately when permitted; anything that
destroys existing content (overwrite, replace) states what will change
and waits for a yes — even in full access.
"""

from aegis.interface.chat import ChatSession
from aegis.tools.plan import AgentAction

from test_chat_session import make_session


def test_new_file_runs_without_ceremony(tmp_path, capsys):
    session = make_session(tmp_path)
    chat = ChatSession(session)

    chat.handle('create file "fresh.txt" with "hello" allow write')

    output = capsys.readouterr().out
    assert "Tool: write_file" in output
    assert "go ahead?" not in output.lower()
    assert (tmp_path / "fresh.txt").read_text(
        encoding="utf-8"
    ).strip() == "hello"


def test_overwrite_asks_then_yes_applies(tmp_path, capsys):
    session = make_session(tmp_path)  # sample.txt already exists
    chat = ChatSession(session)

    chat.handle('create file "sample.txt" with "replaced" allow write')

    output = capsys.readouterr().out
    assert "already exists" in output
    assert "Tool: write_file" not in output
    assert (tmp_path / "sample.txt").read_text(
        encoding="utf-8"
    ).strip() == "hello world"  # untouched so far

    chat.handle("yes")

    output = capsys.readouterr().out
    assert "Done" in output
    assert (tmp_path / "sample.txt").read_text(
        encoding="utf-8"
    ).strip() == "replaced"


def test_overwrite_asks_even_in_full_access(tmp_path, capsys):
    session = make_session(tmp_path)
    session.access_mode = "full_access"
    chat = ChatSession(session)

    chat.handle('create file "sample.txt" with "replaced"')

    output = capsys.readouterr().out
    assert "already exists" in output
    assert (tmp_path / "sample.txt").read_text(
        encoding="utf-8"
    ).strip() == "hello world"


def test_no_declines_the_overwrite(tmp_path, capsys):
    session = make_session(tmp_path)
    chat = ChatSession(session)

    chat.handle('create file "sample.txt" with "replaced" allow write')
    chat.handle("no")

    output = capsys.readouterr().out
    assert "left it untouched" in output
    assert (tmp_path / "sample.txt").read_text(
        encoding="utf-8"
    ).strip() == "hello world"


def test_unrelated_message_expires_the_offer(tmp_path, capsys):
    session = make_session(tmp_path)
    chat = ChatSession(session)

    chat.handle('create file "sample.txt" with "replaced" allow write')
    chat.handle("tell me about badminton")
    chat.handle("yes")  # must NOT run — the offer expired

    assert (tmp_path / "sample.txt").read_text(
        encoding="utf-8"
    ).strip() == "hello world"
    assert session.pending_tool_request is None


def test_replace_shows_the_change_first(tmp_path, capsys):
    session = make_session(tmp_path, provider_name="spy")
    session.provider.scripted_action = AgentAction(
        action="tool",
        tool="replace_text",
        argument="sample.txt :: hello => goodbye",
        allow_write=True,
    )
    chat = ChatSession(session)

    chat.handle("fix that file for me, you have my permission")

    output = capsys.readouterr().out
    assert 'replace "hello" with "goodbye"' in output
    assert (tmp_path / "sample.txt").read_text(
        encoding="utf-8"
    ).strip() == "hello world"

    chat.handle("go ahead")

    assert (tmp_path / "sample.txt").read_text(
        encoding="utf-8"
    ).strip() == "goodbye world"


def test_blocked_write_still_gets_the_honest_message(tmp_path, capsys):
    session = make_session(tmp_path)  # safe mode, no permission granted
    chat = ChatSession(session)

    chat.handle('create file "sample.txt" with "replaced"')

    output = capsys.readouterr().out
    assert "Blocked" in output
    assert "already exists" not in output
