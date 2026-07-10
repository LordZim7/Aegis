"""M3: few-shot exemplars rendered only for weak-tier carriers."""

from aegis import prompts
from aegis.core.models import Experience
from aegis.providers.registry import create_provider

from test_chat_session import make_session
# Importing registers the counter providers used below.
from test_structured_provider import (  # noqa: F401
    ChatCounterProvider,
    StructCounterProvider,
)


def test_agent_action_exemplars_weak_only():
    weak = prompts.build_agent_action_prompt("hi", [], "safe", tier="weak")
    strong = prompts.build_agent_action_prompt(
        "hi", [], "safe", tier="strong"
    )
    default = prompts.build_agent_action_prompt("hi", [], "safe")

    assert "Format examples" in weak
    assert "NEVER copy their text" in weak
    assert "Format examples" not in strong
    assert "Format examples" not in default


def test_perception_exemplars_weak_only():
    experience = Experience("hello")

    weak = prompts.build_perception_prompt(experience, tier="weak")
    strong = prompts.build_perception_prompt(experience, tier="strong")

    assert "Examples (format only" in weak
    assert "Examples (format only" not in strong


def test_tool_plan_exemplars_weak_only():
    weak = prompts.build_tool_plan_prompt("hi", [], tier="weak")
    strong = prompts.build_tool_plan_prompt("hi", [], tier="strong")

    assert "Example (format only" in weak
    assert "Example (format only" not in strong


def test_carrier_tier_follows_the_structured_delegate(tmp_path):
    session = make_session(
        tmp_path,
        provider_name="chat_counter",
        extra_config={
            "models": {
                "chat_counter": {"default": "small"},
                "struct_counter": {"default": "big"},
            },
            "model_tiers": {
                "chat_counter": "weak",
                "struct_counter": "strong",
            },
        },
    )
    provider = session.provider

    assert provider._carrier_tier() == "weak"

    provider.structured = create_provider(
        "struct_counter", session.config
    )

    assert provider._carrier_tier() == "strong"
