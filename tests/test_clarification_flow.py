"""Live-session fixes (2026-07-09 chat log):

- The answer to "what should the file say?" completes the remembered
  request instead of vanishing.
- Weak-tier agent "answer" actions are discarded so prompt-example text
  can never be parroted as a reply.
- "show me the file you just made" reads the actual file.
"""

from aegis.interface.chat import ChatSession
from aegis.tools.plan import AgentAction

from test_chat_session import make_session


def make_asking_chat(tmp_path):
    """A session whose provider proposes a write with no details —
    triggering the M5 clarifying ask."""
    session = make_session(tmp_path, provider_name="spy")
    session.provider.scripted_action = AgentAction(
        action="tool", tool="write_file", argument="", allow_write=True
    )
    chat = ChatSession(session)
    chat.handle("make me a file please, you have my permission")
    session.provider.scripted_action = None
    return session, chat


# -- the clarification answer completes the request ----------------------


def test_answer_completes_the_write(tmp_path, capsys):
    session, chat = make_asking_chat(tmp_path)

    chat.handle('gavin.txt "gavin gavin gavin"')

    output = capsys.readouterr().out
    assert "Done" in output
    assert (tmp_path / "gavin.txt").read_text(
        encoding="utf-8"
    ).strip() == "gavin gavin gavin"


def test_partial_answer_keeps_asking(tmp_path, capsys):
    session, chat = make_asking_chat(tmp_path)

    chat.handle("call it gavin.txt")

    output = capsys.readouterr().out
    assert "what should the file say" in output
    assert not (tmp_path / "gavin.txt").exists()

    chat.handle("the word gavin fifteen times")

    assert (tmp_path / "gavin.txt").exists()
    assert "gavin" in (tmp_path / "gavin.txt").read_text(
        encoding="utf-8"
    )


def test_cancel_phrase_drops_it(tmp_path, capsys):
    session, chat = make_asking_chat(tmp_path)

    chat.handle("forget it its fine")

    output = capsys.readouterr().out
    assert "No problem" in output
    assert session.pending_clarification is None
    assert not list(tmp_path.glob("*.txt")) == []  # sample.txt remains


def test_fresh_command_supersedes_the_ask(tmp_path, capsys):
    session, chat = make_asking_chat(tmp_path)

    chat.handle("list files in the project folder")

    output = capsys.readouterr().out
    assert "Tool: list_files" in output
    assert session.pending_clarification is None


# -- weak models can't parrot exemplars into replies ----------------------


def test_weak_tier_answer_action_is_discarded(tmp_path, capsys):
    session = make_session(tmp_path, provider_name="spy")
    session.provider.scripted_action = AgentAction(
        action="answer", response="(a natural, brief reply)"
    )
    chat = ChatSession(session)

    chat.handle("tell me a joke please")

    output = capsys.readouterr().out
    assert "(a natural, brief reply)" not in output
    # The full reply pipeline answered instead (mock provider reply).
    assert "Aegis" in output


def test_strong_tier_keeps_the_answer_shortcut(tmp_path, capsys):
    session = make_session(
        tmp_path,
        provider_name="spy",
        extra_config={"model_tiers": {"spy": "strong"}},
    )
    session.provider.scripted_action = AgentAction(
        action="answer", response="a direct considered answer"
    )
    chat = ChatSession(session)

    chat.handle("tell me a joke please")

    assert "a direct considered answer" in capsys.readouterr().out


# -- show me the file you just made ---------------------------------------


def test_show_last_written_file(tmp_path, capsys):
    session = make_session(tmp_path)
    chat = ChatSession(session)

    chat.handle('create file "note.txt" with "remember the milk" allow write')
    capsys.readouterr()

    chat.handle("show me the file you just made")

    output = capsys.readouterr().out
    assert "Tool: read_file" in output
    assert "remember the milk" in output
