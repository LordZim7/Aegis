"""Belief revision: evidence for and against, applied mechanically.

Positive evidence reinforces matching beliefs (+reinforce bump, restores
a doubted belief to stable). Negative evidence weakens them (-penalty);
below the retract threshold — or on a direct denial of a keyed fact —
the belief is RETRACTED: excluded from conversation, retrieval, and
identity, but never deleted (full history and confidence trail remain,
per Principle 8).

A retracted belief only comes back if the user explicitly re-states it
(the fact fast-path restores it at full confidence).
"""

from aegis.core.models import Belief, utc_now

# Fact keys map straight to their belief titles (mirrors facts.py).
_KEY_TITLES = {
    "age": "{owner}'s Age",
    "name": "{owner}'s Name",
    "children": "{owner}'s Children",
    "home": "{owner}'s Home",
}


class BeliefReviser:

    def __init__(self, knowledge, store, config, owner="Gavin"):
        self.knowledge = knowledge
        self.store = store
        self.config = config
        self.owner = owner

    @property
    def penalty(self):
        return self.config.threshold("negative_evidence_penalty", 30)

    @property
    def reinforce_bump(self):
        return self.config.threshold("positive_evidence_bump", 5)

    @property
    def retract_below(self):
        return self.config.threshold("retract_confidence", 50)

    # -- entry point -------------------------------------------------------

    def apply(self, evidence_list):
        """Apply this turn's evidence to existing beliefs. Returns
        memory-action descriptions of what actually changed."""
        actions = []

        for evidence in evidence_list:
            if evidence.polarity == "negative":
                actions.extend(self._apply_negative(evidence))
            elif evidence.kind == "mention":
                actions.extend(self._apply_positive(evidence))

        return actions

    # -- negative ------------------------------------------------------------

    def _apply_negative(self, evidence):
        actions = []

        for belief in self._matching_beliefs(evidence):
            if belief.status == Belief.RETRACTED:
                continue

            direct_fact_denial = (
                evidence.kind == "denial"
                and self._title_for_key(evidence.key) is not None
            )

            if direct_fact_denial:
                # The user flatly denied an explicit fact — their
                # correction outranks the old record.
                belief.confidence = min(belief.confidence, 10)
                belief.retract(
                    f"{self.owner} directly denied it: "
                    f"\"{evidence.supporting_text}\""
                )
                actions.append(
                    f"Retracted belief: {belief.title} "
                    f"(you said: {evidence.value})"
                )
            else:
                belief.confidence = max(
                    0, belief.confidence - self.penalty
                )
                belief.add_history(
                    "Weakened by negative evidence: "
                    f"\"{evidence.supporting_text}\""
                )

                if belief.confidence < self.retract_below:
                    belief.retract(
                        "Confidence fell below the retraction "
                        "threshold after negative evidence."
                    )
                    actions.append(
                        f"Retracted belief: {belief.title} "
                        "(repeated evidence against it)"
                    )
                else:
                    actions.append(
                        f"Weakened belief: {belief.title} "
                        f"(now {belief.confidence}%)"
                    )

            self.store.record_belief_confidence(
                belief.title,
                belief.confidence,
                f"Negative evidence: {evidence.value}",
            )
            self.store.save_beliefs([belief])

        return actions

    # -- positive -------------------------------------------------------------

    def _apply_positive(self, evidence):
        """An organic mention of something Aegis already believes in
        gently reinforces it."""
        actions = []

        for belief in self._matching_beliefs(evidence):
            if belief.status == Belief.RETRACTED:
                continue

            was_doubted = belief.status == Belief.NEEDS_CONFIRMATION

            belief.confidence = min(
                belief.confidence + self.reinforce_bump, 100
            )
            belief.last_reinforced_at = utc_now()

            if was_doubted:
                belief.status = Belief.STABLE
                belief.add_history(
                    "Confirmed by fresh supporting evidence: "
                    f"\"{evidence.supporting_text}\""
                )
                actions.append(
                    f"Confirmed belief: {belief.title}"
                )

            self.store.record_belief_confidence(
                belief.title,
                belief.confidence,
                f"Reinforced by mention: {evidence.value}",
            )
            self.store.save_beliefs([belief])

        return actions

    # -- matching ---------------------------------------------------------------

    def _title_for_key(self, key):
        if key in _KEY_TITLES:
            return _KEY_TITLES[key].format(owner=self.owner)

        if key.startswith("pet_"):
            animal = key[len("pet_"):]
            return f"{self.owner}'s {animal.capitalize()}"

        return None

    def _matching_beliefs(self, evidence):
        """Beliefs this evidence speaks to: exact keyed-fact titles,
        or interest beliefs whose title/understanding mention the
        topic."""
        matches = []

        keyed_title = self._title_for_key(evidence.key)

        if keyed_title:
            belief = self.knowledge.find_belief(keyed_title)

            if belief:
                matches.append(belief)

            return matches

        topic = evidence.value.lower()

        for belief in self.knowledge.semantic.beliefs:
            text = f"{belief.title} {belief.understanding}".lower()

            if topic in text:
                matches.append(belief)

        return matches
