"""The cognitive cycle: the spine of Aegis.

process(experience):
    store -> perceive (provider) -> observe -> reason (mechanical) ->
    evaluate (belief manager) -> reinforce candidates -> reflect
    (promotion) -> persist.

No layer skips another, and the provider never touches beliefs directly.
"""

from aegis.core.belief_filter import filter_proposals
from aegis.core.belief_manager import BeliefManager
from aegis.core.models import Belief, CandidateBelief, Observation
from aegis.core.reasoning import ReasoningEngine
from aegis.core.reflection import ReflectionEngine


class CognitiveCycle:

    # Where a brand-new candidate starts BEFORE its first evidence is
    # counted. The perception model's confidence only gates whether a
    # proposal is accepted — it never becomes the candidate's own
    # confidence (the architecture determines truth, not the LLM).
    # entry 60 + 10 for the first observation = 70; each further mention
    # adds 10, so promotion (90 + 2 evidence) needs three real mentions.
    CANDIDATE_ENTRY_CONFIDENCE = 60

    def __init__(
        self,
        mind,
        provider,
        memory_store=None,
        candidate_entry_confidence=CANDIDATE_ENTRY_CONFIDENCE,
    ):
        self.mind = mind
        self.provider = provider
        self.memory_store = memory_store
        self.candidate_entry_confidence = candidate_entry_confidence

        self.reasoning = ReasoningEngine()
        self.reflection = ReflectionEngine()
        self.manager = BeliefManager()

    def process(self, experience):
        knowledge = self.mind.knowledge

        knowledge.add_experience(experience)

        analysis = self.provider.analyse(experience)
        observation = Observation(experience=experience, analysis=analysis)

        knowledge.add_observation(observation)

        proposals = self.reasoning.run([observation])

        # Transient titles (bugs, debugging, inquiries...) never enter
        # long-term memory — they stay recorded as rejected proposals.
        proposals, transient = filter_proposals(proposals)

        for proposal in transient:
            proposal.reject()

        accepted, rejected = self.manager.evaluate(proposals)
        rejected = rejected + transient

        for proposal in accepted:
            existing = knowledge.find_candidate(proposal.target_belief)

            if existing:
                existing.add_evidence(observation)
            else:
                candidate = CandidateBelief(
                    title=proposal.target_belief,
                    understanding=proposal.reason,
                    confidence=self.candidate_entry_confidence,
                )
                candidate.add_evidence(observation)
                knowledge.add_candidate(candidate)

        reflection_accepted, reflection_rejected = self.reflect()

        if self.memory_store:
            self.memory_store.save_cycle(
                experience=experience,
                observation=observation,
                proposals=(
                    accepted
                    + rejected
                    + reflection_accepted
                    + reflection_rejected
                ),
                candidates=knowledge.semantic.candidate_beliefs,
                beliefs=knowledge.semantic.beliefs,
            )

        return {
            "observation": observation,
            "accepted": accepted,
            "rejected": rejected,
            "reflection_accepted": reflection_accepted,
            "reflection_rejected": reflection_rejected,
        }

    def reflect(self):
        knowledge = self.mind.knowledge

        proposals = self.reflection.run(
            knowledge.semantic.candidate_beliefs,
            knowledge.semantic.beliefs,
        )

        accepted, rejected = self.manager.evaluate(proposals)

        for proposal in accepted:
            if knowledge.find_belief(proposal.target_belief):
                continue

            candidate = knowledge.find_candidate(proposal.target_belief)

            if not candidate:
                continue

            belief = Belief(
                title=candidate.title,
                understanding=candidate.understanding,
                confidence=candidate.confidence,
            )
            belief.evidence = list(candidate.evidence)
            belief.add_history(
                "Promoted from candidate belief by Reflection Engine."
            )

            knowledge.add_belief(belief)
            candidate.status = CandidateBelief.PROMOTED

            if self.memory_store:
                self.memory_store.record_belief_confidence(
                    belief.title,
                    belief.confidence,
                    "Promoted from candidate belief by Reflection"
                    " Engine",
                )

        return accepted, rejected
