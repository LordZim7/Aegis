"""Cross-session curiosity continuity: open investigations survive a
restart, resume when the topic resurfaces, and organic repeated
mentions accumulate toward resolution."""

import pytest

from aegis.core.curiosity import CuriosityEngine
from aegis.core.evidence import EvidenceExtractor

from test_curiosity import FakeConfig, turn


@pytest.fixture
def extractor():
    return EvidenceExtractor(owner="Gavin")


def new_engine(store):
    """A fresh engine over the same store = a new session."""
    return CuriosityEngine(store, FakeConfig(), owner="Gavin")


def test_investigation_survives_restart_and_resumes(store, extractor):
    first_session = new_engine(store)
    q1, _ = turn(first_session, extractor, "I'm learning guitar")
    assert q1 is not None

    # Restart: new engine, same store. The topic resurfaces.
    second_session = new_engine(store)
    q2, evidence = turn(
        second_session,
        extractor,
        "I've been learning guitar again today",
    )

    # The interview resumes with the NEXT question, not a repeat.
    assert q2 is not None
    assert q2 != q1

    rows = store.load_investigations()
    guitar = [r for r in rows if r["topic"] == "Guitar"][0]
    assert guitar["asked_count"] == 2

    # The resurfaced mention joined the case file.
    linked = store.load_evidence(guitar["id"])
    assert len(linked) >= 2


def test_repeated_mentions_resolve_without_answers(store, extractor):
    session = new_engine(store)
    turn(session, extractor, "I'm learning guitar")

    for message in [
        "I keep learning guitar whenever I can",
        "I'm still learning guitar most evenings",
    ]:
        restarted = new_engine(store)
        turn(restarted, extractor, message)

    guitar = store.load_investigations()[0]
    assert guitar["status"] == "resolved"

    # Mention-only resolution earns modest confidence (30 + 10 + 10),
    # so consolidation makes a candidate, not an instant belief.
    assert guitar["confidence"] == 50


def test_abandoned_stays_abandoned_across_sessions(store, extractor):
    first = new_engine(store)
    turn(first, extractor, "I'm learning guitar")
    turn(first, extractor, "never mind about that")

    second = new_engine(store)
    question, _ = turn(second, extractor, "I'm learning guitar")

    assert question is None
    assert store.load_investigations()[0]["status"] == "abandoned"


def test_resumed_answer_counts(store, extractor):
    first = new_engine(store)
    turn(first, extractor, "I'm learning guitar")

    second = new_engine(store)
    q, _ = turn(second, extractor, "I've been learning guitar again")
    assert q is not None

    # Now the user answers the resumed question in the same session.
    turn(
        second,
        extractor,
        "I want to play folk songs around the campfire",
    )

    guitar = store.load_investigations()[0]
    assert guitar["status"] == "resolved"
    assert guitar["confidence"] >= 70
