"""The master plan's required conversation tests (Phase 2).

These prove the architecture controls the conversation: explicit facts
become stable beliefs, memory questions are answered from beliefs
without touching project tools, and project questions still use tools.
"""

import pytest

from aegis.interface.chat import ChatSession

from test_chat_session import make_session


@pytest.fixture
def session(tmp_path):
    return make_session(tmp_path, provider_name="spy")


@pytest.fixture
def chat(session):
    return ChatSession(session)


def test_1_age_recall(session, chat, capsys):
    chat.handle("I'm 32 years old.")

    belief = session.mind.knowledge.find_belief("Gavin's Age")
    assert belief is not None
    assert belief.understanding == "Gavin is 32 years old."
    assert belief.confidence == 100

    out = capsys.readouterr().out
    assert "(remembered: 1)" in out

    chat.handle("How old am I?")

    out = capsys.readouterr().out
    assert "Gavin is 32 years old." in out


def test_2_dog_name_recall(session, chat, capsys):
    chat.handle("My dog is called Max")
    chat.handle("What's my dog's name?")

    out = capsys.readouterr().out
    assert "Gavin's dog is called Max." in out


def test_3_favourite_colour_recall(session, chat, capsys):
    chat.handle("My favourite colour is blue")
    chat.handle("What's my favourite colour?")

    out = capsys.readouterr().out
    assert "Gavin's favourite colour is blue." in out


def test_4_memory_question_runs_no_tools(session, chat, capsys):
    chat.handle("I'm 32 years old.")
    chat.handle("How old am I?")

    # The LLM agent controller was never consulted and no tool ran.
    assert session.provider.agent_action_calls == []
    out = capsys.readouterr().out
    assert "Tool:" not in out


def test_5_project_question_still_uses_tools(session, chat, capsys):
    chat.handle("list files in the project folder")

    out = capsys.readouterr().out
    assert "Tool: list_files" in out


def test_6_conversation_history_reaches_provider(session, chat):
    chat.handle("I had a great day at the workshop")
    chat.handle("summarise what we talked about")

    context = session.provider.last_context
    history_text = " ".join(
        text for _, text in context.conversation_history
    )
    assert "great day at the workshop" in history_text


def test_fact_revision_updates_same_belief(session, chat, capsys):
    chat.handle("I'm 32 years old.")
    chat.handle("actually I am 33 years old now")

    beliefs = [
        b
        for b in session.mind.knowledge.semantic.beliefs
        if b.title == "Gavin's Age"
    ]
    assert len(beliefs) == 1
    assert beliefs[0].understanding == "Gavin is 33 years old."
    assert any("was: Gavin is 32" in entry for entry in beliefs[0].history)


def test_facts_persist_across_restart(tmp_path, capsys):
    session = make_session(tmp_path, provider_name="spy")
    ChatSession(session).handle("I'm 32 years old.")

    from aegis.config import Config
    from aegis.interface.session import AegisSession

    config = Config.load(
        tmp_path / "config" / "config.json", project_root=tmp_path
    )
    fresh = AegisSession(config)

    belief = fresh.mind.knowledge.find_belief("Gavin's Age")
    assert belief is not None
    assert belief.understanding == "Gavin is 32 years old."
