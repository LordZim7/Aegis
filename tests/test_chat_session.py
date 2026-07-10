import json

import pytest

from aegis.config import Config
from aegis.interface.chat import ChatSession
from aegis.interface.session import AegisSession
from aegis.providers.mock_provider import MockProvider
from aegis.providers.registry import register_provider
from aegis.tools.plan import AgentAction


@register_provider("spy")
class SpyProvider(MockProvider):
    """Mock provider that records agent-action calls and contexts."""

    def __init__(self, config):
        super().__init__(config)
        self.agent_action_calls = []
        self.scripted_action = None
        self.last_context = None

    def propose_agent_action(
        self, user_message, available_tools, access_mode
    ):
        self.agent_action_calls.append(user_message)
        return self.scripted_action

    def reply(self, context):
        self.last_context = context
        return super().reply(context)


@register_provider("listy")
class ListyProvider(SpyProvider):
    """Provider whose perception model returns list-shaped JSON fields —
    the live-model behaviour that crashed the pipeline (Problem 3)."""

    def analyse(self, experience):
        from aegis.providers.base import Provider

        return Provider.analyse(self, experience)

    def _chat(self, prompt, role="default"):
        if "Perception Engine" in prompt:
            return json.dumps(
                {
                    "topic": ["Family", "Personal"],
                    "summary": ["Gavin has three children"],
                    "reason": ["Stated directly", "explicit fact"],
                    "confidence": 80,
                    "importance": ["Medium"],
                    "possible_beliefs": [
                        "Gavin's Children",
                        ["nested", "list"],
                    ],
                }
            )

        return "Noted."


def make_session(tmp_path, provider_name="mock", extra_config=None):
    config_dir = tmp_path / "config"
    config_dir.mkdir(exist_ok=True)  # restarts reuse the same project

    config_data = {
        "name": "Aegis",
        "version": "1.0.0",
        "owner": "Gavin",
        "mission": "test",
        "access_mode": "safe",
        "provider": provider_name,
        "models": {provider_name: {"default": "test-model"}},
        "memory": {"database_path": "data/test.db"},
        "embeddings": {"enabled": False},
        "thresholds": {},
        "matcher": {
            "canonical_titles_path": "config/titles.json"
        },
    }
    config_data.update(extra_config or {})

    (config_dir / "config.json").write_text(
        json.dumps(config_data),
        encoding="utf-8",
    )
    (config_dir / "titles.json").write_text("{}", encoding="utf-8")
    (config_dir / "identity_traits.json").write_text(
        '{"Gamer": ["gaming", "game"],'
        ' "Musician": ["guitar", "music"]}',
        encoding="utf-8",
    )
    (tmp_path / "sample.txt").write_text(
        "hello world\n", encoding="utf-8"
    )

    config = Config.load(
        config_dir / "config.json", project_root=tmp_path
    )
    return AegisSession(config)


@pytest.fixture
def session(tmp_path):
    return make_session(tmp_path)


@pytest.fixture
def chat(session):
    return ChatSession(session)


def test_confirmed_belief_promotes_immediately(session, chat, capsys):
    chat.handle(
        "please save the belief that gavin and aegis are a team"
    )

    belief = session.mind.knowledge.find_belief(
        "Gavin and Aegis are a team"
    )
    assert belief is not None
    assert belief.confidence == 100
    assert len(belief.evidence) == 2

    output = capsys.readouterr().out
    assert "user-confirmed belief" in output


def test_router_tool_feeds_reply(session, chat, capsys):
    chat.handle("list files in the project folder")

    output = capsys.readouterr().out
    assert "Tool: list_files" in output
    assert "(tool: list_files)" in output  # mock reply saw the result


def test_agent_action_skipped_when_router_matches(tmp_path, capsys):
    session = make_session(tmp_path, provider_name="spy")
    chat = ChatSession(session)

    chat.handle("list files in the project folder")

    assert session.provider.agent_action_calls == []


def test_agent_action_used_when_router_misses(tmp_path, capsys):
    # Strong tier: weak tiers discard direct "answer" actions (they
    # parroted prompt-example text in live testing).
    session = make_session(
        tmp_path,
        provider_name="spy",
        extra_config={"model_tiers": {"spy": "strong"}},
    )
    session.provider.scripted_action = AgentAction(
        action="answer", response="direct answer"
    )
    chat = ChatSession(session)

    chat.handle("how are you today?")

    assert session.provider.agent_action_calls == [
        "how are you today?"
    ]
    assert "direct answer" in capsys.readouterr().out


def test_agent_tool_result_feeds_reply(tmp_path, capsys):
    session = make_session(tmp_path, provider_name="spy")
    session.provider.scripted_action = AgentAction(
        action="tool", tool="project_status", argument=""
    )
    chat = ChatSession(session)

    chat.handle("what's the situation with the repo changes?")

    output = capsys.readouterr().out
    assert "Tool: project_status" in output
    assert "(tool: project_status)" in output


def test_readonly_plan_runs_without_confirmation(tmp_path, capsys):
    """Problem 1: a read-only LLM-proposed plan should just run — no
    /run_plan two-turn tax for lookups that change nothing."""
    from aegis.tools.plan import ToolPlan

    session = make_session(tmp_path, provider_name="spy")
    session.provider.scripted_action = AgentAction(
        action="plan",
        plan=ToolPlan(
            name="Usage Discussion",
            steps=[
                {"tool": "memory_search", "argument": "tools",
                 "allow_write": False},
                {"tool": "project_status", "argument": "",
                 "allow_write": False},
            ],
        ),
    )
    chat = ChatSession(session)

    chat.handle("how is your usage of tools these days")

    output = capsys.readouterr().out
    assert "Use /run_plan" not in output
    assert "/run_plan to execute" not in output
    assert "Plan Summary" in output  # it actually ran
    assert session.pending_plan is None


def test_mutating_plan_still_requires_confirmation(tmp_path, capsys):
    """A plan that writes must still be staged behind /run_plan."""
    from aegis.tools.plan import ToolPlan

    session = make_session(tmp_path, provider_name="spy")
    session.provider.scripted_action = AgentAction(
        action="plan",
        plan=ToolPlan(
            name="Write Something",
            steps=[
                {"tool": "write_file",
                 "argument": "notes.txt :: hello",
                 "allow_write": True},
            ],
        ),
    )
    chat = ChatSession(session)

    chat.handle("jot hello into notes.txt for me, you can write")

    output = capsys.readouterr().out
    assert "/run_plan to execute" in output
    assert session.pending_plan is not None


def test_folder_access_request_answered_honestly(tmp_path, capsys):
    """Problem 4, updated for A3: a casual folder-access offer gets an
    honest answer pointing at the explicit grant phrasing — never a
    fabricated append_file plan, and never a silently inferred grant."""
    from aegis.tools.plan import ToolPlan

    session = make_session(tmp_path, provider_name="spy")
    # Even if the LLM would fabricate a plan, the guard intercepts first.
    session.provider.scripted_action = AgentAction(
        action="plan",
        plan=ToolPlan(
            name="Folder Access Plan",
            steps=[
                {"tool": "append_file",
                 "argument": "project_folder/prototypes.txt :: x",
                 "allow_write": True},
            ],
        ),
    )
    chat = ChatSession(session)

    chat.handle(
        "i would love for you to have access to a certain folder that i "
        "could give you access to and then you could just prototype "
        "stuff inside there"
    )

    output = capsys.readouterr().out.lower()
    assert "set working directory" in output
    assert "append_file" not in output
    assert session.provider.agent_action_calls == []
    # No grant happened — the workspace is untouched.
    assert session.tool_context.workspace_root == session.config.project_root


def test_normal_file_request_not_caught_by_folder_guard(tmp_path, capsys):
    """The guard must not swallow ordinary file operations that merely
    mention a folder."""
    session = make_session(tmp_path, provider_name="spy")
    chat = ChatSession(session)

    chat.handle("list the python files in the project folder")

    output = capsys.readouterr().out
    assert "Tool: list_files" in output


def test_agent_write_with_top_level_params_creates_file(tmp_path, capsys):
    """End to end: 'create a text file with random text' where the model
    returns path/content as top-level action keys must actually write the
    file (full_access grants permission)."""
    session = make_session(tmp_path, provider_name="spy")
    session.set_access_mode("full_access")
    session.provider.scripted_action = AgentAction(
        action="tool",
        tool="write_file",
        argument={"path": "random.txt", "content": "the moon borrowed a ladder"},
        allow_write=True,
    )
    chat = ChatSession(session)

    chat.handle(
        "create a text file with some random text inside, you have my "
        "full permission"
    )

    written = tmp_path / "random.txt"
    assert written.exists()
    assert written.read_text(encoding="utf-8").strip() == (
        "the moon borrowed a ladder"
    )


def test_follow_up_explains_permission_failure(session, chat, capsys):
    """After a blocked write, 'why couldn't you, is it a permission
    error?' must get an accurate permission answer, not a guess."""
    chat.handle("create file secret.txt with hello")  # safe mode, no grant
    capsys.readouterr()  # clear

    chat.handle("why couldn't you do that, is it a permission error?")

    output = capsys.readouterr().out.lower()
    assert "permission" in output
    # It was answered deterministically, and the failure was consumed.
    assert session.last_tool_failure is None


def test_follow_up_explains_format_failure(tmp_path, capsys):
    """After a malformed-argument failure (permission granted), the
    follow-up must say it was NOT a permission problem."""
    session = make_session(tmp_path)
    session.set_access_mode("full_access")
    chat = ChatSession(session)

    # Force a malformed write outcome directly through the run path.
    from aegis.tools.base import ToolResult

    chat._record_tool_outcome(
        ToolResult(
            "write_file",
            False,
            "I need a path and content separated by '::', like: "
            "path/to/file :: the text to write.",
        )
    )

    chat.handle("why did that fail?")

    output = capsys.readouterr().out.lower()
    assert "not a permission" in output or "wasn't a permission" in output


def test_reply_prompt_forbids_memory_narration():
    """The reply prompt must instruct the model not to narrate memory or
    invent topics — the llama3 'I remember that Gavin...' artifact."""
    from aegis.prompts import REPLY_PROMPT

    assert 'I remember that Gavin' in REPLY_PROMPT
    assert "do NOT" in REPLY_PROMPT or "do not" in REPLY_PROMPT.lower()


def test_casual_test_mention_does_not_run_tests(tmp_path, capsys):
    session = make_session(tmp_path, provider_name="spy")
    session.provider.scripted_action = AgentAction(
        action="tool", tool="run_tests", argument=""
    )
    chat = ChatSession(session)

    chat.handle("i was testing my patience today")

    output = capsys.readouterr().out
    assert "Tool: run_tests" not in output


def test_list_shaped_perception_survives_full_turn(tmp_path, capsys):
    """End-to-end Problem 3: a real perception model returning list-shaped
    fields must flow through the whole turn — fast-path facts, cognitive
    cycle, store, retrieval — without crashing."""
    session = make_session(tmp_path, provider_name="listy")
    session.provider.scripted_action = None
    chat = ChatSession(session)

    chat.handle("ok my name is gavin and i have 3 children")
    # A follow-up exercises retrieval over the stored observation.
    chat.handle("what should i cook tonight")

    belief = session.mind.knowledge.find_belief("Gavin's Children")
    assert belief is not None
    assert "3 children" in belief.understanding

    output = capsys.readouterr().out
    assert "went wrong" not in output  # error boundary never triggered


def test_pipeline_crash_degrades_gracefully(session, chat, capsys):
    """Structural cause B: a crash mid-pipeline must not abort the turn
    silently. The user should still get a reply, and the technical
    detail must be surfaced (not swallowed)."""
    def boom(*args, **kwargs):
        raise RuntimeError(
            "Error binding parameter 4: type 'list' is not supported"
        )

    session.cycle.process = boom

    # Must not raise out of the turn.
    chat.handle("ok my name is gavin and i have 3 children")

    output = capsys.readouterr().out
    assert "Aegis >" in output  # a graceful reply was still produced


def test_pipeline_crash_surfaces_detail_via_engine(tmp_path):
    """The failure reaches the conversation layer as events, so the GUI
    can render it instead of only a status-bar blip."""
    from aegis.interface.engine import AegisEngine

    session = make_session(tmp_path)
    engine = AegisEngine(session)

    def boom(*args, **kwargs):
        raise RuntimeError("boom in the pipeline")

    session.cycle.process = boom

    result = engine.send("hello there")

    assert result.replies  # a reply event exists
    joined = " ".join(
        str(payload) for _, payload in result.events
    )
    assert "boom in the pipeline" in joined


def test_tool_results_remembered_as_experiences(session, chat, capsys):
    before = len(session.mind.knowledge.working.experiences)

    chat.handle("list files in the project folder")

    experiences = session.mind.knowledge.working.experiences
    tool_experiences = [
        experience
        for experience in experiences[before:]
        if experience.source == "tool"
    ]
    assert len(tool_experiences) == 1
    assert "list_files" in tool_experiences[0].content


def test_full_access_mode_guidance(session, chat, capsys):
    chat.handle("can you have full access and do everything?")

    output = capsys.readouterr().out
    assert "/full_access on" in output


def test_memory_search_results_reach_the_reply(tmp_path, capsys):
    """Problem 5: after a memory_search, the retrieved hits must land in
    the reply context's retrieved_memories (the 'answer from this first'
    block), not just the tool panel."""
    from aegis.core.models import Belief

    session = make_session(tmp_path, provider_name="spy")
    belief = Belief(
        "Gavin's Interest: The Guitar",
        "Gavin enjoys playing the guitar.",
        95,
    )
    session.mind.knowledge.add_belief(belief)

    session.provider.scripted_action = AgentAction(
        action="tool", tool="memory_search", argument="guitar"
    )
    chat = ChatSession(session)

    chat.handle("recall what you know about my guitar playing")

    context = session.provider.last_context
    titles = [m["title"] for m in context.retrieved_memories]
    assert "Gavin's Interest: The Guitar" in titles


def test_tool_details_render_as_lines_not_list_repr(tmp_path):
    """Tool details must render as readable lines in the prompt, never as
    a raw Python list repr."""
    from aegis.core.context import ConversationContext
    from aegis.prompts import build_reply_prompt
    from aegis.tools.base import ToolResult
    from conftest import make_observation

    context = ConversationContext(
        user_message="recall my guitar",
        observation=make_observation(),
        tool_result=ToolResult(
            "memory_search",
            True,
            "Found 1 relevant memory.",
            details=["[stable_belief] Gavin's Interest: The Guitar: x"],
        ),
    )

    prompt = build_reply_prompt(context)

    assert "[stable_belief] Gavin's Interest: The Guitar: x" in prompt
    assert "['[stable_belief]" not in prompt  # not a list repr


def test_stale_beliefs_flow_into_reply(session, chat, capsys):
    from aegis.core.models import Belief

    belief = Belief("Learning Style", "learns by building", 95)
    belief.status = "needs_confirmation"
    session.mind.knowledge.add_belief(belief)

    chat.handle("hello there")

    output = capsys.readouterr().out
    assert "(stale: Learning Style)" in output
