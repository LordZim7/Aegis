from aegis.core.cognitive_cycle import CognitiveCycle
from aegis.core.mind import Mind
from aegis.core.models import Experience
from aegis.providers.mock_provider import MockProvider


class FakeConfig:
    def model_for(self, role="default", provider=None):
        return "mock-model"


def make_cycle(matcher, store=None):
    mind = Mind(matcher)
    provider = MockProvider(FakeConfig())
    return mind, CognitiveCycle(mind, provider, memory_store=store)


def test_experience_becomes_candidate(matcher):
    mind, cycle = make_cycle(matcher)

    report = cycle.process(
        Experience("I love to learn by building things")
    )

    assert len(report["accepted"]) == 1
    candidates = mind.knowledge.active_candidates()
    assert len(candidates) == 1
    assert candidates[0].title == "Learning Style"
    # Architecture-owned entry (60) + 10 for the first evidence. The
    # perception model's own confidence never becomes the candidate's —
    # it only gated the proposal's acceptance.
    assert candidates[0].confidence == 70
    assert len(candidates[0].evidence) == 1


def test_low_confidence_rejected(matcher):
    mind, cycle = make_cycle(matcher)

    report = cycle.process(Experience("nice weather today"))

    assert not report["accepted"]
    assert not mind.knowledge.active_candidates()


def test_repeated_evidence_promotes_to_belief(matcher):
    """Beliefs build gradually: 70 after the first mention, 80, then 90
    with three pieces of evidence — only then does reflection promote.
    Two mentions are never enough, however confident the model felt."""
    mind, cycle = make_cycle(matcher)

    cycle.process(Experience("I learn best by doing projects"))
    report = cycle.process(Experience("I really learn from building"))

    assert not report["reflection_accepted"]
    assert mind.knowledge.find_belief("Learning Style") is None
    assert mind.knowledge.active_candidates()[0].confidence == 80

    report = cycle.process(Experience("I learn most from hands-on work"))

    assert report["reflection_accepted"]
    belief = mind.knowledge.find_belief("Learning Style")
    assert belief is not None
    assert len(belief.evidence) == 3
    assert belief.confidence == 90
    assert belief.history == [
        "Promoted from candidate belief by Reflection Engine."
    ]

    # promoted candidate leaves the active pool
    assert not mind.knowledge.active_candidates()


def test_no_double_promotion(matcher):
    mind, cycle = make_cycle(matcher)

    for _ in range(4):
        cycle.process(Experience("I learn by building projects"))

    beliefs = [
        b
        for b in mind.knowledge.semantic.beliefs
        if b.title == "Learning Style"
    ]
    assert len(beliefs) == 1


def test_cycle_persists(matcher, store):
    mind, cycle = make_cycle(matcher, store)

    cycle.process(Experience("I learn by building projects"))
    cycle.process(Experience("learning through projects again"))
    cycle.process(Experience("projects are how I learn"))

    from aegis.memory.knowledge_system import KnowledgeSystem

    fresh = KnowledgeSystem(matcher)
    store.load_into(fresh)

    assert fresh.find_belief("Learning Style") is not None
    assert len(fresh.working.experiences) == 3


def test_provider_failure_still_records_experience(matcher):
    mind, _ = make_cycle(matcher)

    class BrokenProvider(MockProvider):
        def analyse(self, experience):
            raise RuntimeError("provider exploded")

    from aegis.providers.base import Provider

    class SafeBroken(Provider):
        def _chat(self, prompt, role="default"):
            raise RuntimeError("no server")

    cycle = CognitiveCycle(mind, SafeBroken(FakeConfig()))
    report = cycle.process(Experience("hello"))

    assert report["observation"].analysis.topic == "System"
    assert len(mind.knowledge.working.experiences) == 1
