"""The vision's acceptance test, end to end through the real engine:

    "I'm a gamer."  → Aegis gets curious and asks ONE question
    answers arrive  → evidence accumulates, investigation resolves
    reflection runs → an evidence-backed belief Aegis DISCOVERED
    /why            → the belief explains itself
"""

import pytest

from aegis.interface.engine import AegisEngine

from test_chat_session import make_session


@pytest.fixture
def engine(tmp_path):
    return AegisEngine(make_session(tmp_path, provider_name="spy"))


def test_full_gamer_flow(engine):
    # Turn 1: the mention makes Aegis curious — exactly one question.
    result = engine.send("I'm a gamer.")
    context = engine.session.provider.last_context

    assert context.curiosity_prompt is not None
    assert context.curiosity_prompt.count("?") == 1
    assert any(
        "Curious about: Gaming" in label
        for label in result.activities
    )

    # Turn 2 + 3: engaged answers gather evidence.
    engine.send("Mostly WoW and CK3.")
    engine.send("I like the dynasty building and long-term strategy.")

    investigations = engine.session.store.load_investigations()
    gaming = [r for r in investigations if r["topic"] == "Gaming"][0]
    assert gaming["status"] == "resolved"
    assert gaming["confidence"] >= 90

    # Reflection consolidates: a belief Aegis discovered, never stated.
    summary = engine.session.scheduler.run_daily()

    assert "Gaming" in summary["investigations_completed"]
    assert summary["beliefs_promoted"]

    belief = engine.session.mind.knowledge.find_belief(
        "Gavin's Interest: Gaming"
    )
    assert belief is not None

    # Provenance: the belief can explain itself.
    explanation = engine.explain_belief("Gaming")

    assert explanation is not None
    assert explanation["evidence"]
    values = " ".join(
        row["value"].lower() for row in explanation["evidence"]
    )
    assert "wow" in values or "gaming" in values
    assert explanation["confidence_history"]

    # Identity emerged.
    assert "Gamer" in summary["traits"]
    assert summary["identity_changed"] is True


def test_user_steers_away_no_belief_forms(engine):
    engine.send("I'm a gamer.")
    engine.send("never mind, let's talk about something else")

    investigations = engine.session.store.load_investigations()
    assert investigations[0]["status"] == "abandoned"

    engine.session.scheduler.run_daily()

    assert engine.session.mind.knowledge.find_belief(
        "Gavin's Interest: Gaming"
    ) is None


def test_why_command_through_engine(engine):
    engine.send("I'm 32 years old.")
    result = engine.send("/why Gavin's Age")

    notices = " ".join(
        text for kind, text in result.events if kind == "notice"
    )
    assert "Why I believe: Gavin's Age" in notices
    assert "Gavin is 32 years old." in notices
    assert "Supporting evidence" in notices


def test_snapshot_shows_open_investigation(engine):
    engine.send("I'm learning guitar")

    snapshot = engine.snapshot()

    topics = [
        investigation["topic"]
        for investigation in snapshot["investigations"]
    ]
    assert "Guitar" in topics
