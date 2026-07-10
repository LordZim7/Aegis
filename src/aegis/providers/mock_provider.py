"""Deterministic keyword-driven provider for tests and offline runs.

No network, no randomness: keyword rules produce the analysis, replies
echo enough state to verify the pipeline end to end.
"""

from aegis.core.models import ObservationAnalysis
from aegis.providers.base import Provider
from aegis.providers.registry import register_provider


@register_provider("mock")
class MockProvider(Provider):

    RULES = [
        ("aegis", "Projects", 90, ["Project Aegis Development"]),
        ("learn", "Learning", 80, ["Learning Style"]),
        ("job", "Career", 75, ["Career Goals"]),
    ]

    def analyse(self, experience):
        lowered = experience.content.lower()

        for keyword, topic, confidence, beliefs in self.RULES:
            if keyword in lowered:
                return ObservationAnalysis(
                    topic=topic,
                    summary=experience.content[:120],
                    reason=f"Message mentions '{keyword}'.",
                    confidence=confidence,
                    importance="Medium",
                    possible_beliefs=list(beliefs),
                )

        return ObservationAnalysis(
            topic="General",
            summary=experience.content[:120],
            reason="No specific rule matched.",
            confidence=50,
            importance="Low",
            possible_beliefs=[],
        )

    def reply(self, context):
        parts = [f"Mock reply to: {context.user_message}"]

        if context.tool_result:
            parts.append(f"(tool: {context.tool_result.tool_name})")

        if context.stale_beliefs:
            titles = ", ".join(
                b.title for b in context.stale_beliefs
            )
            parts.append(f"(stale: {titles})")

        if context.memory_actions:
            parts.append(
                f"(remembered: {len(context.memory_actions)})"
            )

        if context.is_memory_question:
            known = "; ".join(
                b["understanding"] for b in context.stable_beliefs
            )
            parts.append(f"(known: {known})")

        if context.curiosity_prompt:
            parts.append(f"(curious: {context.curiosity_prompt})")

        return " ".join(parts)

    def propose_tool_plan(self, user_message, available_tools):
        return None

    def propose_agent_action(
        self, user_message, available_tools, access_mode
    ):
        return None

    def _chat(self, prompt, role="default"):
        # No raw transport: consumers with mechanical fallbacks
        # (episode summaries, reflection hypotheses) must use them.
        raise RuntimeError("mock provider has no raw chat")
