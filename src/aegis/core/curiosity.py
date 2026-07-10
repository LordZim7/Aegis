"""The Curiosity Engine (Stage 2) — interview, never interrogate.

When Aegis notices a potentially important topic it doesn't understand
yet (one mention, little evidence), it opens an investigation and earns
understanding by asking AT MOST one natural follow-up per turn, only
while the user is engaging. The user always steers: an abandon phrase
("never mind", "anyway", "let's talk about something else") or simply
ignoring the question closes the thread immediately.

All decisions here are mechanical. The LLM only phrases the chosen
question naturally inside its reply.
"""

import json
import re

from aegis.core.evidence import Evidence
from aegis.core.models import utc_now

ABANDON_PHRASES = [
    "never mind",
    "nevermind",
    "anyway",
    "let's talk about something else",
    "lets talk about something else",
    "talk about something else",
    "change the subject",
    "stop asking",
    "drop it",
    "moving on",
]

QUESTION_TEMPLATES = {
    "Gaming": [
        "What kinds of games do you usually enjoy?",
        "What do you enjoy most about those games?",
        "Are you more casual or competitive about it?",
    ],
    "learning_mention": [
        "What made you want to pick that up?",
        "What's your goal with it?",
        "How is it going so far?",
    ],
    "project_mention": [
        "What are you building it for?",
        "How far along are you?",
        "What's been the hardest part so far?",
    ],
    "generic": [
        "What do you enjoy most about that?",
        "How did you get into it?",
        "How long have you been at it?",
    ],
}


class Investigation:

    OPEN = "open"
    RESOLVED = "resolved"
    ABANDONED = "abandoned"
    CONSOLIDATED = "consolidated"

    def __init__(
        self,
        topic,
        open_questions,
        confidence=30,
        status=OPEN,
    ):
        self.topic = topic
        self.open_questions = list(open_questions)
        self.confidence = confidence
        self.status = status
        self.asked_count = 0
        self.last_asked_at = None
        self.id = None

    @classmethod
    def from_row(cls, row):
        investigation = cls(
            topic=row["topic"],
            open_questions=json.loads(row["open_questions"]),
            confidence=row["confidence"],
            status=row["status"],
        )
        investigation.asked_count = row["asked_count"]
        investigation.last_asked_at = row["last_asked_at"]
        investigation.id = row["id"]
        return investigation


class CuriosityEngine:

    # Each substantive answer is worth a lot: an interview that earns
    # two engaged answers (30 + 30 + 30 = 90) reaches promotion-grade
    # confidence, matching the vision's gamer example.
    ANSWER_CONFIDENCE_BUMP = 30

    def __init__(self, store, config, owner="Gavin"):
        self.store = store
        self.config = config
        self.owner = owner

        # Session state for the one-question / user-steers rules.
        self.turn = 0
        self.last_asked_turn = None
        self.pending_topic = None

    # -- thresholds ------------------------------------------------------

    @property
    def min_evidence(self):
        return self.config.threshold("curiosity_min_evidence", 3)

    @property
    def max_questions(self):
        return self.config.threshold("curiosity_max_questions", 3)

    @property
    def resolve_evidence(self):
        return self.config.threshold("curiosity_resolve_evidence", 3)

    # -- the per-turn step -------------------------------------------------

    def process(self, message, evidence):
        """One conversational turn. Mutates investigations, links
        evidence, and returns ONE question to weave into the reply —
        or None. Extra answer-evidence it creates is appended to the
        given evidence list so the caller persists everything."""
        self.turn += 1

        if self._is_abandon(message):
            self._abandon_pending("user steered away")
            return None

        answered = self._record_answer_if_pending(message, evidence)
        engaged = self._notice(evidence)

        return self._next_question(answered, engaged)

    # -- abandon -----------------------------------------------------------

    def _is_abandon(self, message):
        lowered = message.lower()
        return any(phrase in lowered for phrase in ABANDON_PHRASES)

    def _abandon_pending(self, reason):
        if not self.pending_topic:
            return

        investigation = self._find(self.pending_topic)

        if investigation and investigation.status == Investigation.OPEN:
            investigation.status = Investigation.ABANDONED
            self.store.save_investigation(investigation)

        self.pending_topic = None

    # -- answers -------------------------------------------------------------

    def _record_answer_if_pending(self, message, evidence):
        """If we asked a question last turn, this message answers it —
        unless the user asked something themselves."""
        if (
            self.pending_topic is None
            or self.last_asked_turn != self.turn - 1
        ):
            return None

        if message.strip().endswith("?"):
            # The user asked their own question; don't force it into
            # the investigation, and don't count it as ignoring us.
            return None

        investigation = self._find(self.pending_topic)

        if (
            investigation is None
            or investigation.status != Investigation.OPEN
        ):
            self.pending_topic = None
            return None

        answer = Evidence(
            key="answer",
            value=message[:160],
            kind="answer",
            speaker=self.owner,
            supporting_text=message,
            confidence=90,
            investigation_id=investigation.id,
        )
        evidence.append(answer)

        # Mention evidence in the same message belongs to this
        # investigation too ("Mostly WoW and CK3").
        for item in evidence:
            if item.kind == "mention" and item.investigation_id is None:
                item.investigation_id = investigation.id

        investigation.confidence = min(
            investigation.confidence + self.ANSWER_CONFIDENCE_BUMP,
            100,
        )

        linked = self._linked_count(investigation, evidence)

        if linked >= self.resolve_evidence:
            investigation.status = Investigation.RESOLVED
            self.pending_topic = None

        self.store.save_investigation(investigation)
        return investigation

    def _linked_count(self, investigation, pending_evidence):
        stored = len(self.store.load_evidence(investigation.id))
        unsaved = sum(
            1
            for item in pending_evidence
            if item.investigation_id == investigation.id
            and item.id is None
        )
        return stored + unsaved

    # -- noticing new topics ---------------------------------------------------

    MENTION_CONFIDENCE_BUMP = 10

    def _notice(self, evidence):
        """Open investigations for genuinely new thin topics, and when
        an already-open topic RESURFACES (this session or a later one),
        fold the mention into its case file and resume the interview.
        Returns the investigation the user engaged with, if any."""
        engaged = None

        for item in evidence:
            if item.kind != "mention":
                continue

            if item.investigation_id is not None:
                # Already part of an ongoing investigation (e.g. it
                # arrived inside an answer) — don't open another.
                continue

            topic = item.topic()
            existing = self._find(topic)

            if existing is not None:
                if existing.status == Investigation.OPEN:
                    # Topic resurfaced — evidence joins the case file
                    # and the thread may continue across sessions.
                    item.investigation_id = existing.id
                    existing.confidence = min(
                        existing.confidence
                        + self.MENTION_CONFIDENCE_BUMP,
                        100,
                    )

                    if self._linked_count(
                        existing, evidence
                    ) >= self.resolve_evidence:
                        existing.status = Investigation.RESOLVED

                    self.store.save_investigation(existing)

                    if existing.status == Investigation.OPEN:
                        engaged = existing

                continue  # resolved/abandoned topics never reopen

            if self.store.evidence_count_for_topic(topic) >= (
                self.min_evidence
            ):
                continue  # already understood well enough

            investigation = Investigation(
                topic=topic,
                open_questions=self._questions_for(item, topic),
            )
            self.store.save_investigation(investigation)
            item.investigation_id = investigation.id

        return engaged

    def _questions_for(self, item, topic):
        if topic in QUESTION_TEMPLATES:
            questions = QUESTION_TEMPLATES[topic]
        elif item.key in QUESTION_TEMPLATES:
            questions = QUESTION_TEMPLATES[item.key]
        else:
            questions = QUESTION_TEMPLATES["generic"]

        return [q.replace("{topic}", topic) for q in questions]

    # -- choosing the one question ------------------------------------------------

    def _next_question(self, answered, engaged=None):
        """At most one question per turn; keep interviewing only while
        the user engages (an unanswered question ends the thread)."""
        asked_last_turn = self.last_asked_turn == self.turn - 1

        if asked_last_turn and answered is None and engaged is None:
            # The user ignored the question — curiosity is an
            # opportunity, never an obligation.
            self._abandon_pending("question ignored")
            return None

        investigation = None

        if answered is not None and answered.status == (
            Investigation.OPEN
        ):
            investigation = answered
        elif engaged is not None:
            # The user brought the topic back up — resume the
            # interview, even across sessions.
            investigation = engaged
        else:
            investigation = self._newest_open()

        if investigation is None:
            self.pending_topic = None
            return None

        if investigation.asked_count >= self.max_questions:
            self.pending_topic = None
            return None

        if not investigation.open_questions:
            self.pending_topic = None
            return None

        question = investigation.open_questions.pop(0)
        investigation.asked_count += 1
        investigation.last_asked_at = utc_now()
        self.store.save_investigation(investigation)

        self.last_asked_turn = self.turn
        self.pending_topic = investigation.topic

        return question

    def _newest_open(self):
        rows = self.store.load_investigations(
            status=Investigation.OPEN
        )

        if not rows:
            return None

        # Newest first; only volunteer questions about topics raised
        # this turn (created id == max) — no nagging about old threads.
        newest = Investigation.from_row(rows[-1])

        if newest.asked_count == 0:
            return newest

        if newest.topic == self.pending_topic:
            return newest

        return None

    def _find(self, topic):
        for row in self.store.load_investigations():
            if row["topic"].lower() == topic.lower():
                return Investigation.from_row(row)

        return None

    def close_topic(self, topic):
        """The user denied interest in this topic — any open
        investigation into it ends immediately."""
        investigation = self._find(topic)

        if investigation and investigation.status == Investigation.OPEN:
            investigation.status = Investigation.ABANDONED
            self.store.save_investigation(investigation)

            if self.pending_topic == investigation.topic:
                self.pending_topic = None

    # -- introspection ------------------------------------------------------------

    def open_investigations(self):
        return [
            Investigation.from_row(row)
            for row in self.store.load_investigations(
                status=Investigation.OPEN
            )
        ]
