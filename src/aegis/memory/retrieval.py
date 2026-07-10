"""Memory retrieval.

Retriever is the plug point: an embedding-based retriever can subclass it
later without touching the rest of the system. 1.0 ships KeywordRetriever,
a keyword-overlap scorer with a type bias so stable beliefs outrank
candidates, which outrank observations, which outrank raw experiences.
"""

import re


class Retriever:
    """Extension contract: implement retrieve(query, knowledge, limit)
    returning a list of dicts with keys type, title, summary, confidence,
    evidence_count, score — sorted most relevant first."""

    def retrieve(self, query, knowledge, limit=6):
        raise NotImplementedError


class KeywordRetriever(Retriever):

    STOPWORDS = {
        "a", "an", "and", "are", "as", "be", "by", "for", "from",
        "i", "in", "is", "it", "me", "my", "of", "on", "or", "that",
        "the", "this", "to", "want", "with", "you",
    }

    BELIEF_BIAS = 3
    CANDIDATE_BIAS = 2
    OBSERVATION_BIAS = 1

    def retrieve(self, query, knowledge, limit=6):
        query_terms = self._terms(query)

        if not query_terms:
            return []

        results = []
        results.extend(
            self._belief_results(query_terms, knowledge.semantic.beliefs)
        )
        results.extend(
            self._candidate_results(
                query_terms,
                knowledge.semantic.candidate_beliefs,
            )
        )
        results.extend(
            self._observation_results(
                query_terms,
                knowledge.working.observations,
            )
        )
        results.extend(
            self._experience_results(
                query_terms,
                knowledge.working.experiences,
            )
        )
        results.extend(
            self._episode_results(
                query_terms,
                knowledge.episodic.episodes,
            )
        )

        results = [result for result in results if result["score"] > 0]

        results.sort(
            key=lambda result: (
                result["score"],
                result["confidence"],
                result["evidence_count"],
            ),
            reverse=True,
        )

        return results[:limit]

    def _belief_results(self, query_terms, beliefs):
        results = []

        for belief in beliefs:
            if belief.status == "retracted":
                continue
            text = " ".join(
                [
                    belief.title,
                    belief.understanding,
                    " ".join(
                        self._observation_text(item)
                        for item in belief.evidence
                    ),
                ]
            )

            results.append(
                {
                    "type": "stable_belief",
                    "title": belief.title,
                    "summary": belief.understanding,
                    "confidence": belief.confidence,
                    "evidence_count": len(belief.evidence),
                    "score": self._score(query_terms, text)
                    + self.BELIEF_BIAS,
                }
            )

        return results

    def _candidate_results(self, query_terms, candidates):
        results = []

        for candidate in candidates:
            if candidate.status != "active":
                continue

            text = " ".join(
                [
                    candidate.title,
                    candidate.understanding,
                    " ".join(candidate.aliases),
                    " ".join(
                        self._observation_text(item)
                        for item in candidate.evidence
                    ),
                ]
            )

            results.append(
                {
                    "type": "candidate_belief",
                    "title": candidate.title,
                    "summary": candidate.understanding,
                    "confidence": candidate.confidence,
                    "evidence_count": len(candidate.evidence),
                    "score": self._score(query_terms, text)
                    + self.CANDIDATE_BIAS,
                }
            )

        return results

    def _observation_results(self, query_terms, observations):
        results = []

        for observation in observations:
            text = self._observation_text(observation)

            results.append(
                {
                    "type": "observation",
                    "title": observation.analysis.topic,
                    "summary": observation.analysis.summary,
                    "confidence": observation.analysis.confidence,
                    "evidence_count": 1,
                    "score": self._score(query_terms, text)
                    + self.OBSERVATION_BIAS,
                }
            )

        return results

    def _experience_results(self, query_terms, experiences):
        results = []

        for experience in experiences:
            results.append(
                {
                    "type": "experience",
                    "title": experience.source,
                    "summary": experience.content,
                    "confidence": 0,
                    "evidence_count": 1,
                    "score": self._score(query_terms, experience.content),
                }
            )

        return results

    def _episode_results(self, query_terms, episodes):
        results = []

        for episode in episodes:
            results.append(
                {
                    "type": "episode",
                    "title": f"Session on {episode['date']}",
                    "summary": episode["summary"],
                    "confidence": 0,
                    "evidence_count": episode.get(
                        "experience_count", 1
                    ),
                    "score": self._score(
                        query_terms, episode["summary"]
                    )
                    + self.OBSERVATION_BIAS,
                }
            )

        return results

    def _observation_text(self, observation):
        return " ".join(
            [
                observation.experience.content,
                observation.analysis.topic,
                observation.analysis.summary,
                observation.analysis.reason,
                " ".join(observation.analysis.possible_beliefs),
            ]
        )

    def _score(self, query_terms, text):
        text_terms = self._terms(text)

        if not text_terms:
            return 0

        return len(query_terms.intersection(text_terms))

    def _terms(self, text):
        words = re.findall(r"[a-z0-9]+", text.lower())

        return {
            word
            for word in words
            if word not in self.STOPWORDS and len(word) > 2
        }
