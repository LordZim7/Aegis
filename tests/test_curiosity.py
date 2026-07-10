"""Curiosity Engine rules from the vision: interview not interrogation,
one question per turn, user steers, abandon immediately on request."""

import pytest

from aegis.core.curiosity import CuriosityEngine, Investigation
from aegis.core.evidence import EvidenceExtractor


class FakeConfig:
    def threshold(self, name, default=0):
        return default


@pytest.fixture
def engine(store):
    return CuriosityEngine(store, FakeConfig(), owner="Gavin")


@pytest.fixture
def extractor():
    return EvidenceExtractor(owner="Gavin")


def turn(engine, extractor, message):
    evidence = [
        item
        for item in extractor.extract(message)
        if item.kind != "fact"
    ]
    question = engine.process(message, evidence)

    # Mirror the chat layer: evidence is persisted every turn.
    for item in evidence:
        if item.id is None:
            engine.store.save_evidence(item)

    return question, evidence


def test_mention_opens_investigation_and_asks(engine, extractor, store):
    question, _ = turn(engine, extractor, "I'm a gamer.")

    assert question is not None
    assert "games" in question.lower()

    rows = store.load_investigations(status="open")
    assert len(rows) == 1
    assert rows[0]["topic"] == "Gaming"
    assert rows[0]["asked_count"] == 1


def test_interview_flow_resolves(engine, extractor, store):
    q1, _ = turn(engine, extractor, "I'm a gamer.")
    assert q1 is not None

    q2, _ = turn(engine, extractor, "Mostly WoW and CK3.")
    assert q2 is not None  # engaged answer earns a follow-up

    q3, _ = turn(
        engine,
        extractor,
        "I like the dynasty building and long-term strategy.",
    )

    rows = store.load_investigations()
    gaming = [r for r in rows if r["topic"] == "Gaming"][0]

    # Two answers + the original mention >= resolve threshold (3),
    # and two engaged answers earn promotion-grade confidence.
    assert gaming["status"] == "resolved"
    assert gaming["confidence"] >= 90
    assert q3 is None  # resolved thread stops asking


def test_never_more_than_one_question(engine, extractor):
    question, _ = turn(engine, extractor, "I'm a gamer.")

    assert question.count("?") <= 1


def test_abandon_phrase_closes_thread(engine, extractor, store):
    turn(engine, extractor, "I'm a gamer.")
    question, _ = turn(engine, extractor, "anyway, never mind that")

    assert question is None
    rows = store.load_investigations()
    assert rows[0]["status"] == "abandoned"


def test_abandoned_topic_never_reopens(engine, extractor, store):
    turn(engine, extractor, "I'm a gamer.")
    turn(engine, extractor, "never mind")
    question, _ = turn(engine, extractor, "I'm a gamer.")

    rows = store.load_investigations()
    assert len(rows) == 1
    assert rows[0]["status"] == "abandoned"
    assert question is None


def test_ignoring_question_ends_thread(engine, extractor, store):
    turn(engine, extractor, "I'm a gamer.")
    # User replies with something unrelated that yields no answer link
    # but is not an abandon phrase — we asked, they moved on...
    question, _ = turn(engine, extractor, "what's 2+2?")

    # Their own question is not treated as an answer, and we don't nag.
    assert question is None


def test_evidence_from_answers_is_linked(engine, extractor, store):
    turn(engine, extractor, "I'm a gamer.")
    _, evidence = turn(engine, extractor, "Mostly WoW and CK3.")

    gaming_id = store.load_investigations()[0]["id"]
    linked = [
        item
        for item in evidence
        if item.investigation_id == gaming_id
    ]
    assert linked  # the answer (and any mentions) joined the case file


def test_question_cap(engine, extractor, store):
    engine_config_cap = engine.max_questions

    turn(engine, extractor, "I'm learning guitar")

    for index in range(engine_config_cap + 2):
        question, _ = turn(
            engine, extractor, f"more guitar detail {index}"
        )

    rows = store.load_investigations()
    guitar = [r for r in rows if r["topic"] == "Guitar"][0]
    assert guitar["asked_count"] <= engine_config_cap


def test_no_investigation_for_well_evidenced_topic(
    engine, extractor, store
):
    from aegis.core.evidence import Evidence

    for index in range(3):
        store.save_evidence(
            Evidence(
                key="interest_mention",
                value="Gaming",
                kind="mention",
                speaker="Gavin",
                supporting_text=f"gaming mention {index}",
            )
        )

    question, _ = turn(engine, extractor, "I'm a gamer.")

    assert store.load_investigations() == []
    assert question is None
