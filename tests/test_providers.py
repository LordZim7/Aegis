import json

import pytest

from aegis.config import Config
from aegis.core.models import Experience
from aegis.providers.base import Provider
from aegis.providers.registry import (
    create_provider,
    list_providers,
    register_provider,
)


class FakeConfig:
    def __init__(self):
        self.calls = []

    def model_for(self, role="default", provider=None):
        self.calls.append((role, provider))
        return f"model-for-{role}"


class ScriptedProvider(Provider):
    """Provider with a scripted transport for testing base behavior."""

    name = "scripted"

    def __init__(self, config, responses=None, error=None):
        super().__init__(config)
        self.responses = list(responses or [])
        self.error = error
        self.prompts = []

    def _chat(self, prompt, role="default"):
        self.prompts.append((prompt, role))

        if self.error:
            raise self.error

        return self.responses.pop(0)


def analysis_json(**overrides):
    data = {
        "topic": "Learning",
        "summary": "sum",
        "reason": "why",
        "confidence": 85,
        "importance": "Medium",
        "possible_beliefs": ["Learning Style"],
    }
    data.update(overrides)
    return json.dumps(data)


def test_analyse_parses_json():
    provider = ScriptedProvider(FakeConfig(), [analysis_json()])

    analysis = provider.analyse(Experience("I learn by building"))

    assert analysis.topic == "Learning"
    assert analysis.confidence == 85
    assert analysis.possible_beliefs == ["Learning Style"]


def test_analyse_strips_markdown_fences():
    fenced = f"```json\n{analysis_json()}\n```"
    provider = ScriptedProvider(FakeConfig(), [fenced])

    analysis = provider.analyse(Experience("hello"))

    assert analysis.topic == "Learning"


def test_analyse_repairs_bad_json_on_second_try():
    """M2: a weak model that first returns non-JSON gets ONE repair nudge,
    and the recovered JSON is used."""
    provider = ScriptedProvider(
        FakeConfig(), ["here you go: not json", analysis_json()]
    )

    analysis = provider.analyse(Experience("I learn by building"))

    assert analysis.topic == "Learning"
    assert len(provider.prompts) == 2  # original + one repair
    assert "could not be parsed" in provider.prompts[1][0]


def test_analyse_gives_up_after_one_repair():
    """The repair is bounded: two bad replies fall back, no retry loop."""
    provider = ScriptedProvider(FakeConfig(), ["junk one", "junk two"])

    analysis = provider.analyse(Experience("hello"))

    assert analysis.topic == "Unstructured Input"
    assert len(provider.prompts) == 2  # exactly one repair attempt


def test_agent_action_repairs_bad_json():
    action_json = json.dumps(
        {"action": "tool", "tool": "list_files", "argument": "."}
    )
    provider = ScriptedProvider(
        FakeConfig(), ["not json at all", action_json]
    )

    action = provider.propose_agent_action("msg", [], "safe")

    assert action.tool == "list_files"
    assert len(provider.prompts) == 2


def test_analyse_transport_error_falls_back():
    provider = ScriptedProvider(
        FakeConfig(), error=RuntimeError("no server")
    )

    analysis = provider.analyse(Experience("hello"))

    assert analysis.topic == "System"
    assert analysis.confidence == 0
    assert analysis.possible_beliefs == []


def test_analyse_bad_json_falls_back():
    provider = ScriptedProvider(FakeConfig(), ["not json at all"])

    analysis = provider.analyse(Experience("hello there"))

    assert analysis.topic == "Unstructured Input"
    assert analysis.confidence == 0


def test_analyse_coerces_list_shaped_fields_to_strings():
    """A live LLM sometimes returns scalar fields (reason/summary/topic)
    as JSON arrays. These must be coerced to strings, or they crash the
    pipeline downstream — SQL bind ("type 'list' is not supported") and
    str.join ("expected str instance, list found"). Regression for the
    'I have 3 children' crash (tool-usage-fixes.md Problem 3)."""
    provider = ScriptedProvider(
        FakeConfig(),
        [
            analysis_json(
                topic=["Family", "Personal"],
                summary=["Gavin has children"],
                reason=["He stated it", "Explicit fact"],
                importance=["Medium"],
                possible_beliefs=["Gavin's Children", ["nested", "list"]],
            )
        ],
    )

    analysis = provider.analyse(Experience("I have 3 children"))

    assert isinstance(analysis.topic, str)
    assert isinstance(analysis.summary, str)
    assert isinstance(analysis.reason, str)
    assert isinstance(analysis.importance, str)
    assert all(
        isinstance(item, str) for item in analysis.possible_beliefs
    )


def test_analyse_list_shaped_reason_survives_store_and_retrieval(
    store, matcher
):
    """End-to-end: an analysis derived from list-shaped LLM output must
    persist and be retrievable without crashing (the two exact crashes
    from the transcript)."""
    from aegis.core.models import Experience as Exp, Observation
    from aegis.memory.knowledge_system import KnowledgeSystem

    provider = ScriptedProvider(
        FakeConfig(),
        [analysis_json(reason=["a", "b"], summary=["s"])],
    )
    analysis = provider.analyse(Exp("I have 3 children"))
    observation = Observation(Exp("I have 3 children"), analysis)

    # Crash 1: SQL bind of a list at the 'reason' column.
    store.save_cycle(
        experience=observation.experience,
        observation=observation,
        proposals=[],
        candidates=[],
    )

    # Crash 2: str.join over analysis fields during retrieval.
    knowledge = KnowledgeSystem(matcher)
    knowledge.add_experience(observation.experience)
    knowledge.add_observation(observation)
    knowledge.retrieve("children")


def test_propose_agent_action_bad_json_returns_none():
    provider = ScriptedProvider(FakeConfig(), ["garbage"])

    action = provider.propose_agent_action("msg", [], "safe")

    assert action is None


def test_propose_agent_action_uses_planner_role():
    action_json = json.dumps(
        {"action": "tool", "tool": "list_files", "argument": "."}
    )
    provider = ScriptedProvider(FakeConfig(), [action_json])

    action = provider.propose_agent_action("msg", [], "safe")

    assert action.action == "tool"
    assert action.tool == "list_files"
    assert provider.prompts[0][1] == "planner"


def test_agent_action_keeps_top_level_tool_params():
    """A model often puts a tool's params at the top level of the action
    instead of nesting them under 'argument'. Those must survive, or a
    natural 'create a file' request silently produces no file."""
    action_json = json.dumps(
        {
            "action": "tool",
            "tool": "write_file",
            "path": "random.txt",
            "content": "some random text",
            "allow_write": True,
        }
    )
    provider = ScriptedProvider(FakeConfig(), [action_json])

    action = provider.propose_agent_action("msg", [], "full_access")

    assert action.tool == "write_file"
    assert action.argument == {
        "path": "random.txt",
        "content": "some random text",
    }


def test_agent_action_prefers_explicit_argument():
    action_json = json.dumps(
        {
            "action": "tool",
            "tool": "write_file",
            "argument": "a.txt :: hi",
            "path": "ignored.txt",
        }
    )
    provider = ScriptedProvider(FakeConfig(), [action_json])

    action = provider.propose_agent_action("msg", [], "full_access")

    assert action.argument == "a.txt :: hi"


def test_propose_tool_plan_parses():
    plan_json = json.dumps(
        {
            "name": "check",
            "explanation": "look around",
            "steps": [
                {
                    "tool": "list_files",
                    "argument": ".",
                    "allow_write": False,
                }
            ],
        }
    )
    provider = ScriptedProvider(FakeConfig(), [plan_json])

    plan = provider.propose_tool_plan("msg", [])

    assert plan.name == "check"
    assert len(plan.steps) == 1


def test_reply_transport_error_is_graceful():
    provider = ScriptedProvider(
        FakeConfig(), error=RuntimeError("down")
    )

    from aegis.core.context import ConversationContext
    from conftest import make_observation

    context = ConversationContext(
        user_message="hi",
        observation=make_observation(),
    )

    reply = provider.reply(context)

    assert "could not reach" in reply


def test_reply_prompt_contains_identity_and_beliefs():
    provider = ScriptedProvider(FakeConfig(), ["ok"])

    from aegis.core.context import ConversationContext
    from conftest import make_observation

    context = ConversationContext(
        user_message="how old am I?",
        owner="Gavin",
        observation=make_observation(),
        stable_beliefs=[
            {
                "title": "Gavin's Age",
                "understanding": "Gavin is 32 years old.",
                "confidence": 100,
                "evidence_count": 1,
            }
        ],
        conversation_history=[("Gavin", "I am 32 years old")],
        memory_actions=["Stored stable belief: Gavin is 32 years old."],
    )

    provider.reply(context)

    prompt = provider.prompts[0][0]
    assert "You are Aegis, Gavin's long-term AI collaborator" in prompt
    assert "Gavin is 32 years old." in prompt
    assert "NEVER say you lack memory" in prompt
    assert "Memory actions performed by the architecture" in prompt
    assert "Gavin: I am 32 years old" in prompt


def test_registry_registers_builtins():
    providers = list_providers()

    assert "mock" in providers
    assert "openai" in providers
    # Gavin runs multiple Ollama registrations (qwen/gemma).
    assert any(name.startswith("ollama") for name in providers)


def test_registry_unknown_provider_raises():
    with pytest.raises(ValueError, match="Unknown provider"):
        create_provider("nonexistent", FakeConfig())


def test_registry_custom_provider():
    @register_provider("test_custom")
    class CustomProvider(Provider):
        def _chat(self, prompt, role="default"):
            return "ok"

    provider = create_provider("test_custom", FakeConfig())

    assert provider.name == "test_custom"


def test_config_model_roles(tmp_path):
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "provider": "ollama",
                "models": {
                    "ollama": {
                        "default": "qwen2.5:7b",
                        "planner": "planner-model",
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    config = Config.load(config_path, project_root=tmp_path)

    assert config.model_for("default") == "qwen2.5:7b"
    assert config.model_for("planner") == "planner-model"
    # unknown role falls back to default
    assert config.model_for("reflection") == "qwen2.5:7b"


def test_model_tier_defaults_to_weak(tmp_path):
    """M1: tier is 'weak' unless a model is explicitly declared strong —
    the safe default, so the architecture carries more for unknown
    models."""
    config = Config(
        {"provider": "ollama_mystery", "model_tiers": {}},
        path=None,
        project_root=tmp_path,
    )

    assert config.model_tier() == "weak"


def test_model_tier_reads_declared_value(tmp_path):
    config = Config(
        {
            "provider": "openai",
            "model_tiers": {"openai": "strong", "ollama_llama3": "weak"},
        },
        path=None,
        project_root=tmp_path,
    )

    assert config.model_tier() == "strong"
    assert config.model_tier(provider="ollama_llama3") == "weak"


def test_model_tier_rejects_garbage(tmp_path):
    config = Config(
        {"provider": "x", "model_tiers": {"x": "genius"}},
        path=None,
        project_root=tmp_path,
    )

    assert config.model_tier() == "weak"


def test_config_save_round_trip(tmp_path):
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps({"provider": "ollama", "models": {}}),
        encoding="utf-8",
    )

    config = Config.load(config_path, project_root=tmp_path)
    config.provider_name = "openai"
    config.set_model("gpt-5.5", provider="openai")
    config.save()

    reloaded = Config.load(config_path, project_root=tmp_path)

    assert reloaded.provider_name == "openai"
    assert reloaded.model_for("default", provider="openai") == "gpt-5.5"
