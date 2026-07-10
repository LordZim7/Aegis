"""Negative evidence weakens or retracts beliefs; positive evidence
reinforces them. Retracted beliefs vanish from conversation, retrieval,
and identity — but the record is never deleted."""

import pytest

from aegis.core.evidence import EvidenceExtractor
from aegis.interface.chat import ChatSession
from aegis.interface.engine import AegisEngine

from test_chat_session import make_session


@pytest.fixture
def engine(tmp_path):
    return AegisEngine(make_session(tmp_path, provider_name="spy"))


@pytest.fixture
def extractor():
    return EvidenceExtractor(owner="Gavin")


# -- denial extraction ---------------------------------------------------


def test_pet_denial_extracted(extractor):
    evidence = extractor.extract("I don't have a dog")

    assert len(evidence) == 1
    assert evidence[0].polarity == "negative"
    assert evidence[0].key == "pet_dog"


def test_identity_denial_extracted(extractor):
    evidence = extractor.extract("I'm not a gamer")

    denials = [e for e in evidence if e.polarity == "negative"]
    assert len(denials) == 1
    assert denials[0].value == "Gaming"


def test_interest_denial_extracted(extractor):
    evidence = extractor.extract("I don't really like gaming anymore")

    denials = [e for e in evidence if e.polarity == "negative"]
    assert denials
    assert denials[0].value.lower() == "gaming"
    # And the denial turn creates no positive mention of the topic.
    assert all(e.polarity == "negative" for e in evidence)


def test_children_denial(extractor):
    evidence = extractor.extract("I don't have any children")

    assert evidence[0].key == "children"
    assert evidence[0].polarity == "negative"


def test_positive_statements_have_positive_polarity(extractor):
    evidence = extractor.extract("I'm a gamer")

    assert all(e.polarity == "positive" for e in evidence)


# -- retraction through conversation ---------------------------------------


def test_direct_denial_retracts_fact_belief(engine):
    engine.send("My dog is called Max")
    assert engine.session.mind.knowledge.find_belief(
        "Gavin's Dog"
    ) is not None

    result = engine.send("actually I don't have a dog")

    belief = engine.session.mind.knowledge.find_belief("Gavin's Dog")
    assert belief.status == "retracted"
    assert any("denied" in entry for entry in belief.history)

    # The provider was told about the retraction, honestly.
    context = engine.session.provider.last_context
    assert any(
        "Retracted belief" in action
        for action in context.memory_actions
    )


def test_retracted_belief_leaves_conversation(engine):
    engine.send("My dog is called Max")
    engine.send("actually I don't have a dog")
    engine.send("hello again")

    context = engine.session.provider.last_context
    titles = [b["title"] for b in context.stable_beliefs]
    assert "Gavin's Dog" not in titles


def test_retracted_belief_leaves_retrieval(engine):
    engine.send("My dog is called Max")
    engine.send("actually I don't have a dog")

    results = engine.session.mind.knowledge.retrieve("dog name Max")
    assert all(r["type"] != "stable_belief" for r in results)


def test_restating_revives_retracted_belief(engine):
    engine.send("My dog is called Max")
    engine.send("actually I don't have a dog")
    engine.send("we got a new dog, my dog is called Rex")

    belief = engine.session.mind.knowledge.find_belief("Gavin's Dog")
    assert belief.status == "stable"
    assert belief.understanding == "Gavin's dog is called Rex."
    assert belief.confidence == 100
    assert any("Restored" in entry for entry in belief.history)


def test_interest_denial_weakens_then_retracts(engine):
    # Build the gaming belief via the interview.
    engine.send("I'm a gamer.")
    engine.send("Mostly WoW and CK3.")
    engine.send("I like the dynasty building and long-term strategy.")
    engine.session.scheduler.run_daily()

    belief = engine.session.mind.knowledge.find_belief(
        "Gavin's Interest: Gaming"
    )
    assert belief is not None
    start_confidence = belief.confidence

    engine.send("I don't really like gaming anymore")

    assert belief.confidence == start_confidence - 30
    assert belief.status != "retracted"  # weakened, not gone yet

    engine.send("honestly I don't enjoy gaming these days")

    # 100 -> 70 -> 40: below the retract threshold (50).
    assert belief.status == "retracted"


def test_denial_closes_open_investigation(engine):
    engine.send("I'm a gamer.")
    assert engine.session.store.load_investigations()[0]["status"] == (
        "open"
    )

    engine.send("I'm not a gamer really, forget it")

    assert engine.session.store.load_investigations()[0]["status"] == (
        "abandoned"
    )


# -- forget --------------------------------------------------------------


def test_forget_command(engine):
    engine.send("My dog is called Max")
    result = engine.send("/forget Gavin's Dog")

    text = " ".join(t for k, t in result.events if k == "notice")
    assert "Forgotten" in text

    belief = engine.session.mind.knowledge.find_belief("Gavin's Dog")
    assert belief.status == "retracted"


def test_natural_forget(engine):
    engine.send("My dog is called Max")
    result = engine.send("please forget about my dog")

    belief = engine.session.mind.knowledge.find_belief("Gavin's Dog")
    assert belief.status == "retracted"
    assert any(
        "let go" in text for k, t in result.events
        if k == "reply" for text in [t]
    )


def test_dont_forget_is_not_forgetting(engine):
    engine.send("My dog is called Max")
    engine.send("don't forget my dog is called Max")

    belief = engine.session.mind.knowledge.find_belief("Gavin's Dog")
    assert belief.status == "stable"


# -- audit trail ------------------------------------------------------------


def test_retraction_keeps_full_record(engine):
    engine.send("My dog is called Max")
    engine.send("actually I don't have a dog")

    result = engine.send("/beliefs")
    text = " ".join(t for k, t in result.events if k == "notice")
    assert "Retracted (kept for the record)" in text
    assert "Gavin's Dog" in text

    history = engine.session.store.belief_confidence_history(
        "Gavin's Dog"
    )
    assert history  # the confidence trail survives retraction


def test_identity_ignores_retracted(engine):
    engine.send("I'm a gamer.")
    engine.send("Mostly WoW and CK3.")
    engine.send("I like the dynasty building and long-term strategy.")
    engine.session.scheduler.run_daily()

    engine.send("/forget Gaming")

    snapshot = engine.snapshot()
    assert "Gamer" not in snapshot["identity"]
