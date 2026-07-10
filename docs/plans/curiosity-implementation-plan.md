# Curiosity Architecture — Implementation Plan

Execution-ready plan for [curiosity-architecture.md](curiosity-architecture.md)
(Gavin's "Cognitive Learning, Reflection & Curiosity" vision, Master Plan v2
Phase 3). Written against the codebase as of commit `35f8684` so a fresh
session can implement directly.

## Context

Aegis 1.0 already has: Experience → Observation → Proposal → Candidate →
Belief pipeline, explicit-fact fast path (`core/facts.py`), ContextBuilder
(`core/context.py`), transient-belief filter, daily/weekly reflection
scheduling, desktop GUI over a headless `AegisEngine`, and a web search tool.

What the vision adds: a first-class **Evidence** layer below observations, a
**Curiosity Engine** that notices interesting-but-thin topics and asks ONE
natural follow-up instead of instantly believing, observation hypotheses that
**cite evidence**, reflection as the **consolidation engine** with a real
report, an **emergent identity model** (trait labels), and full **provenance**
("why do I believe this?").

Guiding rule (unchanged): the architecture decides, the LLM assists. All
promotion/merge/abandon decisions are mechanical; the LLM may only extract,
propose, and phrase.

## Phase 0 — Pre-flight (do first)

1. **Fix the 2 failing tests** caused by the intentional provider rename
   (`ollama` → `ollama_qwen` + `ollama_gemma` stacked decorators in
   `providers/ollama_provider.py`; config default is now `ollama_gemma`).
   Update `test_providers.py::test_registry_registers_builtins` and
   `test_engine.py::test_providers_lists_registered` to assert the new names
   (e.g. any provider starting with "ollama") instead of the literal
   `"ollama"`. Do NOT revert Gavin's provider changes.
2. Note: stacked `@register_provider` decorators overwrite `cls.name`
   (instance `name` attribute ends up as the outer decorator's). The base
   class error messages use `self.name`; consider setting `self.name =
   config.provider_name` in `Provider.__init__` so messages stay accurate.
3. Run full suite → must be green before starting.

## Schema v3 (memory/store.py, SCHEMA_VERSION = 3)

New tables (fresh DDL — DB may be deleted and rebuilt, or add
CREATE-IF-NOT-EXISTS; Gavin has accepted fresh DBs before, ask only if the
live DB has real beliefs worth keeping):

```sql
CREATE TABLE evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL,              -- 'age', 'game_mention', 'interest_mention'
    value TEXT NOT NULL,            -- '32', 'World of Warcraft', 'Gaming'
    kind TEXT NOT NULL,             -- 'fact' | 'mention' | 'answer'
    speaker TEXT NOT NULL,          -- 'Gavin'
    supporting_text TEXT NOT NULL,  -- the verbatim message fragment
    confidence INTEGER NOT NULL,    -- 100 for explicit statements
    experience_id INTEGER,          -- FK: source conversation record
    investigation_id INTEGER,       -- FK: set when gathered by curiosity
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE investigations (       -- the Curiosity Queue
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic TEXT NOT NULL UNIQUE,     -- 'Gaming', 'Guitar', 'House Build'
    status TEXT NOT NULL DEFAULT 'open',  -- open|resolved|abandoned
    confidence INTEGER NOT NULL DEFAULT 30,
    open_questions TEXT NOT NULL,   -- JSON list
    asked_count INTEGER NOT NULL DEFAULT 0,
    last_asked_at TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE observation_evidence ( -- observations cite evidence
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    observation_id INTEGER NOT NULL,
    evidence_id INTEGER NOT NULL,
    UNIQUE(observation_id, evidence_id)
);

CREATE TABLE belief_confidence_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    belief_title TEXT NOT NULL,
    confidence INTEGER NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE reflection_journal (   -- the /reflect report rows
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    report TEXT NOT NULL,           -- JSON of the counts (see Milestone E)
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
```

## Milestone A — Evidence layer (`core/evidence.py`)

- `Evidence` model (fields above) + store CRUD (`save_evidence`,
  `load_evidence`, `evidence_for_topic(key/value LIKE)`).
- `EvidenceExtractor`: extends the existing deterministic `FactExtractor`
  approach. Two sources, in order:
  1. **Deterministic patterns** (regex, like facts today): explicit facts
     (existing keys) PLUS mention patterns — "I('ve)? (started|been)
     (playing|learning|building) X" → mention evidence; "I'm a/an X" /
     "I like|love|enjoy X" → interest mention.
  2. **Perception-assisted**: the existing per-turn `analyse()` call gains a
     `mentions` list in its JSON contract (topic-ish nouns the user stated).
     LLM proposals become evidence ONLY with kind='mention' and low default
     confidence (60) — never facts.
- The explicit-fact fast path keeps writing stable beliefs directly (it
  already works, Problems 4/7 of the previous plan) but NOW ALSO writes an
  evidence row (kind='fact', confidence 100) so provenance is complete.
- Tests: extraction patterns, evidence rows persisted with
  experience linkage, fact fast-path dual-writes evidence.

## Milestone B — Curiosity Engine (`core/curiosity.py`)

- `CuriosityEngine(store, config)`:
  - `notice(evidence_list)` — mechanical: an interest/mention evidence whose
    topic has < `curiosity_min_evidence` (default 3) evidence rows and no
    open/abandoned investigation → create investigation with template
    open questions per category (games → genres/favourites/why/casual-or-
    competitive; learning → goals/experience/why; generic → what/why/how-long).
  - `next_question(message_topic)` — returns at most ONE question for the
    reply, only if: an investigation is open, its topic matches the current
    conversation topic (or the turn is idle chat), `asked_count <
    curiosity_max_questions` (default 3), and we didn't ask last turn
    (`last_asked_at` turn-gap rule).
  - `record_answer(investigation, evidence)` — links gathered evidence,
    bumps confidence (+20 per answer, cap 100); at
    `curiosity_resolve_evidence` (default 3) linked items → status
    'resolved'.
  - `abandon(reason)` — triggered by deterministic phrases ("never mind",
    "anyway", "let's talk about something else", "stop asking") or topic
    change for 2 consecutive turns → status 'abandoned'. Abandoned topics
    are never re-opened automatically.
- Wiring in `interface/chat.py::handle` (order within the existing flow):
  1. after evidence extraction, `record_answer` if an investigation is open
     and the message continues its topic;
  2. check abandon phrases FIRST (before asking anything);
  3. `notice()` on new evidence;
  4. `next_question()` result goes into the ConversationContext as
     `curiosity_prompt`.
- `prompts.py`: new CURIOSITY_CONTEXT block — "If it fits naturally, you may
  weave in this ONE gentle follow-up question: {question}. Never ask more
  than one question. If the user seems done with the topic, skip it."
  The LLM phrases the question; the architecture chose it.
- Config thresholds block gains: `curiosity_min_evidence: 3`,
  `curiosity_max_questions: 3`, `curiosity_resolve_evidence: 3`.
- Tests: notice creates investigation once; one-question-per-turn cap;
  abandon phrases close the thread and it stays closed; resolution at
  threshold; question appears in context/prompt; interrogation guard
  (never two turns in a row).

## Milestone C — Observation Engine upgrade

- Observations become hypotheses that cite evidence: when the cognitive
  cycle stores an observation, link the turn's evidence rows via
  `observation_evidence`.
- New mechanical `ObservationSynthesizer` (runs in daily reflection): groups
  resolved investigations' evidence by topic; the reflection-role LLM may
  propose a one-line hypothesis summary ("User enjoys deep progression
  games") — accepted only if ≥ `promote_evidence` distinct evidence rows
  support it (architecture gates, as with merges). Synthesized observations
  enter the normal proposal → candidate path with the investigation's
  confidence.
- Tests: evidence citation links persisted and loaded; synthesizer gate
  (LLM proposal without sufficient evidence is discarded).

## Milestone D — Reflection as consolidation engine

Extend `core/scheduled_reflection.py` daily pass to, in order:
1. process unlinked evidence (attach to open investigations by topic),
2. resolve/expire investigations (open > 14 days with no new evidence →
   abandoned),
3. run ObservationSynthesizer on resolved investigations,
4. existing decay/merge/promote steps,
5. contradiction check (mechanical: two beliefs/candidates whose
   understandings contain negation pairs or conflicting values for the same
   fact key — e.g. two different `Gavin's Age` values — flag
   'needs_confirmation' + history entry),
6. write `belief_confidence_history` rows for every confidence change
   (also do this in the immediate pass and fact revisions),
7. write a `reflection_journal` row with the full report.

## Milestone E — Reflection report + provenance surfaces

- `/reflect` (all kinds) prints the vision's report shape:
  evidence processed / investigations completed / observations created /
  observations merged / beliefs promoted / beliefs updated / contradictions
  found / identity changed (yes|no).
- New `/why <belief title>` command: supporting evidence (verbatim text +
  dates), supporting observations, confidence history, contradictions,
  last reinforcement, reflection history. Engine method
  `explain_belief(title)` returns the structure; command + desktop render it.
- Desktop: memory sidebar gains a "Curiosity" section (open investigations
  with confidence); clicking a belief shows the /why panel (reuse the
  Identity tab pattern; keep it simple — a third notebook tab "Why" filled
  on belief click is enough for v1).

## Milestone F — Identity model (`core/identity.py` upgrade)

- Mechanical trait derivation: `config/identity_traits.json` maps belief
  keyword groups → trait labels (e.g. programming/code/build → "Builder";
  strategy/planning → "Strategic Thinker"; AI/automation → "AI Enthusiast").
  A trait activates when ≥ 2 stable beliefs match its group.
- IdentityGenerator output gains a "Traits" section; never persisted
  (Principle 7) — always derived. `identity changed` in the reflection
  report = trait set differs from previous run (compare against last
  reflection_journal row).
- Tests: trait activation threshold, no persistence, report flag.

## Explicitly deferred (from Master Plan v2 — do NOT build now)

- Phase 11 Cognitive Rhythm (awake/idle/sleeping loops) — needs a scheduler
  daemon; revisit after this lands.
- Life Threads, multi-model strategy changes, Phase 10 OS features.

## Verification (end of implementation)

1. Full pytest green (target ~220+ tests).
2. Mock-provider scripted conversation reproducing the vision's gamer flow:
   "I'm a gamer" → context contains ONE curiosity question; "Mostly WoW and
   CK3" → evidence linked, second question allowed next turn; "never mind"
   → investigation abandoned, no further questions.
3. Live (gemma/qwen via ollama, or openai): same flow, confirm the question
   is woven naturally into the reply, `/reflect daily` shows the report,
   `/why` explains a belief end-to-end.
4. Desktop: curiosity section visible, /why renders.

## Key existing files to touch

- `src/aegis/memory/store.py` (schema v3 + new CRUD)
- `src/aegis/core/facts.py` (dual-write evidence), new `core/evidence.py`,
  new `core/curiosity.py`
- `src/aegis/core/cognitive_cycle.py` (evidence linking)
- `src/aegis/core/scheduled_reflection.py` (consolidation steps + journal)
- `src/aegis/core/context.py` + `src/aegis/prompts.py` (curiosity prompt,
  mentions in perception contract)
- `src/aegis/interface/chat.py` (wiring order), `commands.py` (/why,
  report), `engine.py` (explain_belief, snapshot investigations)
- `src/aegis/interface/desktop/app.py` (curiosity section, Why tab)
- `src/aegis/core/identity.py` + `config/identity_traits.json`
