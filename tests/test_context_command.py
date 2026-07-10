"""/context — Phase 8 observability: what did Aegis see last turn?"""

import pytest

from aegis.interface.engine import AegisEngine

from test_chat_session import make_session


@pytest.fixture
def engine(tmp_path):
    return AegisEngine(make_session(tmp_path, provider_name="spy"))


def notices(result):
    return " ".join(
        text for kind, text in result.events if kind == "notice"
    )


def test_context_before_any_turn(engine):
    result = engine.send("/context")

    assert "No conversational turn yet" in notices(result)


def test_context_shows_last_turn(engine):
    engine.send("I'm 32 years old.")
    engine.send("hello there")

    result = engine.send("/context")
    text = notices(result)

    assert "Last Turn Context" in text
    assert "Message        : hello there" in text
    assert "Gavin's Age" in text
    assert "Conversation history turns" in text


def test_context_shows_curiosity_and_memory_actions(engine):
    engine.send("I'm learning guitar")

    result = engine.send("/context")
    text = notices(result)

    assert "Curiosity question:" in text

    engine.send("I'm 33 years old.")
    result = engine.send("/context")

    assert "Memory actions this turn" in notices(result)
