"""The belief manager: the single component allowed to accept or reject
proposals (DD-006). Thinking is done elsewhere; only decisions live here.
"""

MINIMUM_CONFIDENCE = 70


class BeliefManager:

    def __init__(self, minimum_confidence=MINIMUM_CONFIDENCE):
        self.minimum_confidence = minimum_confidence

    def evaluate(self, proposals):
        accepted = []
        rejected = []

        for proposal in proposals:
            if proposal.confidence >= self.minimum_confidence:
                proposal.accept()
                accepted.append(proposal)
            else:
                proposal.reject()
                rejected.append(proposal)

        return accepted, rejected
