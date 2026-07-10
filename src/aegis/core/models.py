"""Core cognitive entities.

Information flows strictly upward through these types:
Experience -> Observation -> Proposal -> CandidateBelief -> Belief.
Experiences and observations are immutable records; beliefs change only
through the belief manager and reflection, and keep an append-only history.
"""

from datetime import datetime, timezone


def utc_now():
    return datetime.now(timezone.utc).isoformat()


class Experience:
    """A raw immutable record of something that happened."""

    def __init__(self, content, source="user"):
        self.content = content
        self.source = source
        self.created_at = utc_now()
        # .id is assigned by the memory store on first save.


class ObservationAnalysis:
    """The perception provider's structured reading of one experience.

    confidence is the provider's confidence in its own analysis (0-100).
    possible_beliefs is the only bridge from perception into the belief
    system: reasoning proposes nothing when it is empty.
    """

    def __init__(
        self,
        topic,
        summary,
        reason,
        confidence,
        importance,
        possible_beliefs,
    ):
        self.topic = topic
        self.summary = summary
        self.reason = reason
        self.confidence = confidence
        self.importance = importance
        self.possible_beliefs = list(possible_beliefs)


class Observation:
    """An analysed experience."""

    def __init__(self, experience, analysis):
        self.experience = experience
        self.analysis = analysis
        self.created_at = utc_now()
        # .id is assigned by the memory store on first save.


class Proposal:
    """The universal language of reasoning (DD-008).

    Every belief update originates from a proposal. Reasoning engines
    think; the belief manager decides.
    """

    PENDING = "Pending"
    ACCEPTED = "Accepted"
    REJECTED = "Rejected"

    def __init__(
        self,
        target_belief,
        action,
        reason,
        observations,
        confidence,
        source="Reasoning Engine",
    ):
        self.target_belief = target_belief
        self.action = action
        self.reason = reason
        self.observations = list(observations)
        self.confidence = confidence
        self.source = source
        self.status = self.PENDING

    def accept(self):
        self.status = self.ACCEPTED

    def reject(self):
        self.status = self.REJECTED


class CandidateBelief:
    """A tentative belief accumulating evidence before promotion.

    Confidence rises gradually (+increment per new observation, capped at
    100) — time is evidence. Candidates are archived, never deleted.
    """

    ACTIVE = "active"
    PROMOTED = "promoted"
    ARCHIVED = "archived"

    EVIDENCE_INCREMENT = 10
    MAX_CONFIDENCE = 100

    def __init__(self, title, understanding, confidence=0):
        self.title = title
        self.understanding = understanding
        self.confidence = confidence
        self.evidence = []
        self.aliases = []
        self.status = self.ACTIVE
        self.last_evidence_at = None

    def add_evidence(self, observation):
        self.evidence.append(observation)
        self.confidence = min(
            self.confidence + self.EVIDENCE_INCREMENT,
            self.MAX_CONFIDENCE,
        )
        self.last_evidence_at = utc_now()

    def add_alias(self, alias):
        normalized_existing = {a.lower() for a in self.aliases}

        if (
            alias.lower() != self.title.lower()
            and alias.lower() not in normalized_existing
        ):
            self.aliases.append(alias)

    def merge_from(self, other):
        self.add_alias(other.title)

        for alias in other.aliases:
            self.add_alias(alias)

        existing_ids = {id(item) for item in self.evidence}

        for observation in other.evidence:
            if id(observation) not in existing_ids:
                self.evidence.append(observation)

        self.confidence = max(self.confidence, other.confidence)

        if other.last_evidence_at and (
            not self.last_evidence_at
            or other.last_evidence_at > self.last_evidence_at
        ):
            self.last_evidence_at = other.last_evidence_at


class Belief:
    """A stable, promoted understanding with evidence and history.

    Beliefs are passive: only the belief manager and reflection may change
    them, and every change appends to history — nothing is overwritten
    silently.
    """

    STABLE = "stable"
    NEEDS_CONFIRMATION = "needs_confirmation"
    RETRACTED = "retracted"

    def __init__(self, title, understanding, confidence):
        self.title = title
        self.understanding = understanding
        self.confidence = confidence
        self.evidence = []
        self.history = []
        self.status = self.STABLE
        self.last_reinforced_at = utc_now()

    def add_evidence(self, observation):
        self.evidence.append(observation)
        self.last_reinforced_at = utc_now()

        # New supporting evidence restores a doubted belief, but a
        # retracted one stays retracted until explicitly re-stated.
        if self.status == self.NEEDS_CONFIRMATION:
            self.status = self.STABLE

    def retract(self, reason):
        self.status = self.RETRACTED
        self.add_history(f"Retracted: {reason}")

    def add_history(self, entry):
        self.history.append(entry)
