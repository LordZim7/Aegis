"""ConversationContext: everything a provider is allowed to know.

Architecture owns memory; the provider owns language generation. The
ContextBuilder assembles beliefs, memories, history, and this turn's
memory actions BEFORE the provider is called, so the provider never has
to guess what it knows and can never invent memory operations.
"""


class ConversationContext:

    def __init__(
        self,
        user_message,
        owner="Gavin",
        observation=None,
        accepted=None,
        rejected=None,
        stable_beliefs=None,
        candidate_beliefs=None,
        retrieved_memories=None,
        recent_experiences=None,
        recent_observations=None,
        conversation_history=None,
        tool_result=None,
        stale_beliefs=None,
        memory_actions=None,
        is_memory_question=False,
        curiosity_prompt=None,
    ):
        self.user_message = user_message
        self.owner = owner
        self.observation = observation
        self.accepted = accepted or []
        self.rejected = rejected or []
        self.stable_beliefs = stable_beliefs or []
        self.candidate_beliefs = candidate_beliefs or []
        self.retrieved_memories = retrieved_memories or []
        self.recent_experiences = recent_experiences or []
        self.recent_observations = recent_observations or []
        self.conversation_history = conversation_history or []
        self.tool_result = tool_result
        self.stale_beliefs = stale_beliefs or []
        self.memory_actions = memory_actions or []
        self.is_memory_question = is_memory_question
        self.curiosity_prompt = curiosity_prompt
        self.recent_episodes = []
        self.reasoning_trace = None
        self.active_goals = []


MEMORY_QUESTION_PHRASES = [
    "what do you know about me",
    "who am i",
    "what have i told you",
    "tell me about myself",
    "how old am i",
    "do you remember",
    "what's my",
    "what is my",
    "whats my",
    "what do i",
    "where do i live",
    "what am i",
]


def is_memory_question(message):
    lowered = message.lower()
    return any(phrase in lowered for phrase in MEMORY_QUESTION_PHRASES)


class ContextBuilder:

    HISTORY_TURNS = 10

    def __init__(self, mind, owner="Gavin"):
        self.mind = mind
        self.owner = owner

    def build(
        self,
        user_message,
        report,
        conversation_history=None,
        tool_result=None,
        stale_beliefs=None,
        memory_actions=None,
        curiosity_prompt=None,
    ):
        knowledge = self.mind.knowledge

        stable_beliefs = [
            {
                "title": belief.title,
                "understanding": belief.understanding,
                "confidence": belief.confidence,
                "evidence_count": len(belief.evidence),
            }
            for belief in knowledge.semantic.beliefs
            if belief.status != "retracted"
        ]

        candidate_beliefs = [
            {
                "title": candidate.title,
                "confidence": candidate.confidence,
                "evidence_count": len(candidate.evidence),
            }
            for candidate in knowledge.active_candidates()
        ]

        recent_experiences = [
            experience.content
            for experience in knowledge.working.experiences[-5:]
        ]

        recent_observations = [
            {
                "topic": observation.analysis.topic,
                "summary": observation.analysis.summary,
                "confidence": observation.analysis.confidence,
            }
            for observation in knowledge.working.observations[-5:]
        ]

        history = list(conversation_history or [])[
            -self.HISTORY_TURNS:
        ]

        recent_episodes = knowledge.episodic.episodes[-3:]

        context = ConversationContext(
            user_message=user_message,
            owner=self.owner,
            observation=report.get("observation"),
            accepted=report.get("accepted", []),
            rejected=report.get("rejected", []),
            stable_beliefs=stable_beliefs,
            candidate_beliefs=candidate_beliefs,
            retrieved_memories=report.get("retrieved_memories", []),
            recent_experiences=recent_experiences,
            recent_observations=recent_observations,
            conversation_history=history,
            tool_result=tool_result,
            stale_beliefs=stale_beliefs or [],
            memory_actions=memory_actions or [],
            is_memory_question=is_memory_question(user_message),
            curiosity_prompt=curiosity_prompt,
        )
        context.recent_episodes = recent_episodes
        return context
