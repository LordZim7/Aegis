"""Reflection as the consolidation engine: resolved curiosity
investigations become evidence-citing observations and earned beliefs —
understanding the user never explicitly stated."""

import pytest

from aegis.core.curiosity import CuriosityEngine, Investigation
from aegis.core.evidence import Evidence, EvidenceExtractor
from aegis.core.scheduled_reflection import ReflectionScheduler
from aegis.memory.knowledge_system import KnowledgeSystem

from test_reflection_scheduling import NOW, FakeConfig


TRAITS = {
    "Gamer": ["gaming", "game"],
    "Strategic Thinker": ["strategy", "long-term"],
}


@pytest.fixture
def setup(store, matcher):
    knowledge = KnowledgeSystem(matcher)
    scheduler = ReflectionScheduler(
        store=store,
        knowledge=knowledge,
        matcher=matcher,
        config=FakeConfig(),
        owner="Gavin",
        traits_map=TRAITS,
    )
    curiosity = CuriosityEngine(store, FakeConfig(), owner="Gavin")
    extractor = EvidenceExtractor(owner="Gavin")
    return store, knowledge, scheduler, curiosity, extractor


def run_gamer_interview(curiosity, extractor):
    """Drive the vision's interview to resolution."""
    for message in [
        "I'm a gamer.",
        "Mostly WoW and CK3.",
        "I like the dynasty building and long-term strategy.",
    ]:
        evidence = [
            item
            for item in extractor.extract(message)
            if item.kind != "fact"
        ]
        curiosity.process(message, evidence)

        for item in evidence:
            item.experience_id = None
            # evidence normally saved by chat; save directly here
            if item.id is None:
                curiosity.store.save_evidence(item)


def test_resolved_investigation_becomes_belief(setup):
    store, knowledge, scheduler, curiosity, extractor = setup

    run_gamer_interview(curiosity, extractor)

    gaming = store.load_investigations()[0]
    assert gaming["status"] == "resolved"

    summary = scheduler.run_daily(NOW)

    # The investigation was consolidated into an observation and,
    # having earned >= 90 confidence and 3+ evidence, a stable belief.
    assert "Gaming" in summary["investigations_completed"]
    assert summary["observations_created"]

    belief = knowledge.find_belief("Gavin's Interest: Gaming")
    assert belief is not None
    assert "Gaming" in belief.understanding or "gaming" in (
        belief.understanding
    )
    assert belief.evidence  # cites the consolidation observation
    assert any("curiosity" in entry.lower() for entry in belief.history)

    consolidated = store.load_investigations()[0]
    assert consolidated["status"] == "consolidated"


def test_consolidated_belief_has_provenance(setup):
    store, knowledge, scheduler, curiosity, extractor = setup

    run_gamer_interview(curiosity, extractor)
    scheduler.run_daily(NOW)

    belief = knowledge.find_belief("Gavin's Interest: Gaming")
    observation_id = belief.evidence[0].id
    evidence_rows = store.evidence_for_observation(observation_id)

    # The observation cites the raw interview evidence.
    assert len(evidence_rows) >= 3
    values = " ".join(row["value"].lower() for row in evidence_rows)
    assert "wow" in values or "gaming" in values

    history = store.belief_confidence_history(belief.title)
    assert history
    assert history[-1]["confidence"] == belief.confidence


def test_underevidenced_investigation_not_consolidated(setup):
    store, knowledge, scheduler, _, _ = setup

    thin = Investigation(
        topic="Cooking",
        open_questions=[],
        confidence=95,
        status=Investigation.RESOLVED,
    )
    store.save_investigation(thin)
    # Only one evidence row — below the resolve threshold of 3.
    store.save_evidence(
        Evidence(
            key="interest_mention",
            value="Cooking",
            kind="mention",
            speaker="Gavin",
            supporting_text="I like cooking",
            investigation_id=thin.id,
        )
    )

    summary = scheduler.run_daily(NOW)

    assert "Cooking" not in summary["investigations_completed"]
    assert knowledge.find_belief("Gavin's Interest: Cooking") is None


def test_stray_evidence_attached(setup):
    store, _, scheduler, _, _ = setup

    investigation = Investigation(topic="Guitar", open_questions=["q"])
    store.save_investigation(investigation)
    store.save_evidence(
        Evidence(
            key="learning_mention",
            value="guitar",
            kind="mention",
            speaker="Gavin",
            supporting_text="I'm learning guitar",
        )
    )

    summary = scheduler.run_daily(NOW)

    assert summary["evidence_processed"] == 1
    linked = store.load_evidence(investigation.id)
    assert len(linked) == 1


def test_stale_investigation_expires(setup):
    store, _, scheduler, _, _ = setup

    from datetime import timedelta

    old = Investigation(topic="Rowing", open_questions=["q"])
    store.save_investigation(old)

    # Backdate updated_at past the 14-day expiry.
    with store._connect() as connection:
        connection.execute(
            "UPDATE investigations SET updated_at = ?",
            ((NOW - timedelta(days=20)).isoformat(),),
        )

    summary = scheduler.run_daily(NOW)

    assert "Rowing" in summary["investigations_expired"]
    assert store.load_investigations(status="abandoned")


def test_identity_traits_and_change_flag(setup):
    store, knowledge, scheduler, curiosity, extractor = setup

    first = scheduler.run_daily(NOW)
    assert first["identity_changed"] is False
    assert first["traits"] == []

    run_gamer_interview(curiosity, extractor)

    from datetime import timedelta

    second = scheduler.run_daily(NOW + timedelta(days=1))

    assert "Gamer" in second["traits"]
    assert second["identity_changed"] is True

    third = scheduler.run_daily(NOW + timedelta(days=2))
    assert third["identity_changed"] is False


def test_contradiction_flags_belief(setup):
    store, knowledge, scheduler, _, _ = setup

    from aegis.core.models import Belief, CandidateBelief

    belief = Belief(
        "Gavin's Interest: Gaming",
        "Gavin loves competitive shooters",
        95,
    )
    knowledge.add_belief(belief)

    conflicting = CandidateBelief(
        "Gavin's Interest: Gaming",
        "Gavin prefers slow strategy games",
        confidence=80,
    )
    knowledge.semantic.candidate_beliefs.append(conflicting)

    summary = scheduler.run_daily(NOW)

    assert "Gavin's Interest: Gaming" in summary[
        "contradictions_found"
    ]
    assert belief.status == "needs_confirmation"
    assert any(
        "contradiction" in entry.lower() for entry in belief.history
    )
