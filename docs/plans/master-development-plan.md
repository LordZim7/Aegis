# Project Aegis - Master Development Plan

## Vision

Project Aegis is not another chatbot.

It is the foundation for a lifelong cognitive architecture capable of learning, reasoning, remembering, planning and improving over time.

Every decision should prioritise architecture, maintainability and extensibility over quick fixes.

The project should be built LEGO style:

* Small components
* Clear responsibilities
* Independent modules
* Well-defined interfaces
* Easy testing
* Easy replacement

Never sacrifice architecture for speed.

---

## PHASE 1 - STABILISE THE FOUNDATION

### Goal

Create a reliable platform before adding more intelligence.

### Tasks

* Review entire project structure.
* Remove duplicate logic.
* Simplify module responsibilities.
* Standardise naming conventions.
* Improve documentation.
* Improve logging.
* Ensure every module has clear ownership.

### Success Criteria

* Every module has one responsibility.
* No duplicated code.
* Project layout is obvious to a new developer.

---

## PHASE 2 - CONVERSATION ENGINE (Highest Priority)

### Problem

Aegis behaves like a stateless tool runner instead of a conversational assistant.

#### Example failure

User: "I'm 32 years old."

User: "How old am I?"

Current response:

> "I don't know."

Expected response:

> "You're 32 years old."

This indicates that recent conversation is not being used correctly.

### Objectives

Refactor Aegis so conversation becomes the primary source of truth.

Priority order:

1. Current user message
2. Recent conversation
3. Working memory
4. Long-term memory
5. Project context
6. Tool execution
7. External search

Project files should never override conversation.

### Build a Context Pipeline

Create a dedicated `ContextBuilder` responsible for assembling everything the model sees.

Responsibilities:

* System prompt
* Recent conversation
* Working memory
* Long-term memory
* Project context (only when needed)
* Relevant file contents
* Tool results

Pseudo workflow:

```
ContextBuilder
      ↓
System Prompt
      ↓
Conversation History
      ↓
Working Memory
      ↓
Long-Term Memory
      ↓
Project Context (if required)
      ↓
Relevant Files (if required)
      ↓
LLM
```

### Conversation History

Always include enough recent messages for coherent dialogue.

Requirements:

* Preserve user and assistant turns.
* Configurable history length.
* Token-aware truncation.
* Never remove the most recent exchanges.

### Working Memory

Implement a lightweight working memory for the current session.

Examples:

```
User: "I'm 32."
      ↓
working_memory.age = 32

User: "My dog is Max."
      ↓
working_memory.dog_name = "Max"
```

Characteristics:

* Fast
* Temporary
* Session-based
* Automatically updated

### Intent Classification

Before using tools, determine the user's intent.

Possible intents:

* Conversation
* Memory
* Coding
* Planning
* Debugging
* Project
* Documentation
* File editing
* General knowledge

Examples:

```
"How old am I?"            → Memory
"Read MAINPLAN.txt"        → Project
"Summarise our chat"       → Conversation
```

Intent determines which context sources are loaded.

### Conditional Project Context

Project context must only be loaded when appropriate.

Incorrect behaviour:

```
Conversation question
      ↓
MAINPLAN.txt loaded
```

Correct behaviour:

```
Conversation question → Conversation history loaded
Project question      → Project context loaded
```

### Tool Usage Policy

Tools are the final option, not the first.

Decision tree:

```
Can this be answered from the conversation?
      ↓ Yes → Answer immediately.
      ↓ No
Can it be answered from memory?
      ↓ Yes → Answer.
      ↓ No
Does it require project information?
      ↓ Yes → Run project tools.
      ↓ No → Respond normally.
```

### Prompt Refactor

Avoid prompts that bias the model toward project tools.

Instead instruct the model to:

* Prefer conversation.
* Prefer memory.
* Use reasoning first.
* Use tools only when necessary.
* Use project files only for project-related questions.

### Conversation Unit Tests

Required tests:

**Test 1**
User: "I'm 32."
Question: "How old am I?"
Expected: 32

**Test 2**
User: "My dog is Max."
Question: "What's my dog's name?"
Expected: Max

**Test 3**
User: "My favourite colour is blue."
Question: "What's my favourite colour?"
Expected: Blue

**Test 4**
Conversation question.
Expected: No project tools executed.

**Test 5**
Project question.
Expected: Project tools executed.

**Test 6**
Summarise conversation.
Expected: Uses recent dialogue.

---

## PHASE 3 - MEMORY SYSTEM

### Goal

Separate memory into clear layers.

* **Working Memory** — current conversation.
* **Episodic Memory** — events.
* **Semantic Memory** — facts.
* **Beliefs** — stable conclusions.
* **Identity** — persistent user profile.
* **Project Knowledge** — repository understanding.

Every memory type should have independent storage and retrieval.

---

## PHASE 4 - REASONING ENGINE

Separate reasoning from memory.

Responsibilities:

* Solve problems.
* Generate hypotheses.
* Compare solutions.
* Detect contradictions.
* Explain decisions.

Reasoning should consume memory but never own it.

---

## PHASE 5 - PLANNING ENGINE

Create a planner capable of:

* Breaking goals into tasks.
* Tracking progress.
* Detecting blockers.
* Replanning automatically.
* Creating executable workflows.

---

## PHASE 6 - TOOL FRAMEWORK

Every tool should expose:

* Name
* Description
* Inputs
* Outputs
* Side effects
* Capability metadata

The LLM should discover tools dynamically instead of relying on hardcoded knowledge.

---

## PHASE 7 - USER INTERFACE

Current UI is too limited.

### Goals

* Modern chat interface.
* Markdown rendering.
* Syntax highlighting.
* Code blocks.
* File upload.
* Drag and drop.
* Image support.
* Tool output panels.
* Streaming responses.
* Conversation search.
* Memory inspector.
* Context inspector.
* Token usage display.
* Debug mode.
* Project explorer.
* Multi-tab conversations.

The UI should become a true development environment for Aegis.

---

## PHASE 8 - OBSERVABILITY

Improve visibility into Aegis' internal reasoning.

### Features

* Context viewer.
* Prompt viewer.
* Memory retrieval logs.
* Tool execution timeline.
* Decision traces.
* Performance metrics.
* Token accounting.
* Latency measurements.

Developers should always understand why Aegis produced an answer.

---

## PHASE 9 - TESTING

Expand automated testing.

### Coverage should include

* Conversation memory.
* Memory retrieval.
* Context assembly.
* Intent classification.
* Tool routing.
* Planning.
* Reasoning.
* UI interactions.
* Regression tests.
* Performance tests.

Every bug should become a permanent automated test.

---

## PHASE 10 - LONG-TERM COGNITIVE ARCHITECTURE

Only after previous phases are stable.

### Potential future systems

* Reflection.
* Self-evaluation.
* Goal management.
* Skill acquisition.
* Belief revision.
* Curiosity engine.
* Autonomous learning.
* Knowledge graph.
* World model.
* Multi-agent reasoning.
* Personality evolution.
* Lifelong memory consolidation.

These systems should build on a stable foundation rather than compensate for weaknesses in conversation or memory.

---

## Development Principles

Every contribution should follow these rules:

1. Architecture before speed.
2. Prefer simple, composable modules.
3. Minimise coupling between systems.
4. Make behaviour observable and debuggable.
5. Write tests alongside new features.
6. Avoid hidden state.
7. Document design decisions.
8. Refactor instead of patching when appropriate.
9. Use tools only when reasoning or context is insufficient.
10. Treat the active conversation as the primary source of truth.

---

## Implementation Status (living section)

- Phase 1 Foundation, Phase 2 Conversation, Phase 3 Cognitive Learning
  (evidence, curiosity, observations, reflection, beliefs, identity):
  **done** — see docs/plans/curiosity-implementation-plan.md.
- Belief revision (negative/positive evidence, retraction): **done** —
  added beyond the original plan; beliefs weaken, retract, and revive
  by evidence. `/forget` and natural denials work.
- **Episodic memory: done** (plan adjustment, 2026-07-08). The memory
  layers appendix listed Episodic Memory as a layer; it was pulled
  forward ahead of Phases 4-5 because a lifelong collaborator must
  remember shared history across sessions. Past sessions consolidate
  into daily episode summaries at startup, retrievable in conversation
  ("what did we talk about yesterday?"), shown in /memory, and included
  in every reply context. Working memory now loads only the recent tail
  of raw experiences — long-term knowledge lives in beliefs and
  episodes, not an ever-growing transcript.
- **Semantic retrieval: done** (2026-07-08). EmbeddingRetriever with
  local nomic-embed-text, cached vectors, keyword merge, circuit-breaker
  fallback. Memories are found by meaning.
- **Phase 4 Reasoning Engine: done** (2026-07-08). core/reasoner.py —
  conclusions drawn from retrieved memory with mechanical confidence,
  conflict detection, and persisted decision traces (/reason,
  /decisions). Deliberative questions route through it automatically.
- Phase 8 Observability: largely done — /context, /why, /reason,
  /decisions, /reflect report, reflection journal, activity panel.
- **Phase 5 Planning Engine: done** (2026-07-08). core/goal_planner.py —
  goals break into gated LLM-proposed tasks, progress tracks from
  conversation ("I finished X" / "I'm stuck on Y"), blocked tasks get
  replanned alternatives, active goals live in every reply context.
  /goals, /goal commands.
- **Phase 11 Cognitive Rhythm: done** (2026-07-08). core/rhythm.py —
  awake/idle/sleeping heartbeat; idle runs one light maintenance step
  per tick, sleep runs one deep reflection; cognition lock keeps
  background thinking and live turns mutually exclusive. /rhythm
  command, desktop status bar + activity stream.
- **Phase 6 Tool Framework: done** (2026-07-09). Every tool is now
  self-describing — src/aegis/tools/base.py adds declarative `inputs`
  (typed ToolParam with aliases), `returns`, and `capabilities` tags,
  plus `encode_arguments`/`spec`/`describe`. Each tool owns the encoding
  of its own arguments, so the hardcoded per-tool branches were deleted
  from ToolPlanner: adding a tool needs no central code. The LLM is
  shown structured tool docs (prompts.render_tools) instead of a raw
  dict dump, and /tools renders full descriptions. Covered by
  tests/test_tool_metadata.py.
- **Tiering M4+M5 and Agency A3+B1: done** (2026-07-09). Required-input
  validation (`Tool.missing_inputs` / `ToolPlanner.validate`) turns
  doomed tool calls into one clarifying question; weak-tier models get
  the same guard on every plan step while strong tiers keep latitude.
  Natural workspace switching ("set working directory to my documents
  folder") confirms new roots and switches granted ones silently.
  `find_files` / `search_text` give sandboxed, capped find-and-search
  with deterministic router phrases ("find all my pdfs").
- **Safety hardening** (2026-07-09): `data/aegis.db` is backed up daily
  at startup (14 kept, `data/backups/`), and the persistent access mode
  default returned to `safe` — full access is a per-session, deliberate
  toggle.
- **Tiering M3+M6: done** (2026-07-09). Few-shot exemplars render in
  the structured prompts only for weak-tier carriers, and an optional
  `"structured_provider"` in config.json routes the JSON calls
  (perception, agent actions, tool plans) to a second provider — local
  chat with a strong model on exactly the calls weak models fumble.
- **Agency B2+B3+A4: done** (2026-07-09). Act-don't-ask policy —
  reads/new files run free, overwrite/replace/move/delete always
  confirm with a preview, even in full access. delete_file goes to
  .aegis_trash (recoverable), move_file never overwrites. The working
  directory is visible and changeable in the desktop status bar
  (folder dialog) and web Settings (POST /api/workspace).
- Remaining: agency B4 acceptance script, Theme C guided
  self-improvement (C1-C4); tiering M7/M8 (scorecard, eval harness);
  Phase 7 UI polish, Phase 9 broader test coverage, Phase 10/12
  long-term.

## Definition of Success

Project Aegis should eventually feel less like a chatbot and more like a continuously thinking cognitive operating system.

A successful implementation will:

* Maintain coherent conversations over long sessions.
* Remember relevant information naturally.
* Understand when to use conversation, memory, project knowledge or tools.
* Explain its reasoning.
* Be easy to extend without architectural rewrites.
* Remain modular, testable and maintainable as new cognitive capabilities are added.
