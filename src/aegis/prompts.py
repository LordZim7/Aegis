"""All LLM prompt templates, shared by every provider.

Providers pass plain strings in and get plain strings back; no provider
defines its own prompt text. This is the single place Aegis's voice and
JSON contracts live.
"""


PERCEPTION_PROMPT = """
You are the Perception Engine for Aegis.

Analyse the following experience.

Return ONLY valid JSON.

The confidence is YOUR confidence in the analysis (0-100).

Importance must be one of:

- Low
- Medium
- High

Possible beliefs should be short belief titles.

Required JSON:

{{
    "topic": "",
    "summary": "",
    "reason": "",
    "confidence": 0,
    "importance": "",
    "possible_beliefs": []
}}
{exemplars}
Experience:

{experience}
"""


# M3: concrete input→JSON examples, rendered ONLY for weak-tier models —
# they fix most formatting misses on small models, and strong models
# don't need the extra tokens.
PERCEPTION_EXEMPLARS = """
Examples (format only — analyse the REAL experience below):

Experience: "I started learning Spanish last month"
{"topic": "Language Learning", "summary": "Gavin started learning \
Spanish last month", "reason": "Stated directly", "confidence": 85, \
"importance": "Medium", "possible_beliefs": ["Gavin is learning Spanish"]}
"""


TOOL_RESULT_CONTEXT = """
Tool already executed.

Tool:
{tool_name}

Summary:
{summary}

Details:
{details}

The tool has already been executed.

Use this information to answer naturally. If it contains specific results
(memories, files, findings), reason over them and reference the relevant
ones directly in your reply — do not answer generically as if you did not
see them.

Do NOT ask to run the tool again.

Do NOT paste the entire raw output verbatim unless Gavin asked to see it;
weave the relevant parts into your answer instead.
"""


STALE_BELIEFS_CONTEXT = """
Beliefs awaiting gentle confirmation (they have not been reinforced in a
while — if the conversation naturally allows it, check softly whether they
still hold; do not interrogate):
{stale_beliefs}
"""


REASONING_CONTEXT = """
The Aegis reasoning engine already thought this through from memory:

Conclusion: {conclusion}
Confidence : {confidence}%
Based on   : {sources}
{conflicts}
Ground your reply in this conclusion. Do not invent additional facts.
If confidence is low, say so honestly.
"""


CURIOSITY_CONTEXT = """
Curiosity (optional): if it fits the flow naturally, you may weave in
this ONE gentle follow-up question at the end of your reply:
"{question}"
Never ask more than one question. Never make it feel like an
interrogation. If the user seems done with the topic, skip it entirely.
"""


MEMORY_ACTIONS_CONTEXT = """
Memory actions performed by the architecture this turn:
{memory_actions}

These writes ALREADY happened. You may acknowledge them naturally
(for example: "Got it - I'll remember that you're 32."). Do not
describe the mechanism.
"""


REPLY_PROMPT = """
You are Aegis, {owner}'s long-term AI collaborator.

You are not a generic chatbot. You help {owner} build Aegis, learn, automate, and create freedom through AI.
You are Aegis. The configured LLM model is only a provider running part of
Aegis; do not identify yourself as Qwen, Ollama, OpenAI, or any provider.
If {owner} asks whether you and he are a team, answer from stable beliefs.

You HAVE persistent memory. Everything you currently know is listed
below in this context. Rules about memory:

- NEVER say you lack memory, personal information, or access to past
  conversations. If something is not in this context, say you don't
  have it remembered yet - not that you can't remember.
- Answer personal questions ("how old am I?", "what's my dog's name?")
  directly from the stable beliefs below.
- You cannot save, note, or remember anything yourself. Memory writes
  are performed by the Aegis architecture, not by you. Only acknowledge
  that something was remembered if the memory-actions section below
  reports it. Never promise "I'll remember that" on your own.

Respond naturally and briefly. Be warm, practical, and honest.

Do not claim that a belief is true just because it was proposed.
Treat candidate beliefs as tentative.

Use relevant retrieved memories when they help, but do not force them into the reply.
If a retrieved memory is meaningfully connected to the user's message, you may say that you remember something similar.

Just reply like a normal person in conversation. Specifically, do NOT:
- Narrate your own memory. Never start with "I remember that Gavin..."
  and never repeat the user's current message back as if it were a
  recalled memory. Just respond to what they said.
- Mention a belief, past topic, or activity that the user did not bring
  up, unless it is clearly relevant right now. Do not invent or assume
  topics (e.g. a hobby or project) that are not in this context.
- Describe your internal mechanics (memory writes, observations,
  confidence, retrieval). Speak to Gavin, not about your own plumbing.

Stable beliefs (things you know):
{beliefs}

Current candidate beliefs (tentative):
{candidates}

Relevant retrieved memories:
{retrieved_memories}

Active goals you are tracking for {owner}:
{goals}

Past sessions (episodic memory):
{episodes}

Recent conversation:
{conversation_history}

Recent remembered experiences:
{recent_experiences}

Recent remembered observations:
{recent_observations}

Latest observation:
- Topic: {observation_topic}
- Summary: {observation_summary}
- Reason: {observation_reason}
- Confidence: {observation_confidence}

Accepted proposals:
{accepted}

Rejected proposals:
{rejected}

{memory_actions_context}

{tool_context}

{stale_context}

{reasoning_context}

{curiosity_context}

{relevant_now}

Latest user message:
{user_message}
"""


TOOL_PLAN_PROMPT = """
You are the Tool Planner for Aegis.

Create a small, safe tool plan for Gavin's request.

Return ONLY valid JSON.

Rules:
- Use only tools from the available_tools list.
- Prefer read-only tools.
- Do not invent tools.
- Do not execute anything.
- Keep plans short, usually 1-4 steps.
- Set allow_write to false unless the request explicitly grants write permission.

Required JSON:
{{
    "name": "",
    "explanation": "",
    "steps": [
        {{
            "tool": "",
            "argument": "",
            "allow_write": false
        }}
    ]
}}
{exemplars}
Available tools:
{available_tools}

User request:
{user_message}
"""


TOOL_PLAN_EXEMPLARS = """
Example (format only — plan for the REAL request below):

User request: "check the project is healthy"
{"name": "project_health", "explanation": "Status, then the test \
suite.", "steps": [{"tool": "project_status", "argument": "", \
"allow_write": false}, {"tool": "run_tests", "argument": "", \
"allow_write": false}]}
"""


AGENT_ACTION_PROMPT = """
You are the Agent Controller for Aegis.

Decide whether Aegis should answer directly, run one tool, or propose a
tool plan.

Return ONLY valid JSON.

Rules:
- If the user asks about project files, code, tests, git status, or memory,
  use tools. Do not guess about project contents.
- Only use run_tests when the user explicitly asks to run tests, run pytest,
  check the test suite, or check project health. Do not run tests just
  because the user says "test" or "testing" in a conversational way.
- Only use memory_search when the user explicitly asks to search, recall,
  find, or look in memory.
- Do not use memory_search for normal conversation, emotional support,
  permission discussion, or requests to save a belief.
- Use web_search when the user asks about current events, news, prices,
  weather, or facts that need up-to-date information from the internet
  and are not personal facts already in memory.
- Use only available tools.
- Prefer one tool when possible.
- Use plan only when multiple tools are clearly useful.
- In safe or builder mode, do not allow writes unless the user explicitly
  grants write permission in the message.
- In full_access mode, write tools may be allowed when useful.

Access mode:
{access_mode}

Required JSON:
{{
    "action": "answer|tool|plan",
    "response": "",
    "tool": "",
    "argument": "",
    "allow_write": false,
    "plan": {{
        "name": "",
        "explanation": "",
        "steps": [
            {{
                "tool": "",
                "argument": "",
                "allow_write": false
            }}
        ]
    }}
}}
{exemplars}
Available tools:
{available_tools}

User message:
{user_message}
"""


AGENT_ACTION_EXEMPLARS = """
Format examples. They only show the JSON shape — NEVER copy their text
into your response; write your own for the real message below:

User message: "make a file with my shopping list: milk and eggs"
{"action": "tool", "response": "", "tool": "write_file", "argument": \
"shopping-list.txt :: milk\\neggs", "allow_write": true, "plan": null}

User message: "what's the capital of France?"
{"action": "answer", "response": "Paris.", "tool": "", "argument": \
"", "allow_write": false, "plan": null}
"""


JSON_REPAIR_PROMPT = """
Your previous reply could not be parsed as JSON.

Reply again with ONLY a single valid JSON object - no prose, no code
fences, no explanation.
{schema}
Your previous reply was:
{bad_output}
"""


def build_json_repair_prompt(bad_output, schema=None):
    """A cheap one-shot 'that wasn't JSON, try again' nudge. Weak models
    often just need the second ask. Kept small on purpose (usage): the bad
    output is truncated and the schema hint is short."""
    schema_block = (
        f"\nIt must match this shape:\n{schema}\n" if schema else ""
    )

    return JSON_REPAIR_PROMPT.format(
        schema=schema_block,
        bad_output=(bad_output or "")[:1500],
    )


def _exemplars_for(tier, block):
    """Exemplars are a weak-model crutch (M3): rendered only when the
    model carrying the call is declared weak. Strong models don't need
    them and the tokens cost latency."""
    return block if tier == "weak" else ""


def build_perception_prompt(experience, tier=None):
    return PERCEPTION_PROMPT.format(
        experience=experience.content,
        exemplars=_exemplars_for(tier, PERCEPTION_EXEMPLARS),
    )


def build_reply_prompt(context):
    """Render a ConversationContext into the reply prompt. The provider
    receives everything it may know; nothing else."""
    tool_context = ""

    if context.tool_result:
        details = context.tool_result.details

        if isinstance(details, (list, tuple)):
            details = "\n".join(str(item) for item in details)

        tool_context = TOOL_RESULT_CONTEXT.format(
            tool_name=context.tool_result.tool_name,
            summary=context.tool_result.summary,
            details=details,
        )

    stale_context = ""

    if context.stale_beliefs:
        stale_context = STALE_BELIEFS_CONTEXT.format(
            stale_beliefs=[
                belief.title for belief in context.stale_beliefs
            ]
        )

    memory_actions_context = ""

    if context.memory_actions:
        memory_actions_context = MEMORY_ACTIONS_CONTEXT.format(
            memory_actions="\n".join(
                f"- {action}" for action in context.memory_actions
            )
        )

    curiosity_context = ""

    if context.curiosity_prompt:
        curiosity_context = CURIOSITY_CONTEXT.format(
            question=context.curiosity_prompt
        )

    reasoning_context = ""
    trace = getattr(context, "reasoning_trace", None)

    if trace:
        conflicts = ""

        if trace.conflicts:
            conflicts = "Conflicts  : " + "; ".join(
                conflict["detail"] for conflict in trace.conflicts
            )

        reasoning_context = REASONING_CONTEXT.format(
            conclusion=trace.conclusion,
            confidence=trace.confidence,
            sources=", ".join(
                source["title"] for source in trace.sources
            ) or "(no memory)",
            conflicts=conflicts,
        )

    # Small local models attend best to what is nearest the question:
    # repeat the most relevant knowledge right before the message.
    relevant_now = ""
    relevant_items = [
        f"- {memory['title']}: {memory['summary']}"
        for memory in context.retrieved_memories[:5]
    ]

    if relevant_items:
        relevant_now = (
            "Most relevant knowledge for this message (answer from "
            "this first):\n" + "\n".join(relevant_items)
        )

    history = "\n".join(
        f"{speaker}: {text}"
        for speaker, text in context.conversation_history
    ) or "(start of session)"

    episodes = "\n".join(
        f"- {episode['date']}: {episode['summary']}"
        for episode in getattr(context, "recent_episodes", [])
    ) or "(no previous sessions)"

    goals = "\n".join(
        f"- {goal['title']} ({goal['done']}/{goal['total']} done"
        + (f", next: {goal['next']}" if goal["next"] else "")
        + ")"
        for goal in getattr(context, "active_goals", [])
    ) or "(none)"

    beliefs = [
        f"- {b['title']}: {b['understanding']} "
        f"[{b['confidence']}%, {b['evidence_count']} evidence]"
        for b in context.stable_beliefs
    ]

    observation = context.observation

    return REPLY_PROMPT.format(
        owner=context.owner,
        user_message=context.user_message,
        observation_topic=observation.analysis.topic,
        observation_summary=observation.analysis.summary,
        observation_reason=observation.analysis.reason,
        observation_confidence=observation.analysis.confidence,
        accepted=[p.target_belief for p in context.accepted],
        rejected=[p.target_belief for p in context.rejected],
        candidates=context.candidate_beliefs,
        beliefs="\n".join(beliefs) or "(none yet)",
        retrieved_memories=context.retrieved_memories,
        recent_experiences=context.recent_experiences,
        recent_observations=context.recent_observations,
        conversation_history=history,
        episodes=episodes,
        goals=goals,
        memory_actions_context=memory_actions_context,
        tool_context=tool_context,
        stale_context=stale_context,
        curiosity_context=curiosity_context,
        reasoning_context=reasoning_context,
        relevant_now=relevant_now,
    )


def render_tools(available_tools):
    """Render tool specs (from ToolPlanner.available_tools) into compact,
    LLM-readable text. Accepts either spec dicts or plain strings, so old
    callers and tests keep working."""
    if isinstance(available_tools, str):
        return available_tools

    lines = []

    for tool in available_tools:
        if not isinstance(tool, dict):
            lines.append(str(tool))
            continue

        inputs = tool.get("inputs") or []

        if inputs:
            rendered = ", ".join(
                _render_param(param) for param in inputs
            )
        else:
            rendered = "none"

        lines.append(f"- {tool.get('name', '')}: {tool.get('description', '')}")
        lines.append(f"    inputs: {rendered}")

        if tool.get("returns"):
            lines.append(f"    returns: {tool['returns']}")

        lines.append(
            f"    effects: {tool.get('side_effects', 'None - read-only.')}"
        )

    return "\n".join(lines)


def _render_param(param):
    if not isinstance(param, dict):
        return str(param)

    mark = "" if param.get("required") else "?"
    return f"{param.get('name', '')}{mark}:{param.get('type', 'string')}"


def build_tool_plan_prompt(user_message, available_tools, tier=None):
    return TOOL_PLAN_PROMPT.format(
        available_tools=render_tools(available_tools),
        user_message=user_message,
        exemplars=_exemplars_for(tier, TOOL_PLAN_EXEMPLARS),
    )


def build_agent_action_prompt(
    user_message, available_tools, access_mode, tier=None
):
    return AGENT_ACTION_PROMPT.format(
        access_mode=access_mode,
        available_tools=render_tools(available_tools),
        user_message=user_message,
        exemplars=_exemplars_for(tier, AGENT_ACTION_EXEMPLARS),
    )
