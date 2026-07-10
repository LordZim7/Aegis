"""The knowledge system: working memory + semantic memory.

Working memory holds this session's experiences and observations.
Semantic memory holds candidate beliefs and stable beliefs. All candidate
additions go through the BeliefMatcher so similar titles merge instead of
fragmenting.
"""

from aegis.memory.retrieval import KeywordRetriever


class WorkingMemory:

    def __init__(self):
        self.experiences = []
        self.observations = []


class SemanticMemory:

    def __init__(self):
        self.beliefs = []
        self.candidate_beliefs = []


class EpisodicMemory:
    """Consolidated summaries of past sessions — what happened, when.
    Episodes are dicts: {date, summary, experience_count}."""

    def __init__(self):
        self.episodes = []


class KnowledgeSystem:

    def __init__(self, matcher, retriever=None):
        self.working = WorkingMemory()
        self.semantic = SemanticMemory()
        self.episodic = EpisodicMemory()
        self.matcher = matcher
        self.retriever = retriever or KeywordRetriever()

    def add_experience(self, experience):
        self.working.experiences.append(experience)

    def add_observation(self, observation):
        self.working.observations.append(observation)

    def add_candidate(self, candidate):
        canonical = self.matcher.canonical_title(candidate.title)

        if canonical != candidate.title:
            candidate.add_alias(candidate.title)
            candidate.title = canonical

        existing = self.find_candidate(candidate.title)

        if existing and existing is not candidate:
            existing.merge_from(candidate)
            return existing

        self.semantic.candidate_beliefs.append(candidate)
        return candidate

    def add_belief(self, belief):
        self.semantic.beliefs.append(belief)

    def find_candidate(self, title):
        for candidate in self.semantic.candidate_beliefs:
            if candidate.status == "archived":
                continue

            if self.matcher.matches(candidate, title):
                return candidate

        return None

    def find_belief(self, title):
        for belief in self.semantic.beliefs:
            if belief.title.lower() == title.lower():
                return belief

        return None

    def active_candidates(self):
        return [
            candidate
            for candidate in self.semantic.candidate_beliefs
            if candidate.status == "active"
        ]

    def retrieve(self, query, limit=6):
        return self.retriever.retrieve(query, self, limit)
