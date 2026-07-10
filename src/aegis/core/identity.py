"""Identity is not stored — it emerges from the current belief set
(Principle 7). This generator reads the mind and reports; it never
persists anything.

Traits are derived mechanically: a trait activates when stable beliefs
match its keyword group (config/identity_traits.json). "Enjoys strategy
games" → Strategic Thinker. Never manually assigned; always recomputed.
"""


def derive_traits(beliefs, traits_map):
    """Trait labels earned by the current stable beliefs."""
    traits = []

    for trait, keywords in traits_map.items():
        matches = 0

        for belief in beliefs:
            if belief.status == "retracted":
                continue

            text = f"{belief.title} {belief.understanding}".lower()

            if any(keyword.lower() in text for keyword in keywords):
                matches += 1

        if matches >= 1:
            traits.append(trait)

    return traits


class IdentityGenerator:

    def __init__(self, traits_map=None):
        self.traits_map = traits_map or {}

    def generate(self, mind):
        knowledge = mind.knowledge
        lines = []

        lines.append("Identity Report")
        lines.append("---------------")
        lines.append(
            f"Experiences : {len(knowledge.working.experiences)}"
        )
        lines.append(
            f"Observations: {len(knowledge.working.observations)}"
        )
        lines.append(
            f"Candidates  : {len(knowledge.active_candidates())}"
        )
        lines.append(f"Beliefs     : {len(knowledge.semantic.beliefs)}")
        lines.append("")

        if not knowledge.semantic.beliefs:
            lines.append("No identity can be generated yet.")
            lines.append(
                "Beliefs form gradually as evidence accumulates."
            )
            return "\n".join(lines)

        traits = derive_traits(
            knowledge.semantic.beliefs, self.traits_map
        )

        if traits:
            lines.append("Emergent traits:")

            for trait in traits:
                lines.append(f"- {trait}")

            lines.append("")

        lines.append("Current understanding:")

        for belief in knowledge.semantic.beliefs:
            if belief.status == "retracted":
                continue

            marker = ""

            if belief.status == "needs_confirmation":
                marker = " (awaiting confirmation)"

            lines.append(
                f"- {belief.title}: {belief.understanding} "
                f"[{belief.confidence}%]{marker}"
            )

        candidates = knowledge.active_candidates()

        if candidates:
            lines.append("")
            lines.append("Forming (candidate beliefs):")

            for candidate in candidates:
                lines.append(
                    f"- {candidate.title} [{candidate.confidence}%, "
                    f"{len(candidate.evidence)} evidence]"
                )

        return "\n".join(lines)
