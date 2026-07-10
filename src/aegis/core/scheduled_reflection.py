"""Scheduled reflection: the cognitive consolidation engine (DD-004).

No background daemons — run_due() is called once at startup and passes
run only when due (tracked in the reflection_runs table). Every pass is
deterministic given database state and the clock; an LLM may only
*suggest*, never decide (Principle 9).

Daily, in order:
1. attach stray evidence to open investigations by topic,
2. expire stale investigations (open too long with no progress),
3. SYNTHESIZE: resolved curiosity investigations become evidence-citing
   observations and candidate beliefs — this is where accumulated
   evidence turns into understanding the user never stated outright,
4. decay idle candidates, merge similar ones (matcher-gated), promote,
5. detect contradictions (matcher-similar titles, different
   understanding) and flag them for confirmation,
6. journal a full report of the work done.

Weekly: flag beliefs that have not been reinforced recently so Aegis can
confirm them gently in conversation.
"""

import json
from datetime import datetime, timezone

from aegis.core.curiosity import Investigation
from aegis.core.models import (
    Belief,
    CandidateBelief,
    Experience,
    Observation,
    ObservationAnalysis,
)
from aegis.core.reflection import ReflectionEngine


def _parse_timestamp(value):
    if not value:
        return None

    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)

    return parsed


class ReflectionScheduler:

    def __init__(
        self,
        store,
        knowledge,
        matcher,
        config,
        provider=None,
        owner="Gavin",
        traits_map=None,
    ):
        self.store = store
        self.knowledge = knowledge
        self.matcher = matcher
        self.config = config
        self.provider = provider
        self.owner = owner
        self.traits_map = traits_map or {}
        self.reflection = ReflectionEngine()

    # -- scheduling ----------------------------------------------------

    def run_due(self, now=None):
        now = now or datetime.now(timezone.utc)
        reports = []

        episodes = self._consolidate_episodes()

        if episodes:
            reports.append(
                {"kind": "episodes", "consolidated": episodes}
            )

        if self._daily_due(now):
            reports.append(self.run_daily(now))

        if self._weekly_due(now):
            reports.append(self.run_weekly(now))

        return reports

    def _consolidate_episodes(self):
        """Fold previous sessions' conversation into episodic memory —
        every startup, so shared history survives restarts."""
        from aegis.core.episodes import EpisodeConsolidator

        created = EpisodeConsolidator(
            self.store,
            self.config,
            provider=self.provider,
            owner=self.owner,
        ).consolidate()

        if created:
            self.knowledge.episodic.episodes = (
                self.store.load_episodes()
            )

        return created

    def _daily_due(self, now):
        last = _parse_timestamp(self.store.last_reflection_run("daily"))

        if last is None:
            return True

        return last.date() < now.date()

    def _weekly_due(self, now):
        last = _parse_timestamp(
            self.store.last_reflection_run("weekly")
        )

        if last is None:
            return True

        return (now - last).days >= 7

    # -- daily pass ------------------------------------------------------

    def run_daily(self, now=None):
        now = now or datetime.now(timezone.utc)

        evidence_processed = self._attach_stray_evidence()
        expired = self._expire_investigations(now)
        synthesized = self._synthesize_resolved()

        clamped = self._clamp_inflated_candidates()
        transient_archived = self._archive_transient_candidates()
        decayed = self._decay_candidates(now)
        merged = self._merge_candidates()
        promoted = self._promote_candidates()
        contradictions = self._detect_contradictions()

        identity_changed, traits = self._identity_changed()

        summary = {
            "kind": "daily",
            "clamped": clamped,
            "transient_archived": transient_archived,
            "decayed": decayed,
            "archived": [
                candidate.title
                for candidate in self.knowledge.semantic.candidate_beliefs
                if candidate.status == CandidateBelief.ARCHIVED
            ],
            "merged": merged,
            "promoted": promoted,
            "evidence_processed": evidence_processed,
            "investigations_completed": synthesized["completed"],
            "investigations_expired": expired,
            "observations_created": synthesized["observations"],
            "beliefs_promoted": promoted
            + synthesized["beliefs_promoted"],
            "beliefs_updated": synthesized["beliefs_updated"],
            "contradictions_found": contradictions,
            "identity_changed": identity_changed,
            "traits": traits,
        }

        self.store.save_candidates(
            self.knowledge.semantic.candidate_beliefs
        )
        self.store.save_beliefs(self.knowledge.semantic.beliefs)
        self.store.record_reflection_run(
            "daily", summary, run_at=now.isoformat()
        )
        self.store.record_journal("daily", summary)

        return summary

    # -- evidence consolidation ---------------------------------------------

    def _attach_stray_evidence(self):
        """Attach unlinked mention/answer evidence to a matching open
        investigation so nothing raw is lost."""
        open_by_topic = {
            row["topic"].lower(): row["id"]
            for row in self.store.load_investigations(
                status=Investigation.OPEN
            )
        }

        processed = 0

        for row in self.store.load_evidence():
            if row["investigation_id"] is not None:
                continue

            if row["kind"] not in ("mention", "answer"):
                continue

            value = row["value"].lower()

            for topic, investigation_id in open_by_topic.items():
                if topic in value or value in topic:
                    self._relink_evidence(row["id"], investigation_id)
                    processed += 1
                    break

        return processed

    def _relink_evidence(self, evidence_id, investigation_id):
        with self.store._connect() as connection:
            connection.execute(
                "UPDATE evidence SET investigation_id = ? WHERE id = ?",
                (investigation_id, evidence_id),
            )

    def _expire_investigations(self, now):
        """Open investigations with no progress for 14 days are
        abandoned — curiosity moves on."""
        expired = []

        for row in self.store.load_investigations(
            status=Investigation.OPEN
        ):
            updated = _parse_timestamp(row["updated_at"])

            if updated is None or (now - updated).days > 14:
                investigation = Investigation.from_row(row)
                investigation.status = Investigation.ABANDONED
                self.store.save_investigation(investigation)
                expired.append(investigation.topic)

        return expired

    def _synthesize_resolved(self):
        """Turn resolved investigations into evidence-citing
        observations and candidate beliefs — understanding the user
        never explicitly stated. The LLM may phrase the hypothesis;
        creation is gated mechanically on real evidence."""
        result = {
            "completed": [],
            "observations": [],
            "beliefs_promoted": [],
            "beliefs_updated": [],
        }

        for row in self.store.load_investigations(
            status=Investigation.RESOLVED
        ):
            investigation = Investigation.from_row(row)
            evidence_rows = self.store.load_evidence(investigation.id)

            if len(evidence_rows) < self.config.threshold(
                "curiosity_resolve_evidence", 3
            ):
                continue  # architecture gate: not enough real evidence

            understanding = self._hypothesis(
                investigation, evidence_rows
            )
            title = f"{self.owner}'s Interest: {investigation.topic}"

            observation = self._consolidation_observation(
                investigation, understanding, title
            )
            self.knowledge.add_experience(observation.experience)
            self.knowledge.add_observation(observation)

            self.store.save_cycle(
                experience=observation.experience,
                observation=observation,
                proposals=[],
                candidates=self.knowledge.semantic.candidate_beliefs,
                beliefs=self.knowledge.semantic.beliefs,
            )
            self.store.link_observation_evidence(
                observation.id,
                [item["id"] for item in evidence_rows],
            )

            promoted, updated = self._integrate_hypothesis(
                title, understanding, investigation, observation,
                evidence_rows,
            )

            investigation.status = Investigation.CONSOLIDATED
            self.store.save_investigation(investigation)

            result["completed"].append(investigation.topic)
            result["observations"].append(title)
            result["beliefs_promoted"].extend(promoted)
            result["beliefs_updated"].extend(updated)

        return result

    def _hypothesis(self, investigation, evidence_rows):
        """One-line hypothesis. LLM (reflection role) phrases it when
        available; otherwise a mechanical summary. Either way it may
        only describe the evidence."""
        answers = [
            row["value"]
            for row in evidence_rows
            if row["kind"] in ("answer", "mention")
        ]
        mechanical = (
            f"{self.owner} has a genuine interest in "
            f"{investigation.topic} (evidence: "
            f"{'; '.join(answers[:4])})."
        )

        if not self.provider:
            return mechanical

        try:
            phrased = self.provider._chat(
                "Summarise in ONE short sentence, third person, what "
                f"these statements by {self.owner} reveal about their "
                f"interest in {investigation.topic}. Only describe "
                "what the statements support. Statements:\n"
                + "\n".join(f"- {row['value']}" for row in evidence_rows),
                role="reflection",
            ).strip()
        except Exception:
            return mechanical

        # Gate: a hypothesis must be one plausible sentence.
        if not phrased or len(phrased) > 240 or "\n" in phrased:
            return mechanical

        return phrased

    def _consolidation_observation(
        self, investigation, understanding, title
    ):
        experience = Experience(
            content=(
                "Reflection consolidated the curiosity investigation "
                f"into '{investigation.topic}'."
            ),
            source="reflection",
        )
        analysis = ObservationAnalysis(
            topic=investigation.topic,
            summary=understanding,
            reason=(
                "Synthesized from evidence gathered by curiosity "
                f"({investigation.topic})."
            ),
            confidence=investigation.confidence,
            importance="High",
            possible_beliefs=[title],
        )
        return Observation(experience, analysis)

    def _integrate_hypothesis(
        self, title, understanding, investigation, observation,
        evidence_rows,
    ):
        """Create/reinforce the candidate; promote to a stable belief
        when the mechanical thresholds are met."""
        promoted = []
        updated = []

        existing_belief = self.knowledge.find_belief(title)

        if existing_belief:
            existing_belief.add_evidence(observation)
            existing_belief.understanding = understanding
            existing_belief.add_history(
                "Reinforced by consolidated curiosity investigation."
            )
            self.store.record_belief_confidence(
                title,
                existing_belief.confidence,
                "Reinforced by curiosity consolidation",
            )
            updated.append(title)
            return promoted, updated

        candidate = self.knowledge.find_candidate(title)

        if candidate is None:
            candidate = CandidateBelief(
                title=title,
                understanding=understanding,
                confidence=investigation.confidence,
            )
            candidate.add_evidence(observation)
            self.knowledge.add_candidate(candidate)
        else:
            candidate.add_evidence(observation)
            candidate.understanding = understanding

        # Promotion is earned: high investigation confidence AND
        # enough distinct evidence rows behind it.
        if investigation.confidence >= self.config.threshold(
            "promote_confidence", 90
        ) and len(evidence_rows) >= self.config.threshold(
            "promote_evidence", 2
        ):
            belief = Belief(
                title=candidate.title,
                understanding=understanding,
                confidence=candidate.confidence,
            )
            belief.evidence = list(candidate.evidence)
            belief.add_history(
                "Promoted after curiosity investigation into "
                f"'{investigation.topic}' gathered "
                f"{len(evidence_rows)} pieces of evidence."
            )
            self.knowledge.add_belief(belief)
            candidate.status = CandidateBelief.PROMOTED
            self.store.record_belief_confidence(
                belief.title,
                belief.confidence,
                "Promoted from consolidated curiosity investigation",
            )
            promoted.append(belief.title)

        return promoted, updated

    def _detect_contradictions(self):
        """Delegated to the Reasoning Engine (Phase 4): reasoning
        consumes memory, reflection acts on its findings."""
        from aegis.core.reasoner import Reasoner

        return Reasoner.detect_contradictions(
            self.knowledge, self.matcher
        )

    def _identity_changed(self):
        """Compare current derived traits with the last journal's."""
        from aegis.core.identity import derive_traits

        traits = derive_traits(
            self.knowledge.semantic.beliefs, self.traits_map
        )

        last = self.store.last_journal("daily")
        previous = (last or {}).get("report", {}).get("traits", [])

        return traits != previous, traits

    def _clamp_inflated_candidates(self):
        """Sanity invariant: a candidate's confidence can never exceed
        what its evidence justifies (entry + 10 per observation).
        Candidates written before the entry-confidence fix were born
        with the perception model's own confidence — this mechanically
        restores the gradient, so no LLM-era inflation survives a
        daily reflection."""
        entry = self.config.threshold("candidate_entry_confidence", 60)
        increment = CandidateBelief.EVIDENCE_INCREMENT
        clamped = []

        for candidate in self.knowledge.semantic.candidate_beliefs:
            if candidate.status != CandidateBelief.ACTIVE:
                continue

            allowed = min(
                entry + increment * max(len(candidate.evidence), 1),
                CandidateBelief.MAX_CONFIDENCE,
            )

            if candidate.confidence > allowed:
                candidate.confidence = allowed
                clamped.append(candidate.title)

        return clamped

    def _archive_transient_candidates(self):
        """Candidates whose titles the transient filter would reject
        today are archived (never deleted). Keeps memory self-healing:
        junk admitted before a filter improvement doesn't linger."""
        from aegis.core.belief_filter import is_transient

        archived = []

        for candidate in self.knowledge.semantic.candidate_beliefs:
            if candidate.status != CandidateBelief.ACTIVE:
                continue

            if is_transient(candidate.title):
                candidate.status = CandidateBelief.ARCHIVED
                archived.append(candidate.title)

        return archived

    def _decay_candidates(self, now):
        idle_days = self.config.threshold(
            "candidate_idle_decay_days", 7
        )
        decay_amount = self.config.threshold(
            "candidate_decay_amount", 5
        )
        archive_days = self.config.threshold(
            "candidate_archive_days", 30
        )
        floor = 10

        decayed = []

        for candidate in self.knowledge.active_candidates():
            last_evidence = _parse_timestamp(candidate.last_evidence_at)

            if last_evidence is None:
                continue

            idle = (now - last_evidence).days

            if idle <= idle_days:
                continue

            if candidate.confidence > floor:
                candidate.confidence = max(
                    floor, candidate.confidence - decay_amount
                )
                decayed.append(candidate.title)
            elif idle >= archive_days:
                candidate.status = CandidateBelief.ARCHIVED

        return decayed

    def _merge_candidates(self):
        """Merge similar active candidates.

        The LLM may propose merge pairs, but a merge only happens when
        the matcher independently confirms similarity — architecture
        decides, not the model.
        """
        merged = []
        threshold = self.config.threshold("merge_similarity", 0.67)
        candidates = self.knowledge.active_candidates()

        for index, keeper in enumerate(candidates):
            if keeper.status != CandidateBelief.ACTIVE:
                continue

            for other in candidates[index + 1:]:
                if other.status != CandidateBelief.ACTIVE:
                    continue

                if (
                    self.matcher.similarity(keeper.title, other.title)
                    < threshold
                ):
                    continue

                # Higher-evidence candidate keeps its title.
                winner, loser = keeper, other

                if len(loser.evidence) > len(winner.evidence):
                    winner, loser = loser, winner

                winner.merge_from(loser)
                winner.confidence = min(winner.confidence + 10, 100)
                loser.status = CandidateBelief.ARCHIVED
                merged.append((winner.title, loser.title))

        return merged

    def _promote_candidates(self):
        from aegis.core.belief_manager import BeliefManager
        from aegis.core.models import Belief

        proposals = self.reflection.run(
            self.knowledge.semantic.candidate_beliefs,
            self.knowledge.semantic.beliefs,
        )

        accepted, _ = BeliefManager().evaluate(proposals)
        promoted = []

        for proposal in accepted:
            if self.knowledge.find_belief(proposal.target_belief):
                continue

            candidate = self.knowledge.find_candidate(
                proposal.target_belief
            )

            if not candidate:
                continue

            belief = Belief(
                title=candidate.title,
                understanding=candidate.understanding,
                confidence=candidate.confidence,
            )
            belief.evidence = list(candidate.evidence)
            belief.add_history(
                "Promoted from candidate belief by daily reflection."
            )

            self.knowledge.add_belief(belief)
            candidate.status = CandidateBelief.PROMOTED
            promoted.append(belief.title)

        return promoted

    # -- weekly pass -------------------------------------------------------

    def run_weekly(self, now=None):
        now = now or datetime.now(timezone.utc)
        stale_days = self.config.threshold("belief_stale_days", 30)
        flagged = []

        for belief in self.knowledge.semantic.beliefs:
            if belief.status in ("needs_confirmation", "retracted"):
                continue

            last = _parse_timestamp(belief.last_reinforced_at)

            if last is None or (now - last).days > stale_days:
                belief.status = "needs_confirmation"
                belief.add_history(
                    "Flagged stale by weekly reflection; awaiting "
                    "gentle confirmation."
                )
                flagged.append(belief.title)

        summary = {"kind": "weekly", "flagged": flagged}

        self.store.save_beliefs(self.knowledge.semantic.beliefs)
        self.store.record_reflection_run(
            "weekly", summary, run_at=now.isoformat()
        )
        self.store.record_journal("weekly", summary)

        return summary
