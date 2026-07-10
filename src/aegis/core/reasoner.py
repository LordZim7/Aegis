"""The Reasoning Engine (Master Plan Phase 4).

Reasoning consumes memory but never owns it: given a question, the
Reasoner retrieves relevant memories, gathers the beliefs they point
to, detects conflicts among them, and draws a conclusion — every step
recorded in a ReasoningTrace so the decision is explainable and
auditable (reasoning_log).

The LLM may PHRASE the conclusion from the gathered memory; the
sources, conflicts, and confidence are computed mechanically. With no
LLM available the mechanical conclusion still stands.
"""

import re

from aegis.core.models import utc_now


class ReasoningTrace:

    def __init__(self, question):
        self.question = question
        self.sources = []      # memories consulted
        self.conflicts = []    # contradictions among them
        self.conclusion = ""
        self.confidence = 0
        self.steps = []        # human-readable reasoning steps
        self.created_at = utc_now()

    def step(self, text):
        self.steps.append(text)

    def as_dict(self):
        return {
            "question": self.question,
            "conclusion": self.conclusion,
            "confidence": self.confidence,
            "sources": self.sources,
            "conflicts": self.conflicts,
            "steps": self.steps,
            "created_at": self.created_at,
        }


DELIBERATIVE_PHRASES = [
    "what do you think",
    "what do you reckon",
    "do you think",
    "should i",
    "would you recommend",
    "help me decide",
    "what would you suggest",
    "is it a good idea",
    "whats your opinion",
    "what's your opinion",
]


def is_deliberative_question(message):
    lowered = message.lower()
    return any(
        phrase in lowered for phrase in DELIBERATIVE_PHRASES
    )


class Reasoner:

    CONFLICT_PENALTY = 20

    def __init__(
        self, knowledge, store, config, provider=None, owner="Gavin"
    ):
        self.knowledge = knowledge
        self.store = store
        self.config = config
        self.provider = provider
        self.owner = owner

    # -- the main act ------------------------------------------------------

    def reason(self, question, limit=6):
        """Reason about a question using ONLY what Aegis remembers.
        Returns a ReasoningTrace (always — even with empty memory)."""
        trace = ReasoningTrace(question)

        memories = self.knowledge.retrieve(question, limit=limit)
        trace.sources = memories
        trace.step(
            f"Retrieved {len(memories)} relevant memories for the "
            "question."
        )

        beliefs = self._beliefs_behind(memories)

        if beliefs:
            trace.step(
                "Grounded in stable beliefs: "
                + ", ".join(belief.title for belief in beliefs)
            )

        trace.conflicts = self._conflicts_among(beliefs)

        if trace.conflicts:
            trace.step(
                f"Found {len(trace.conflicts)} conflicting "
                "understanding(s) — confidence reduced."
            )

        trace.confidence = self._confidence(memories, trace.conflicts)
        trace.conclusion = self._conclude(question, memories, trace)

        if self.store:
            self.store.record_reasoning(trace)

        return trace

    # -- mechanics ------------------------------------------------------------

    def _beliefs_behind(self, memories):
        beliefs = []

        for memory in memories:
            if memory["type"] != "stable_belief":
                continue

            belief = self.knowledge.find_belief(memory["title"])

            if belief and belief.status != "retracted":
                beliefs.append(belief)

        return beliefs

    def _conflicts_among(self, beliefs):
        """Pairwise contradiction check among the beliefs in play:
        same subject, meaningfully different understanding."""
        conflicts = []
        matcher = self.knowledge.matcher

        for index, left in enumerate(beliefs):
            for right in beliefs[index + 1:]:
                if (
                    matcher.similarity(left.title, right.title) < 0.67
                ):
                    continue

                if matcher.normalize(
                    left.understanding
                ) == matcher.normalize(right.understanding):
                    continue

                conflicts.append(
                    {
                        "between": [left.title, right.title],
                        "detail": (
                            f"'{left.understanding}' vs "
                            f"'{right.understanding}'"
                        ),
                    }
                )

        return conflicts

    def _confidence(self, memories, conflicts):
        """Mechanical: the average confidence of the belief-grade
        sources, reduced per conflict. No sources -> 0."""
        graded = [
            memory["confidence"]
            for memory in memories
            if memory["type"] in ("stable_belief", "candidate_belief")
            and memory["confidence"]
        ]

        if not graded:
            return 0

        base = sum(graded) // len(graded)
        return max(0, base - self.CONFLICT_PENALTY * len(conflicts))

    def _conclude(self, question, memories, trace):
        mechanical = self._mechanical_conclusion(memories, trace)

        if not self.provider or not memories:
            return mechanical

        source_lines = "\n".join(
            f"- [{memory['type']}] {memory['title']}: "
            f"{memory['summary']}"
            for memory in memories
        )

        try:
            phrased = self.provider._chat(
                "You are the reasoning engine for Aegis. Answer the "
                "question in ONE or TWO sentences using ONLY the "
                "memories below - never invent facts. If the memories "
                "don't answer it, say what is missing.\n"
                f"Question from {self.owner}: {question}\n"
                f"Memories:\n{source_lines}",
                role="reflection",
            ).strip()
        except Exception:
            return mechanical

        if not phrased or len(phrased) > 500:
            return mechanical

        trace.step("Conclusion phrased by the reflection model.")
        return phrased

    def _mechanical_conclusion(self, memories, trace):
        if not memories:
            trace.step("No relevant memories — cannot conclude.")
            return (
                "I don't have enough remembered evidence to reason "
                "about that yet."
            )

        top = memories[:3]
        lines = "; ".join(
            f"{memory['title']} — {memory['summary']}"
            for memory in top
        )
        return f"Based on what I remember: {lines}"

    # -- contradictions across the whole belief set ----------------------------

    @staticmethod
    def detect_contradictions(knowledge, matcher):
        """Belief-vs-candidate contradiction sweep used by daily
        reflection: flags stable beliefs challenged by a
        similar-subject candidate with a different understanding."""
        flagged = []

        for belief in knowledge.semantic.beliefs:
            if belief.status == "retracted":
                continue

            for candidate in knowledge.active_candidates():
                if not matcher.matches(candidate, belief.title):
                    continue

                if matcher.normalize(
                    candidate.understanding
                ) == matcher.normalize(belief.understanding):
                    continue

                if belief.status != "needs_confirmation":
                    belief.status = "needs_confirmation"
                    belief.add_history(
                        "Possible contradiction with candidate "
                        f"'{candidate.title}' — awaiting confirmation."
                    )
                    flagged.append(belief.title)

        return flagged
