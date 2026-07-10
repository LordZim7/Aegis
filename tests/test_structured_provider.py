"""M6: structured-role provider delegation.

A cheap local chat model can lean on a stronger provider for exactly the
structured (JSON) calls — perception, agent actions, tool plans — via
``"structured_provider"`` in config. Conversation stays on the chat
provider; the delegate never gains any extra authority (it goes through
the same _chat_json parsing, planner sanitising, and permission rules).
"""

import json

from aegis.core.models import Experience
from aegis.providers.base import Provider
from aegis.providers.registry import create_provider, register_provider

from test_chat_session import make_session


@register_provider("chat_counter")
class ChatCounterProvider(Provider):
    """Counts _chat calls so tests can see who carried each request."""

    def __init__(self, config):
        super().__init__(config)
        self.chat_calls = []

    def _chat(self, prompt, role="default"):
        self.chat_calls.append(role)
        return json.dumps(
            {
                "topic": "Test",
                "summary": "s",
                "reason": "r",
                "confidence": 50,
                "importance": "Low",
                "possible_beliefs": [],
                "action": "answer",
                "response": "hi",
            }
        )


@register_provider("struct_counter")
class StructCounterProvider(ChatCounterProvider):
    pass


def make_pair(tmp_path):
    session = make_session(tmp_path, provider_name="chat_counter")
    chat = session.provider
    structured = create_provider("struct_counter", session.config)
    chat.structured = structured
    return chat, structured


def test_structured_calls_go_to_the_delegate(tmp_path):
    chat, structured = make_pair(tmp_path)

    chat.analyse(Experience("hello"))
    chat.propose_agent_action("hello", [], "safe")

    assert structured.chat_calls == ["default", "planner"]
    assert chat.chat_calls == []


def test_without_delegate_the_chat_provider_carries_them(tmp_path):
    session = make_session(tmp_path, provider_name="chat_counter")
    chat = session.provider

    chat.analyse(Experience("hello"))

    assert chat.chat_calls == ["default"]


def test_create_provider_names_the_instance(tmp_path):
    session = make_session(tmp_path, provider_name="chat_counter")

    delegate = create_provider("struct_counter", session.config)

    # Not the active provider's name — its own, so model_for resolves
    # the delegate's model block.
    assert delegate.name == "struct_counter"


def test_session_wires_configured_delegate(tmp_path):
    session = make_session(
        tmp_path,
        provider_name="chat_counter",
        extra_config={"structured_provider": "struct_counter"},
    )

    assert isinstance(session.provider.structured, StructCounterProvider)
    assert session.provider.structured.name == "struct_counter"


def test_unknown_delegate_never_blocks_startup(tmp_path):
    session = make_session(
        tmp_path,
        provider_name="chat_counter",
        extra_config={"structured_provider": "no_such_provider"},
    )

    assert session.provider.structured is None


def test_same_name_means_no_delegate(tmp_path):
    session = make_session(
        tmp_path,
        provider_name="chat_counter",
        extra_config={"structured_provider": "chat_counter"},
    )

    assert session.provider.structured is None
