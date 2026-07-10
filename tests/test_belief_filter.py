from aegis.core.belief_filter import filter_proposals, is_transient
from aegis.core.models import Proposal

from conftest import make_observation


def test_transient_titles_detected():
    for title in [
        "Code Has Bugs",
        "Needs Debugging",
        "Project metadata inquiry",
        "Understanding Test Frameworks",
        "Insufficient Details",
        "Error Handling Request",
        "Current Task Progress",
    ]:
        assert is_transient(title), title


def test_persistent_titles_kept():
    for title in [
        "Learning Style",
        "Gavin's Age",
        "Career Goals",
        "Project Aegis Development",
        "Continuous Learning",
    ]:
        assert not is_transient(title), title


def make_proposal(title):
    return Proposal(
        target_belief=title,
        action="Increase Confidence",
        reason="test",
        observations=[make_observation()],
        confidence=80,
    )


def test_filter_splits_proposals():
    proposals = [
        make_proposal("Learning Style"),
        make_proposal("Code Has Bugs"),
    ]

    persistent, transient = filter_proposals(proposals)

    assert [p.target_belief for p in persistent] == ["Learning Style"]
    assert [p.target_belief for p in transient] == ["Code Has Bugs"]


def test_cycle_rejects_transient_beliefs(matcher):
    from aegis.core.cognitive_cycle import CognitiveCycle
    from aegis.core.mind import Mind
    from aegis.core.models import Experience, ObservationAnalysis
    from aegis.providers.mock_provider import MockProvider

    class NoisyProvider(MockProvider):
        def analyse(self, experience):
            return ObservationAnalysis(
                topic="Coding",
                summary="code stuff",
                reason="test",
                confidence=90,
                importance="Medium",
                possible_beliefs=["Code Has Bugs", "Learning Style"],
            )

    mind = Mind(matcher)
    cycle = CognitiveCycle(mind, NoisyProvider(None))

    report = cycle.process(Experience("my code has bugs again"))

    candidate_titles = [
        c.title for c in mind.knowledge.active_candidates()
    ]
    assert candidate_titles == ["Learning Style"]

    rejected_titles = [p.target_belief for p in report["rejected"]]
    assert "Code Has Bugs" in rejected_titles
