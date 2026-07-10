from datetime import datetime, timedelta, timezone

import pytest

from aegis.core.belief_matcher import BeliefMatcher
from aegis.core.models import Belief, CandidateBelief
from aegis.core.scheduled_reflection import ReflectionScheduler
from aegis.memory.knowledge_system import KnowledgeSystem

from conftest import CANONICAL_TITLES, make_observation

NOW = datetime(2026, 7, 7, 12, 0, tzinfo=timezone.utc)


class FakeConfig:
    def __init__(self, **overrides):
        self.values = {
            "candidate_idle_decay_days": 7,
            "candidate_decay_amount": 5,
            "candidate_archive_days": 30,
            "belief_stale_days": 30,
            "merge_similarity": 0.67,
        }
        self.values.update(overrides)

    def threshold(self, name, default=0):
        return self.values.get(name, default)


@pytest.fixture
def scheduler(store, matcher):
    knowledge = KnowledgeSystem(matcher)
    return (
        ReflectionScheduler(
            store=store,
            knowledge=knowledge,
            matcher=matcher,
            config=FakeConfig(),
        ),
        knowledge,
    )


def days_ago(days):
    return (NOW - timedelta(days=days)).isoformat()


def make_candidate(title, confidence, evidence_age_days, evidence=1):
    candidate = CandidateBelief(title, f"understanding of {title}")
    candidate.confidence = confidence

    for _ in range(evidence):
        candidate.evidence.append(make_observation())

    candidate.last_evidence_at = days_ago(evidence_age_days)
    return candidate


# -- due logic ---------------------------------------------------------


def test_both_due_on_fresh_database(scheduler):
    sched, _ = scheduler

    reports = sched.run_due(NOW)

    kinds = [report["kind"] for report in reports]
    assert kinds == ["daily", "weekly"]


def test_idempotent_same_day(scheduler):
    sched, _ = scheduler

    first = sched.run_due(NOW)
    second = sched.run_due(NOW + timedelta(hours=3))

    assert len(first) == 2
    assert second == []


def test_daily_due_next_day_weekly_not(scheduler):
    sched, _ = scheduler

    sched.run_due(NOW)
    reports = sched.run_due(NOW + timedelta(days=1))

    assert [report["kind"] for report in reports] == ["daily"]


def test_weekly_due_after_seven_days(scheduler):
    sched, _ = scheduler

    sched.run_due(NOW)
    reports = sched.run_due(NOW + timedelta(days=7, hours=1))

    assert "weekly" in [report["kind"] for report in reports]


def test_runs_recorded(scheduler, store):
    sched, _ = scheduler

    sched.run_due(NOW)

    assert store.last_reflection_run("daily") is not None
    assert store.last_reflection_run("weekly") is not None


# -- daily decay --------------------------------------------------------


def test_idle_candidate_decays(scheduler):
    sched, knowledge = scheduler
    candidate = make_candidate("Old Idea", 50, evidence_age_days=10)
    knowledge.semantic.candidate_beliefs.append(candidate)

    summary = sched.run_daily(NOW)

    assert candidate.confidence == 45
    assert "Old Idea" in summary["decayed"]


def test_fresh_candidate_untouched(scheduler):
    sched, knowledge = scheduler
    candidate = make_candidate("Fresh Idea", 50, evidence_age_days=2)
    knowledge.semantic.candidate_beliefs.append(candidate)

    sched.run_daily(NOW)

    assert candidate.confidence == 50


def test_confidence_never_below_floor(scheduler):
    sched, knowledge = scheduler
    candidate = make_candidate("Fading", 12, evidence_age_days=10)
    knowledge.semantic.candidate_beliefs.append(candidate)

    sched.run_daily(NOW)

    assert candidate.confidence == 10


def test_long_idle_floor_candidate_archived(scheduler):
    sched, knowledge = scheduler
    candidate = make_candidate("Abandoned", 10, evidence_age_days=35)
    knowledge.semantic.candidate_beliefs.append(candidate)

    summary = sched.run_daily(NOW)

    assert candidate.status == CandidateBelief.ARCHIVED
    assert "Abandoned" in summary["archived"]


# -- daily merge ---------------------------------------------------------


def test_similar_candidates_merge(scheduler):
    sched, knowledge = scheduler
    keeper = make_candidate(
        "Gavin Python Learning", 60, evidence_age_days=1, evidence=3
    )
    dupe = make_candidate(
        "Python Learning Gavin", 50, evidence_age_days=1, evidence=1
    )
    knowledge.semantic.candidate_beliefs.extend([keeper, dupe])

    summary = sched.run_daily(NOW)

    assert dupe.status == CandidateBelief.ARCHIVED
    assert keeper.status == CandidateBelief.ACTIVE
    assert "Python Learning Gavin" in keeper.aliases
    assert len(keeper.evidence) == 4
    assert summary["merged"] == [
        ("Gavin Python Learning", "Python Learning Gavin")
    ]


def test_dissimilar_candidates_not_merged(scheduler):
    sched, knowledge = scheduler
    first = make_candidate(
        "Morning Exercise Routine", 60, evidence_age_days=1
    )
    second = make_candidate(
        "Python Learning Style", 60, evidence_age_days=1
    )
    knowledge.semantic.candidate_beliefs.extend([first, second])

    summary = sched.run_daily(NOW)

    assert summary["merged"] == []
    assert first.status == CandidateBelief.ACTIVE
    assert second.status == CandidateBelief.ACTIVE


# -- daily promotion --------------------------------------------------------


def test_daily_promotes_strong_candidates(scheduler):
    sched, knowledge = scheduler
    candidate = make_candidate(
        "Learning Style", 95, evidence_age_days=1, evidence=3
    )
    knowledge.semantic.candidate_beliefs.append(candidate)

    summary = sched.run_daily(NOW)

    assert "Learning Style" in summary["promoted"]
    assert knowledge.find_belief("Learning Style") is not None


# -- weekly staleness ----------------------------------------------------------


def test_stale_belief_flagged(scheduler):
    sched, knowledge = scheduler
    belief = Belief("Learning Style", "learns by building", 95)
    belief.last_reinforced_at = days_ago(45)
    knowledge.add_belief(belief)

    summary = sched.run_weekly(NOW)

    assert belief.status == "needs_confirmation"
    assert "Learning Style" in summary["flagged"]
    assert any("Flagged stale" in entry for entry in belief.history)


def test_fresh_belief_not_flagged(scheduler):
    sched, knowledge = scheduler
    belief = Belief("Learning Style", "learns by building", 95)
    belief.last_reinforced_at = days_ago(5)
    knowledge.add_belief(belief)

    summary = sched.run_weekly(NOW)

    assert belief.status == "stable"
    assert summary["flagged"] == []


def test_new_evidence_restores_stable(scheduler):
    sched, knowledge = scheduler
    belief = Belief("Learning Style", "learns by building", 95)
    belief.last_reinforced_at = days_ago(45)
    knowledge.add_belief(belief)

    sched.run_weekly(NOW)
    assert belief.status == "needs_confirmation"

    belief.add_evidence(make_observation())

    assert belief.status == "stable"


def test_weekly_persists_flags(scheduler, store, matcher):
    sched, knowledge = scheduler
    belief = Belief("Learning Style", "learns by building", 95)
    belief.last_reinforced_at = days_ago(45)
    knowledge.add_belief(belief)

    sched.run_weekly(NOW)

    fresh = KnowledgeSystem(matcher)
    store.load_into(fresh)

    assert (
        fresh.find_belief("Learning Style").status
        == "needs_confirmation"
    )


# -- inflation clamp -----------------------------------------------------


def test_daily_clamps_inflated_candidates(scheduler):
    sched, knowledge = scheduler

    # Born at the perception model's own confidence (the old bug):
    # one mention, yet 100%.
    inflated = make_candidate("Chess Interest", 100, 0, evidence=1)
    knowledge.semantic.candidate_beliefs.append(inflated)

    # A legitimately built-up candidate stays untouched.
    honest = make_candidate("Learning Style", 80, 0, evidence=2)
    knowledge.semantic.candidate_beliefs.append(honest)

    summary = sched.run_daily(now=NOW)

    assert inflated.confidence == 70  # entry 60 + 10 for its 1 evidence
    assert honest.confidence == 80
    assert "Chess Interest" in summary["clamped"]
    assert "Learning Style" not in summary["clamped"]


def test_clamp_respects_evidence_count(scheduler):
    sched, knowledge = scheduler

    candidate = make_candidate("Guitar", 100, 0, evidence=3)
    knowledge.semantic.candidate_beliefs.append(candidate)

    sched.run_daily(now=NOW)

    assert candidate.confidence == 90  # 60 + 3 * 10


def test_daily_archives_now_transient_candidates(scheduler):
    sched, knowledge = scheduler

    junk = make_candidate(
        "User agrees with the prior statement", 70, 0, evidence=1
    )
    real = make_candidate("Enjoys playing chess", 70, 0, evidence=1)
    knowledge.semantic.candidate_beliefs.extend([junk, real])

    summary = sched.run_daily(now=NOW)

    assert junk.status == "archived"
    assert real.status == "active"
    assert junk.title in summary["transient_archived"]
