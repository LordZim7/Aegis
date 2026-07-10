# AGENTS.md — working on Aegis

Guidance for AI coding tools (and humans) editing this repo. Read this
before making changes; it captures the invariants that are easy to break
and hard to see. The product philosophy lives in `README.md`; the roadmap
lives in `docs/plans/master-development-plan.md` (with a living status
section at the bottom — update it when a phase lands).

## What Aegis is

A lifelong cognitive companion, not a chatbot. The core claim: **the
architecture determines truth, not the LLM.** Models suggest; mechanical
rules decide what becomes a belief. Information only flows upward:
`Experience → Observation → Proposal → Candidate Belief → Belief → Identity`.

## Run & test

```
.venv\Scripts\activate

python start.py      # terminal REPL
python desktop.py    # Tkinter desktop app
python web.py        # local web UI (http://127.0.0.1:8765)

.venv\Scripts\python.exe -m pytest    # the whole suite must stay green
```

- Python ≥ 3.12. The active provider is whatever `provider` in
  `config/config.json` points at; `ollama_*` providers need the local
  Ollama server running with the model pulled.
- OpenAI provider needs the `OPENAI_API_KEY` environment variable (it is
  read from the env, never stored in the repo).
- Every bug fix should land with a test. `tests/` mirrors `src/`.

## Architecture — how interfaces stay thin

```
Interface (REPL / Desktop / Web)   sends a message, renders structured results
        │
        ▼
AegisEngine                        headless, UI-independent facade
        │
        ▼
ChatSession / CommandHandler       emit through an Output sink, never print()
        │
        ▼
AegisSession  →  Mind · CognitiveCycle · Providers · Tools · Reflection · Rhythm
```

One brain, many faces: the terminal, desktop, and web all drive the same
`AegisEngine`. If you add behaviour, add it in the engine/core — not in an
interface — so every surface gets it.

## Invariants — do not break these

1. **Cognition never `print()`s.** Emit through the `Output` sink
   (`ConsoleOutput` prints, `CaptureOutput` records typed events). This
   is what lets the GUI/web render the same thoughts the REPL speaks.
2. **The architecture owns the conversation.** Providers are *stateless
   transport*: a new provider implements only `_chat(prompt, role)`.
   Prompt building, JSON parsing, and safe fallbacks are shared. A
   provider can never decide what Aegis knows or grant itself permissions.
3. **Beliefs change gradually, by mechanical rules.** The LLM *proposes*;
   the belief manager/reflection engine *decide* (+10 confidence per
   supporting observation, promotion at 90%+ with 2+ evidence). Never
   route a belief change straight from model output.
4. **The tool sandbox is a security boundary — relocatable, never
   removed.** Every path a file tool touches must go through
   `ToolContext.resolve_project_path` (an alias of `resolve_path`),
   which refuses anything outside the ACTIVE workspace root. The root
   defaults to the Aegis project and may be moved to a user-granted
   folder (`interface/workspace.py` validates grants; system roots are
   denylisted; new roots require an explicit yes). Never bypass the
   resolve step. Write tools require explicit permission
   (`--allow-write` / full-access mode) no matter who asks — enforced in
   the registry, not the caller. The startup database backup
   (`SQLiteMemoryStore.backup`) protects `data/aegis.db` before anything
   touches it.
5. **Concurrency: hold the cognition lock off the REPL thread.** The web
   and desktop run a background *cognitive rhythm* thread that mutates the
   shared `Mind`. Any code that reads or writes that shared state from
   another thread (a request handler, a timer) must do so under
   `session.cognition_lock`. `AegisEngine.send/snapshot/reflect` already
   do; follow that pattern for new entry points. (The lock is a plain
   non-reentrant `Lock` — don't acquire it twice on one call path.)
6. **SQLite store is per-operation.** `SQLiteMemoryStore._connect()` opens
   and closes a fresh connection each call, which is what makes it safe
   across threads. Don't cache a connection or share one between threads.
7. **Nothing important is deleted.** Candidates and beliefs are archived,
   retracted, or flagged — never erased. Identity is *generated* from the
   current belief set, never stored or edited.

## Extending — subclass + register

| Extension    | Base class                        | Register with                     |
|--------------|-----------------------------------|-----------------------------------|
| LLM provider | `aegis.providers.base.Provider`   | `@register_provider` / `@register_backend` |
| Tool         | `aegis.tools.base.Tool`           | `@register_tool`                  |
| Interface    | drive an `AegisEngine`            | —                                 |
| Retriever    | `aegis.memory.retrieval.Retriever`| pass to `Mind(matcher, retriever)`|

**Adding a model = config only.** Provider names follow `<backend>_<label>`
(e.g. `ollama_mistral`). Any `ollama_*` name resolves to the Ollama
backend, any `openai_*` to OpenAI (see `providers/registry.py`
`register_backend` + prefix resolution). Add a `models` block in
`config/config.json` and point `provider` at it — no Python change.
Optionally set `"structured_provider"` to a second provider name to
carry only the structured JSON calls (perception, agent actions, tool
plans) — e.g. cheap local chat + a strong model for the calls weak
models fumble. Few-shot exemplars render in those prompts only when the
carrying model's `model_tiers` entry is `weak`.

**Adding a tool = self-describing class (Phase 6).** Declare `inputs`
(typed `ToolParam`s, with `aliases`), `returns`, and `capabilities`; the
`"write"` capability implies `requires_write_permission`. `inputs` drive
`encode_arguments`, so the LLM and planner handle the tool with **no
central code**. Override `encode_arguments` only for a bespoke wire
format. See `tools/base.py` for the canonical example and
`tests/test_tool_metadata.py` for the contract.

## Layout

```
config/          config.json (runtime settings), canonical_titles.json,
                 identity_traits.json
data/            aegis.db (SQLite memory, gitignored)
start.py / desktop.py / web.py    the three launchers
src/aegis/
  core/          cognitive cycle, reasoning (mechanical) + reasoner
                 (deliberative), belief manager, reflection, rhythm,
                 context builder, facts fast-path, curiosity, goals
  memory/        knowledge system, retrieval, embedding retriever, store
  providers/     ollama, openai, mock + registry (backend convention)
  tools/         base + registry + planner + router + builtin/
  interface/     engine, output sink, chat, commands, session, access
    desktop/     Tkinter app
    web/         http server, health telemetry, static/index.html
tests/           pytest suite (mirrors src/; every bug becomes a test)
docs/plans/      master development plan + design docs
```

## Style

Match the surrounding code: generous vertical whitespace (blank lines
between logical statements), small single-responsibility methods, module
docstrings that explain the *why*. Prefer refactoring a seam over patching
around it — "architecture before speed" is the project's first principle.
