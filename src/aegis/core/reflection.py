"""Immediate reflection: proposes promoting well-evidenced candidates to
stable beliefs. Runs on every cognitive cycle. Produces proposals rather
than mutating beliefs directly (DD-005).
"""

from aegis.core.models import Proposal

MINIMUM_PROMOTION_CONFIDENCE = 90
MINIMUM_PROMOTION_EVIDENCE = 2


class ReflectionEngine:

    def __init__(
        self,
        promotion_confidence=MINIMUM_PROMOTION_CONFIDENCE,
        promotion_evidence=MINIMUM_PROMOTION_EVIDENCE,
    ):
        self.promotion_confidence = promotion_confidence
        self.promotion_evidence = promotion_evidence

    def run(self, candidates, beliefs):
        existing_titles = {belief.title.lower() for belief in beliefs}
        proposals = []

        for candidate in candidates:
            if candidate.status != "active":
                continue

            if candidate.title.lower() in existing_titles:
                continue

            if (
                candidate.confidence >= self.promotion_confidence
                and len(candidate.evidence) >= self.promotion_evidence
            ):
                proposals.append(
                    Proposal(
                        target_belief=candidate.title,
                        action="Promote Candidate Belief",
                        reason=(
                            "Candidate belief has "
                            f"{len(candidate.evidence)} supporting "
                            "observations and "
                            f"{candidate.confidence}% confidence."
                        ),
                        observations=list(candidate.evidence),
                        confidence=candidate.confidence,
                        source="Reflection Engine",
                    )
                )

        return proposals
