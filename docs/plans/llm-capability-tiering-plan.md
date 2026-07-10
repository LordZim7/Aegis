# LLM Capability Tiering — making Aegis smooth across models

Execution-ready plan. Motivation: live testing on 2026-07-09 showed a
stark gap. `gpt-5.5` "just knew how to do stuff" — it produced valid tool
arguments, followed instructions, inferred intent, and didn't struggle.
`llama3.2:3b` struggled — malformed tool arguments, narrated its own
memory ("I remember that Gavin just initiated our conversation..."),
invented a topic the user never raised ("that guitar song you mentioned
recording"), and returned list-shaped perception JSON that crashed the
pipeline.

The goal is not "only use big models." It is: **the weaker the model, the
more the architecture carries** — so a small local model degrades
gracefully, and a strong model is given more latitude. This is Principle 1
("the architecture determines truth, not the LLM") applied to model
choice. It is a dial, not a rewrite.

---

## Why the gap exists (diagnosis, grounded in this codebase)

Every failure mode maps to a concrete seam:

1. **Structured-JSON fragility.** `Provider.analyse`,
   `propose_agent_action`, and `propose_tool_plan`
   (`src/aegis/providers/base.py`) each ask the model for one JSON blob
   and parse it with `_extract_json`, which returns `None` on any parse
   error → a silent, low-value fallback. Weak models emit invalid JSON,
   list-shaped fields, or put tool params at the top level. (The
   list-shaped and top-level cases are now handled; invalid JSON still
   just falls back.)
2. **Instruction adherence.** Strong models honour prompt rules ("don't
   narrate memory"); weak ones ignore them. Prompt text alone doesn't
   close this for a 3B model.
3. **Intent → tool mapping.** Strong models infer which tool a natural
   request needs; weak models mis-map or free-form. The deterministic
   `NaturalToolRouter` (`src/aegis/tools/router.py`) is the safety net,
   but its phrase coverage is finite, so weak models fall through to the
   LLM controller more often — exactly where they're weakest.
4. **No repair.** A structured call is one shot. A malformed response is
   discarded, never corrected — even though "that wasn't valid JSON, try
   again" fixes most weak-model formatting misses.
5. **One model for every role.** `config/config.json` already supports
   per-role models (`default` / `planner` / `reflection`), but today they
   all point at the same model. Perception and planning (rigid JSON) are
   run by the same weak model as open chat.

## Guiding principles

- **Architecture over model.** Prefer deterministic routing, validation,
  and repair over trusting the model to get it right.
- **Degrade, never crash.** Every structured call has a safe fallback;
  every tool failure surfaces honestly (already true after the tool-usage
  fixes).
- **Capability-aware, not capability-locked.** Behaviour adapts to a
  declared model tier; nothing is hard-coded to a provider name.
- **Config over code.** Tiers and role assignment are configuration; the
  code reads them.

---

## M0 — Foundation already landed (2026-07-09)

The tool-usage fixes already reduce model reliance and are the base this
plan builds on:

- Perception JSON coerced to declared types (list-shaped `reason` no
  longer crashes) — `providers/base.py`.
- Tolerant tool-argument encoding: dict args, and params emitted at a
  step's or action's top level, are encoded via the tool's own contract —
  `tools/planner.py`, `providers/base.py`.
- Honest, distinct tool-failure messages (permission vs argument format)
  and a follow-up explainer — `tools/base.py`, `tools/builtin/files.py`,
  `interface/chat.py`.
- Turn-level error boundary so a crash never aborts a turn invisibly.
- Wider natural write-permission phrases — `interface/access.py`.
- Reply-prompt guardrails against memory narration / invented topics.

## M1 — Declare model capability tiers (config + tiny resolver) — LANDED 2026-07-09

- Add an optional `"tier": "strong" | "weak"` per model block in
  `config/config.json` (default `"weak"` — safe assumption). Example:
  `openai` → strong, `ollama_llama3` → weak.
- `Config.model_tier(role="default")` resolver in `src/aegis/config.py`,
  defaulting to `"weak"`.
- No behaviour change yet — just the knob everything below reads.
- Tests: tier parsing, default when absent.

## M2 — JSON self-repair loop for structured calls (biggest weak-model win) — LANDED 2026-07-09

- In `providers/base.py`, factor the "chat → extract JSON" step into one
  helper. On parse failure, re-prompt **once**: "Your previous reply was
  not valid JSON. Return ONLY the JSON matching this shape: {schema}.
  Previous reply: {bad output}." Then re-parse; if it still fails, use the
  existing safe fallback.
- Bounded to a single retry (cost + latency). Applies to `analyse`,
  `propose_agent_action`, `propose_tool_plan`.
- Tests: scripted provider returns junk then valid JSON → parsed and used;
  junk twice → safe fallback (no crash).

## M3 — Few-shot exemplars in structured prompts (tiered) — LANDED 2026-07-09

- Add 1–2 concrete input→JSON examples to `AGENT_ACTION_PROMPT`,
  `TOOL_PLAN_PROMPT`, and `PERCEPTION_PROMPT` in `src/aegis/prompts.py`,
  rendered **only for weak-tier models** (strong models don't need them
  and the tokens cost latency).
- `build_agent_action_prompt(..., tier)` etc. gain a tier argument.
  Example exemplar for writes: user "make a file with some notes" →
  `{"action":"tool","tool":"write_file","argument":"notes.txt :: ..."}`.
- Tests: prompt includes exemplars for weak tier, omits for strong.

## M4 — Capability-aware agent controller — LANDED 2026-07-09

- `chat._try_agent_action` already routes deterministically first. For
  **weak** tier, be more conservative: accept an LLM tool/plan action only
  when its arguments validate (M5); otherwise ask a clarifying question
  rather than dispatch a doomed call. For **strong** tier, keep today's
  latitude.
- Tests: weak-tier malformed write action → clarifying question, not a
  failed tool run; strong-tier unchanged.

## M5 — Required-input validation + clarifying ask (all tiers) — LANDED 2026-07-09

- Add `ToolPlanner.validate(tool, mapping_or_argument)` → list of missing
  required inputs, using each tool's declared `inputs`.
- When a write is proposed with no content/path, Aegis asks "what should
  the file be called, and what should it say?" instead of failing. This is
  the graceful successor to the honest error message we shipped.
- Tests: missing content → clarifying ask; complete args → dispatch.

## M6 — Role-based model assignment (offline smoothness) — LANDED 2026-07-09 (as a structured-provider delegate: set "structured_provider" in config.json)

- Support and document pointing the JSON-heavy roles (`planner`,
  perception, `reflection`) at the strongest available model even when
  `default` chat runs a cheaper local one — e.g. `ollama_llama3` chat with
  an `openai` planner. `config/config.json` already keys models by role;
  add a `structured` role (or a `structured_model` pointer) that
  `analyse`/`propose_*` prefer, falling back to `planner`/`default`.
- Small resolver change in `providers/registry.py` + `config.py`; big win
  for a local-first setup that occasionally reaches for a strong model on
  the hard structured calls only.
- Tests: structured calls resolve to the configured structured model.

## M7 — Observability: per-model scorecard

- Record structured-call outcomes: JSON valid first try? repaired?
  tool-argument well-formed? a heuristic instruction-violation flag (e.g.
  reply begins "I remember that"). Store per model.
- New `src/aegis/core/model_health.py` + a `model_health` table (schema
  bump), surfaced via a `/models_health` command and the desktop panel.
- Turns "which models struggle, and where" from vibes into data.

## M8 — Cross-model eval harness

- A scripted conversation (in the spirit of `tests/test_gamer_flow.py`)
  runs the **same** turns against each configured model through the real
  `AegisEngine`, scoring: tool-success rate, JSON validity, no-invented-
  topics, write-actually-created-the-file, memory-question accuracy.
- Runs manually against live models; a mock-tier version runs in CI.
- Gives a repeatable answer to "is llama3 good enough yet?" and catches
  regressions when prompts change.

---

## Rollout order

`M1 → M2 → M5 → M4 → M3 → M6 → M7 → M8`.

Rationale: M1 is the knob; M2 (repair) is the single biggest weak-model
reliability win and is tier-agnostic; M5+M4 make failures graceful and
conservative; M3+M6 lift weak-model quality further; M7+M8 make the whole
thing measurable so tuning is evidence-driven. Each milestone is
independently shippable with its own tests, and none require a rewrite.

## Files this will touch

- `config/config.json`, `src/aegis/config.py` — tiers, structured role.
- `src/aegis/providers/base.py` — repair loop, tiered structured prompts.
- `src/aegis/prompts.py` — exemplars, tier argument.
- `src/aegis/tools/planner.py` — required-input validation.
- `src/aegis/interface/chat.py` — capability-aware controller, clarifying
  ask.
- `src/aegis/providers/registry.py` — structured-role resolution.
- new `src/aegis/core/model_health.py` + store schema — scorecard.
- `tests/` — one suite per milestone; `tests/test_model_tiering.py`,
  extend `tests/test_providers.py`, new eval harness.

## Verification

- Full `pytest` green after each milestone.
- Manual: run the M8 scripted conversation against `ollama_llama3` and
  `openai`; confirm the tool-success and instruction-adherence scores for
  the local model rise milestone over milestone.
- The concrete acceptance test, straight from the session that motivated
  this: on a weak local model, "create a text file with some random text,
  you have my permission" should either create the file or ask one
  clarifying question — never fail silently or crash.
