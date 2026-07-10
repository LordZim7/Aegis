from aegis.core.belief_manager import BeliefManager
from aegis.core.models import Proposal

from conftest import make_observation


def make_proposal(confidence):
    return Proposal(
        target_belief="Learning Style",
        action="Increase Confidence",
        reason="test",
        observations=[make_observation()],
        confidence=confidence,
    )


def test_accepts_at_threshold():
    manager = BeliefManager()
    accepted, rejected = manager.evaluate([make_proposal(70)])

    assert len(accepted) == 1
    assert not rejected
    assert accepted[0].status == Proposal.ACCEPTED


def test_accepts_above_threshold():
    manager = BeliefManager()
    accepted, rejected = manager.evaluate([make_proposal(80)])

    assert len(accepted) == 1
    assert not rejected


def test_rejects_below_threshold():
    manager = BeliefManager()
    accepted, rejected = manager.evaluate([make_proposal(40)])

    assert not accepted
    assert len(rejected) == 1
    assert rejected[0].status == Proposal.REJECTED


def test_mixed_batch():
    manager = BeliefManager()
    accepted, rejected = manager.evaluate(
        [make_proposal(90), make_proposal(50), make_proposal(75)]
    )

    assert len(accepted) == 2
    assert len(rejected) == 1
