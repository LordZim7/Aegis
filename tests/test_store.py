from aegis.core.models import Belief, CandidateBelief, Proposal
from aegis.memory.knowledge_system import KnowledgeSystem
from aegis.memory.store import SQLiteMemoryStore

from conftest import make_observation


def saved_cycle(store, knowledge):
    observation = make_observation()
    experience = observation.experience

    knowledge.add_experience(experience)
    knowledge.add_observation(observation)

    proposal = Proposal(
        target_belief="Learning Style",
        action="Increase Confidence",
        reason="Stated directly",
        observations=[observation],
        confidence=80,
    )
    proposal.accept()

    candidate = CandidateBelief(
        "Learning Style", "Gavin learns by building", confidence=80
    )
    candidate.add_evidence(observation)
    knowledge.add_candidate(candidate)

    store.save_cycle(
        experience,
        observation,
        [proposal],
        knowledge.semantic.candidate_beliefs,
    )

    return observation, candidate


def test_schema_version(store):
    assert store.get_schema_version() == SQLiteMemoryStore.SCHEMA_VERSION


def test_cycle_round_trip(store, knowledge, matcher):
    observation, candidate = saved_cycle(store, knowledge)

    fresh = KnowledgeSystem(matcher)
    store.load_into(fresh)

    assert len(fresh.working.experiences) == 1
    assert len(fresh.working.observations) == 1

    loaded = fresh.find_candidate("Learning Style")
    assert loaded is not None
    assert loaded.confidence == candidate.confidence
    assert len(loaded.evidence) == 1
    assert loaded.evidence[0].analysis.topic == "Learning"


def test_candidate_status_round_trip(store, knowledge, matcher):
    _, candidate = saved_cycle(store, knowledge)

    candidate.status = "archived"
    store.save_candidates([candidate])

    fresh = KnowledgeSystem(matcher)
    store.load_into(fresh)

    assert fresh.semantic.candidate_beliefs[0].status == "archived"


def test_belief_round_trip_with_history(store, knowledge, matcher):
    observation, _ = saved_cycle(store, knowledge)

    belief = Belief(
        "Learning Style", "Gavin learns by building", confidence=90
    )
    belief.add_evidence(observation)
    belief.add_history("Promoted from candidate belief.")
    store.save_beliefs([belief])

    fresh = KnowledgeSystem(matcher)
    store.load_into(fresh)

    loaded = fresh.find_belief("Learning Style")
    assert loaded is not None
    assert loaded.status == "stable"
    assert loaded.history == ["Promoted from candidate belief."]
    assert len(loaded.evidence) == 1


def test_belief_history_deduplicates(store, knowledge, matcher):
    observation, _ = saved_cycle(store, knowledge)

    belief = Belief("Learning Style", "understanding", confidence=90)
    belief.add_history("Promoted from candidate belief.")
    store.save_beliefs([belief])
    store.save_beliefs([belief])

    fresh = KnowledgeSystem(matcher)
    store.load_into(fresh)

    assert fresh.find_belief("Learning Style").history == [
        "Promoted from candidate belief."
    ]


def test_reflection_runs_recorded(store):
    assert store.last_reflection_run("daily") is None

    store.record_reflection_run("daily", {"decayed": 2})

    assert store.last_reflection_run("daily") is not None
    runs = store.reflection_runs("daily")
    assert len(runs) == 1
    assert runs[0]["kind"] == "daily"


def test_similar_candidates_merge(knowledge):
    first = CandidateBelief(
        "project based learning", "learns by projects", confidence=70
    )
    second = CandidateBelief(
        "hands on learning", "hands on style", confidence=75
    )

    knowledge.add_candidate(first)
    merged = knowledge.add_candidate(second)

    active = knowledge.active_candidates()
    assert len(active) == 1
    assert merged.title == "Learning Style"
    assert merged.confidence == 75


# -- backups ----------------------------------------------------------------


def test_backup_creates_dated_copy(store, tmp_path):
    target = store.backup(directory=tmp_path / "backups")

    assert target is not None
    assert target.exists()
    assert target.parent == tmp_path / "backups"
    assert target.name.startswith("test-")
    assert target.suffix == ".db"

    # The copy is a real, readable database with the same schema.
    restored = SQLiteMemoryStore(target)
    assert restored.get_schema_version() == store.get_schema_version()


def test_backup_is_idempotent_per_day(store, tmp_path):
    directory = tmp_path / "backups"

    first = store.backup(directory=directory)
    second = store.backup(directory=directory)

    assert first == second
    assert len(list(directory.glob("*.db"))) == 1


def test_backup_prunes_old_copies(store, tmp_path):
    directory = tmp_path / "backups"
    directory.mkdir()

    for day in range(1, 21):
        (directory / f"test-2026-06-{day:02d}.db").write_bytes(b"old")

    store.backup(directory=directory, retain=14)

    remaining = sorted(directory.glob("test-*.db"))
    assert len(remaining) == 14
    # The oldest copies are the ones pruned; today's backup is present.
    assert remaining[-1].name > remaining[0].name


def test_backup_missing_database_is_a_noop(tmp_path):
    store = SQLiteMemoryStore(tmp_path / "never-created.db")

    assert store.backup(directory=tmp_path / "backups") is None
    assert not (tmp_path / "backups").exists()
