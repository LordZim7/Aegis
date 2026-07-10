"""The reasoning engine: turns observations into proposals.

Purely mechanical — no LLM. Reasoning engines think; the belief manager
decides (Principle 11). possible_beliefs from perception is the only
bridge into the belief system.
"""

from aegis.core.models import Proposal


class ReasoningEngine:

    def run(self, observations):
        proposals = []

        for observation in observations:
            for belief_title in observation.analysis.possible_beliefs:
                proposals.append(
                    Proposal(
                        target_belief=belief_title,
                        action="Increase Confidence",
                        reason=observation.analysis.reason,
                        observations=[observation],
                        confidence=observation.analysis.confidence,
                    )
                )

        return proposals
