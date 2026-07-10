# Tool Usage Fixes — Investigation Findings (2026-07-09)

Companion to [tool-usage-fixes.md](tool-usage-fixes.md). That doc was
written from a pasted transcript *without* reading the code; this doc is
the result of verifying every hypothesis against the real implementation.

**Status: findings only. No code changed yet.** Tomorrow: "use
tool-usage-fixes-findings.md and fix the issues" → execute the plan
below, test-first, in the recommended order.

**Guardrails for the fix session** (from AGENTS.md / Development
Principles): write the test before the fix (Principle 5; `tests/`
mirrors `src/`); keep patches minimal and prefer fixing the seam;
cognition never `print()`s (emit via the `Output` sink); the full pytest
suite must stay green (`.venv\Scripts\python.exe -m pytest`).

---

## Two structural root causes (fix these, not just the symptoms)

### A. The planner is not strictly driven by tool contracts — the real gap is argument encoding

- The Phase-6 permission **boolean plumbs through correctly** (the doc's
  "JSON field vs CLI flag" fear is unfounded):
  `sanitize_tool_request` sets `request["allow_write"]`
  ([planner.py:44](../src/aegis/tools/planner.py)) → `run_tool_plan`
  passes it ([chat.py:411](../src/aegis/interface/chat.py)) →
  `registry.run` gates on it
  ([registry.py:38](../src/aegis/tools/registry.py)).
- The actual leak: [`ToolPlanner._normalize_argument`](../src/aegis/tools/planner.py:59)
  only routes through the tool's own `encode_arguments` **when
  `argument` is a dict** (planner.py:70-71). If the LLM returns
  `argument` as a bare string (`"path=path content:text"`) or scatters
  `path`/`content`/`allow_write` as sibling keys of the step, the raw
  string reaches `run()` and the tool's `::` wire format is never built.
  Small local models free-form constantly → this fires often.
- Confirmation is also not capability-aware:
  [`_try_agent_action`](../src/aegis/interface/chat.py:547) parks
  **every** proposed plan behind `/run_plan`, read-only or not.

### B. Pipeline failures abort the turn and surface only as a raw error string

- No try/except around the ingestion pipeline in
  [`ChatSession.handle`](../src/aegis/interface/chat.py:74) or
  [`AegisEngine.send`](../src/aegis/interface/engine.py:68).
- When `session.cycle.process()` (chat.py:189) or evidence persistence
  raises, it bubbles to the outermost UI handler only — desktop
  [app.py:849](../src/aegis/interface/desktop/app.py) → status bar
  `Error: {e}`; web [server.py:168](../src/aegis/interface/web/server.py)
  → `notice: Error: {e}`. The reply (chat.py:228) is never reached.
- That is exactly why Problem 3's crashes were near-invisible: a
  status-bar error, no conversational fallback, belief pipeline silently
  skipped. Violates vision.md Principle 5 ("reasoning is explainable").
- **Fix direction:** wrap the cognitive pipeline (perceive → observe →
  persist evidence) so a failure degrades to an honest reply ("I didn't
  quite catch that — mind repeating it?") and is logged, instead of
  killing the turn. Keep it in the engine/core (one brain, many faces),
  not per-interface.

---

## Problem 3 — crashes on list-shaped data  [PRE-AUTHORIZED, do first]

- **Doc hypothesis:** *wrong location.* Not `core/evidence.py` / the
  evidence insert path — evidence extraction is deterministic regex
  producing only strings; `save_evidence` never receives a list. The
  *direction* (list → SQL bind / `str.join` without serialization) is
  right.
- **Confirmed root cause:** the LLM **perception output is not coerced
  to scalars**. [`Provider.analyse`](../src/aegis/providers/base.py:78)
  builds `ObservationAnalysis` from `data.get("reason", "")` etc., and
  [`ObservationAnalysis.__init__`](../src/aegis/core/models.py:34) stores
  them un-coerced. When the model returns `reason` (or
  topic/summary/importance) as a JSON array it hits:
  - [`_save_observation`](../src/aegis/memory/store.py:936) SQL bind →
    `Error binding parameter 4` — **parameter 4 == `reason`** (verified:
    sqlite parameter index is 1-based via a repro).
  - [`retrieval._observation_text`](../src/aegis/memory/retrieval.py:204)
    `" ".join([content, topic, summary, reason, ...])` →
    `sequence item 3: expected str instance, list found` — **item 3 ==
    `reason`**.
  - Both transcript errors are the **same field** (`reason`) as a list —
    one on write, one on later retrieval.
- **Proposed fix (smallest, single chokepoint):** coerce inside
  `ObservationAnalysis.__init__` — force `topic`/`summary`/`reason`/
  `importance` to `str`; coerce each `possible_beliefs` element to `str`
  (and guard `possible_beliefs` itself being a non-list). Everything
  flows through this constructor (including the several direct
  constructions in chat.py), so it kills both crash sites at once.
  - **Chosen fix site: `ObservationAnalysis.__init__`** (my
    recommendation; user had no preference). A list→str coercion helper,
    e.g. join lists with `", "` or `str(x)`, applied to the four scalar
    fields; `possible_beliefs = [str(b) for b in ...]`.
- **Structural coverage:** none — unrelated to capability tags. Its own
  patch.
- **Test first:** a provider stub whose `_chat` returns JSON with
  `"reason": ["a","b"]` (so it runs through `base.Provider.analyse`);
  assert `cycle.process()` / `save_cycle` persists without raising and
  `knowledge.retrieve(...)` runs without raising. Plus a direct
  `ObservationAnalysis(reason=["a","b"], ...)` unit assertion that
  `.reason` is a string. Mirror location: `tests/test_cognitive_cycle.py`
  and/or `tests/test_store.py` + `tests/test_retrieval.py`.

---

## Problem 1 — plan/confirm ceremony overused

- **Doc hypothesis:** correct.
- **Confirmed root cause:** casual message falls through router →
  [`_try_agent_action`](../src/aegis/interface/chat.py:171); the
  agent-controller LLM returns `action="plan"` (the prompt at
  [prompts.py:222](../src/aegis/prompts.py) invites tool use on any
  "memory"/"tools" wording), and `_try_agent_action` then
  **unconditionally** parks it behind `/run_plan`
  ([chat.py:558-568](../src/aegis/interface/chat.py:558)) even when both
  steps (`memory_search`, `project_status`) are read-only.
- **Proposed fix:** capability-gate the confirmation — if **no** step's
  tool is mutating (`tool.requires_write_permission` / `"write"` in
  `capabilities`), run the plan immediately and feed results into the
  reply; only defer plans that contain a mutating step. Implement in
  `_try_agent_action` (and mirror in the `/plan` path if needed).
- **Structural coverage:** **yes** — the canonical case for the
  mutating-tag gate (fix A).
- **Test first:** `tests/test_chat_session.py` — a read-only plan
  (memory_search + project_status) runs without setting
  `session.pending_plan`; a plan containing a write tool still defers to
  `/run_plan`.

---

## Problem 2 — file writing broken at permission layer

- **Doc hypothesis:** *partly wrong.* No JSON-vs-CLI dual-gate failure;
  the `allow_write` boolean is coherent end-to-end (see Structural A).
- **Actual root cause:** the write dies earlier — the **argument never
  gets the `::` wire format** because the model didn't nest args in a
  dict (Structural A), so the raw string hits the `if "::" not in
  argument` guard in [files.py:307](../src/aegis/tools/builtin/files.py:307)
  (write_file) / [:366](../src/aegis/tools/builtin/files.py:366)
  (append_file) and returns a **usage-echo** ToolResult. Attempt 1's echo
  is the same guard, or the `blocked()` message
  ([base.py:159](../src/aegis/tools/base.py:159)); both restate CLI
  syntax instead of naming the problem.
- **Proposed fix (two small parts):**
  1. In `_normalize_argument`, when `argument` isn't already a
     `::`-shaped string for this tool, fall back to
     `tool.encode_arguments(...)` built from the request's arg keys
     (path/content/etc.). Closes the Structural-A hole for writes.
  2. Message clarity: `blocked()` → "blocked: write permission not
     granted (use `--allow-write` or `/full_access on`)"; the missing-`::`
     guards → say what's missing ("no content to write"), not raw usage.
- **Structural coverage:** **partial** — encoding half is fix A; message
  clarity is its own small patch.
- **Test first:** `tests/test_tool_planner.py` — a write step with
  string/scattered args encodes to `path :: content` and, with
  permission, actually writes (assert file contents); without permission,
  returns a "permission not granted" message (not a usage echo).
  End-to-end: grant permission → file exists on disk.

---

## Problem 4 — folder-access request misread as file-write plan

- **Doc hypothesis:** correct.
- **Confirmed root cause:** no first-class "grant folder/workspace
  access" concept. Router ([router.py](../src/aegis/tools/router.py)) has
  no pattern for it → falls to `_try_agent_action` → the LLM maps a
  *capability grant* onto the nearest tools (`append_file` +
  `list_files`).
- **Proposed fix:**
  - *Near-term (recommended now):* recognize access-grant phrasing
    deterministically, mirroring
    [`_try_access_mode_guidance`](../src/aegis/interface/chat.py:871) —
    reply with sandbox guidance (writes stay inside the project root via
    `ToolContext.resolve_project_path`; use `/full_access on`) instead of
    letting the LLM invent a write plan.
  - *Longer-term (design, defer):* a real writable-directory-scope
    capability in the tool framework.
- **Structural coverage:** **partial** — the mutating-gate would stop the
  stray `append_file` from silently executing, but does NOT fix the
  misinterpretation; that needs its own patch.
- **Test first:** `tests/test_chat_session.py` — an access-grant message
  produces the guidance reply and does **not** create an append_file
  plan / does not call a write tool.

---

## Problem 5 — generic replies despite successful retrieval  [lowest confidence]

- **Doc hypothesis:** plausible (same class as
  memory-belief-integration.md Problem 1/6).
- **Confirmed root cause:** the data *does* reach the prompt (chat.py:188
  retrieval → `relevant_now` + `retrieved_memories`,
  [prompts.py:342](../src/aegis/prompts.py:342)). But when `memory_search`
  runs as a **tool**, its result lands in `tool_context` under the
  instruction *"Do NOT dump the raw tool output"*
  ([prompts.py:61](../src/aegis/prompts.py:61)), and nothing compels the
  model to ground its reply in specific retrieved items. Prompt/model
  behavior, not a data bug.
- **Proposed fix:** when retrieved memories are non-empty, add an
  explicit "reference at least one specific retrieved item" instruction,
  and route the `memory_search` tool's own hits into `relevant_now`
  (front-and-center) rather than relying only on `tool_context`.
- **Structural coverage:** none — its own patch.
- **Test first:** hard to assert LLM behavior deterministically. With the
  mock provider, assert the retrieved items are *placed* in the reply
  context (`relevant_now` / `retrieved_memories`) when memory_search
  returns hits. `tests/test_conversation.py` / `test_chat_session.py`.

---

## Recommended fix order

1. **Problem 3** — pre-authorized; live crash sitting under the entire
   cognitive pipeline. Test + coerce in `ObservationAnalysis.__init__`.
2. **Structural B** — wrap ingestion so future failures degrade to a
   graceful reply instead of a dead turn.
3. **Structural A + Problems 1 & 2** together — capability-gate the
   `/run_plan` confirmation, add the `encode_arguments` fallback in
   `_normalize_argument`, and clarify the permission/blocked messages.
4. **Problem 4** — deterministic access-grant recognition now; scope
   design deferred.
5. **Problem 5** — prompt grounding + wire memory_search hits into
   `relevant_now`.

(User asked to "fix the issues all at once" tomorrow — the order above is
the safe sequence to do them in within that one session; each lands with
its test.)

## Files that will be touched

- `src/aegis/core/models.py` — P3 coercion.
- `src/aegis/interface/engine.py` and/or `interface/chat.py` — Structural B.
- `src/aegis/tools/planner.py` — Structural A (argument fallback).
- `src/aegis/interface/chat.py` — P1 (capability-gated confirmation),
  P4 (access-grant recognition).
- `src/aegis/tools/base.py` + `tools/builtin/files.py` — P2 messages.
- `src/aegis/prompts.py` (+ chat.py wiring) — P5.
- `tests/` — one test per bug, mirroring `src/`.
