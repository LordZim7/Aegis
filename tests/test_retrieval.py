from aegis.core.models import Belief, CandidateBelief, Experience
from aegis.memory.retrieval import KeywordRetriever, Retriever

from conftest import make_observation


def test_retriever_is_the_plug_point():
    assert issubclass(KeywordRetriever, Retriever)


def test_finds_experience_by_keyword(knowledge):
    knowledge.add_experience(
        Experience("I started learning woodworking this weekend")
    )

    results = knowledge.retrieve("woodworking")

    assert results
    assert results[0]["type"] == "experience"
    assert "woodworking" in results[0]["summary"]


def test_stable_belief_outranks_experience(knowledge):
    knowledge.add_experience(
        Experience("Gavin learns best by building projects")
    )

    belief = Belief(
        "Learning Style",
        "Gavin learns best by building projects",
        confidence=95,
    )
    knowledge.add_belief(belief)

    results = knowledge.retrieve("how does Gavin learn best")

    assert results[0]["type"] == "stable_belief"


def test_archived_candidates_excluded(knowledge):
    candidate = CandidateBelief(
        "Learning Style", "Gavin likes project learning", confidence=50
    )
    candidate.status = "archived"
    knowledge.semantic.candidate_beliefs.append(candidate)

    results = knowledge.retrieve("project learning style")

    assert all(r["type"] != "candidate_belief" for r in results)


def test_no_terms_returns_empty(knowledge):
    knowledge.add_experience(Experience("something happened"))

    assert knowledge.retrieve("a an the") == []


def test_limit_respected(knowledge):
    for index in range(10):
        knowledge.add_experience(
            Experience(f"note about woodworking number {index}")
        )

    results = knowledge.retrieve("woodworking", limit=4)

    assert len(results) == 4


def test_observation_bias_outranks_experience(knowledge):
    knowledge.add_experience(
        Experience("Gavin loves project based learning")
    )
    knowledge.add_observation(make_observation())

    results = knowledge.retrieve("project based learning")

    assert results[0]["type"] == "observation"
