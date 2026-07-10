import pytest

from aegis.core.belief_matcher import BeliefMatcher
from aegis.core.models import Experience, Observation, ObservationAnalysis
from aegis.memory.knowledge_system import KnowledgeSystem
from aegis.memory.store import SQLiteMemoryStore

CANONICAL_TITLES = {
    "Learning Style": {
        "learning style",
        "learning preference",
        "project based learning",
        "hands on learning",
    },
    "Project Aegis Development": {
        "project aegis",
        "aegis development",
        "building aegis",
        "project aegis development",
    },
}


@pytest.fixture
def matcher():
    return BeliefMatcher(canonical_titles=CANONICAL_TITLES)


@pytest.fixture
def knowledge(matcher):
    return KnowledgeSystem(matcher)


@pytest.fixture
def store(tmp_path):
    store = SQLiteMemoryStore(tmp_path / "test.db")
    store.initialize()
    return store


def make_observation(
    content="Gavin loves project based learning",
    topic="Learning",
    summary="Gavin prefers building projects to learn",
    confidence=80,
    possible_beliefs=("Learning Style",),
):
    experience = Experience(content=content)
    analysis = ObservationAnalysis(
        topic=topic,
        summary=summary,
        reason="Stated directly by Gavin",
        confidence=confidence,
        importance="Medium",
        possible_beliefs=list(possible_beliefs),
    )
    return Observation(experience, analysis)


@pytest.fixture
def observation():
    return make_observation()
