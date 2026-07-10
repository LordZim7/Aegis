"""AegisSession: the bundle every interface receives.

Also owns the cognition lock: conversation turns and the cognitive
rhythm's background thinking are mutually exclusive.

Builds and owns config, mind, memory store, provider, tools, and the
cognitive cycle, plus provider/model switching so any interface (REPL,
web, voice) gets identical behavior.
"""

from pathlib import Path

from aegis.config import Config
from aegis.core.belief_matcher import BeliefMatcher
from aegis.core.cognitive_cycle import CognitiveCycle
from aegis.core.mind import Mind
from aegis.core.scheduled_reflection import ReflectionScheduler
from aegis.memory.store import SQLiteMemoryStore
from aegis.providers.registry import create_provider
from aegis.tools.base import ToolContext
from aegis.tools.planner import ToolPlanner
from aegis.tools.registry import build_default_registry
from aegis.tools.router import NaturalToolRouter


class AegisSession:

    def __init__(self, config: Config):
        self.config = config
        self.access_mode = config.access_mode

        matcher = BeliefMatcher.from_file(
            config.canonical_titles_path,
            merge_similarity=config.threshold("merge_similarity", 0.67),
        )

        self.store = SQLiteMemoryStore(config.database_path)
        # Protect the memory database before touching it: it is the one
        # part of Aegis that cannot be rebuilt from code.
        self.store.backup()
        self.store.initialize()

        self.mind = Mind(matcher, retriever=self._build_retriever())
        self.store.load_into(
            self.mind.knowledge,
            working_limit=config.threshold(
                "working_memory_load", 50
            ),
        )

        self.provider = create_provider(config.provider_name, config)
        self._wire_structured_provider()
        self.cycle = self._build_cycle()

        self.tools = build_default_registry()
        self.tool_context = ToolContext(
            config.project_root,
            mind=self.mind,
            workspace_root=self._initial_workspace(),
        )
        self.tool_planner = ToolPlanner(self.tools)
        self.tool_router = NaturalToolRouter()

        from aegis.core.goal_planner import GoalPlanner
        from aegis.core.reasoner import Reasoner

        self.reasoner = Reasoner(
            self.mind.knowledge,
            self.store,
            config,
            provider=self.provider,
            owner=config.owner,
        )
        self.goal_planner = GoalPlanner(
            self.store,
            config,
            provider=self.provider,
            owner=config.owner,
        )

        self.identity_traits = config.identity_traits()

        self.scheduler = ReflectionScheduler(
            store=self.store,
            knowledge=self.mind.knowledge,
            matcher=matcher,
            config=config,
            provider=self.provider,
            owner=config.owner,
            traits_map=self.identity_traits,
        )

        self.pending_plan = None
        # A workspace grant awaiting the user's yes/no. One-shot: any
        # other message clears it, so a grant can never fire by surprise.
        self.pending_workspace = None
        # A destructive tool request (overwrite/replace) awaiting the
        # user's yes/no. Same one-shot rule as the workspace grant.
        self.pending_tool_request = None
        # A tool request waiting for the user to supply missing inputs
        # (M5's clarifying ask). The next message answers or clears it.
        self.pending_clarification = None
        self.last_report = None
        self.last_read_file_path = ""
        self.last_written_file_path = ""
        # The most recent tool outcome, kept only while it was a failure,
        # so a follow-up "why did that fail?" can be answered accurately.
        self.last_tool_failure = None

        import threading

        from aegis.core.rhythm import CognitiveRhythm

        self.cognition_lock = threading.Lock()
        self.rhythm = CognitiveRhythm(
            store=self.store,
            knowledge=self.mind.knowledge,
            matcher=matcher,
            scheduler=self.scheduler,
            config=config,
            lock=self.cognition_lock,
        )

    def _initial_workspace(self):
        """The saved workspace root if it still exists and is safe,
        otherwise the Aegis project root. A stale/removed folder must
        never wedge startup."""
        from aegis.interface import workspace as workspace_grants

        configured = self.config.workspace_root

        if Path(configured).resolve() == self.config.project_root.resolve():
            return None  # default; ToolContext falls back to project root

        try:
            return workspace_grants.validate(configured)
        except workspace_grants.WorkspaceError:
            return None

    def set_workspace(self, path):
        """Switch the active workspace and persist it. The caller
        (engine) validates the grant first."""
        resolved = Path(path).resolve()
        self.tool_context.set_workspace(resolved)
        self.config.set_workspace(str(resolved))
        self.config.save()
        return resolved

    def set_access_mode(self, mode):
        self.access_mode = mode
        self.config.access_mode = mode
        self.config.save()

    def set_provider(self, provider_name):
        previous = self.config.provider_name
        self.config.provider_name = provider_name

        try:
            self._reload_provider()
        except Exception:
            self.config.provider_name = previous
            self._reload_provider()
            raise

        self.config.save()

    def set_model(self, model, role="default"):
        self.config.set_model(model, role=role)
        self.config.save()

    def explain_belief(self, title):
        """Full provenance for one belief: why does Aegis believe it?
        Returns None when no belief matches."""
        belief = self.mind.knowledge.find_belief(title)

        if belief is None:
            lowered = title.lower()

            for candidate in self.mind.knowledge.semantic.beliefs:
                if lowered in candidate.title.lower():
                    belief = candidate
                    break

        if belief is None:
            return None

        evidence_rows = []

        for observation in belief.evidence:
            observation_id = getattr(observation, "id", None)

            if observation_id:
                evidence_rows.extend(
                    self.store.evidence_for_observation(observation_id)
                )

        return {
            "title": belief.title,
            "understanding": belief.understanding,
            "confidence": belief.confidence,
            "status": belief.status,
            "last_reinforced": belief.last_reinforced_at,
            "observations": [
                {
                    "topic": observation.analysis.topic,
                    "summary": observation.analysis.summary,
                    "reason": observation.analysis.reason,
                    "when": observation.created_at,
                }
                for observation in belief.evidence
            ],
            "evidence": evidence_rows,
            "history": list(belief.history),
            "confidence_history": self.store.belief_confidence_history(
                belief.title
            ),
        }

    def _build_retriever(self):
        """Semantic retrieval when configured; None means the default
        keyword retriever. Failure here never blocks startup."""
        settings = self.config.data.get("embeddings", {})

        if not settings.get("enabled", True):
            return None

        try:
            from aegis.memory.embedding_retriever import (
                EmbeddingRetriever,
                make_ollama_embedder,
            )

            embed_fn = make_ollama_embedder(
                model=settings.get("model", "nomic-embed-text")
            )
            return EmbeddingRetriever(embed_fn, store=self.store)
        except Exception:
            return None

    def retract_belief(self, title, reason):
        """Retract by title (or contained title). Returns the belief
        or None. Retraction hides it everywhere but keeps the record."""
        belief = self.mind.knowledge.find_belief(title)

        if belief is None:
            lowered = title.lower()

            for candidate in self.mind.knowledge.semantic.beliefs:
                if (
                    lowered in candidate.title.lower()
                    or lowered in candidate.understanding.lower()
                ):
                    belief = candidate
                    break

        if belief is None or belief.status == "retracted":
            return None

        belief.retract(reason)
        self.store.record_belief_confidence(
            belief.title, belief.confidence, f"Retracted: {reason}"
        )
        self.store.save_beliefs([belief])
        return belief

    def stale_beliefs(self):
        return [
            belief
            for belief in self.mind.knowledge.semantic.beliefs
            if belief.status == "needs_confirmation"
        ]

    def _wire_structured_provider(self):
        """M6: point the structured (JSON) calls at a second provider
        when configured — e.g. local chat, OpenAI perception/planning.
        Failure to build it must never block startup; the chat provider
        simply keeps doing both."""
        name = self.config.structured_provider_name

        if not name or name == self.config.provider_name:
            self.provider.structured = None
            return

        try:
            self.provider.structured = create_provider(
                name, self.config
            )
        except Exception:
            self.provider.structured = None

    def _build_cycle(self):
        return CognitiveCycle(
            self.mind,
            self.provider,
            memory_store=self.store,
            candidate_entry_confidence=self.config.threshold(
                "candidate_entry_confidence",
                CognitiveCycle.CANDIDATE_ENTRY_CONFIDENCE,
            ),
        )

    def _reload_provider(self):
        self.provider = create_provider(
            self.config.provider_name, self.config
        )
        self._wire_structured_provider()
        self.cycle = self._build_cycle()
        self.scheduler.provider = self.provider
        self.reasoner.provider = self.provider
        self.goal_planner.provider = self.provider
