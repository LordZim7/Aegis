# Project Aegis - Tool Usage Fixes

## Context

Gavin flagged that tool usage has become annoying to interact with day to
day. This doc captures a real transcript walkthrough (2026-07-09) and
breaks the frustration down into distinct, separately-fixable problems.
Written so a fresh session (or Claude Code) can pick this up without
needing the original conversation replayed.

Source: pasted desktop session log, Aegis desktop app, same evening as
this doc.

---

## Structural framing (read before the individual problems)

The five problems below aren't five unrelated bugs. Looking at them
together suggests two deeper, shared root causes worth fixing instead of
(or before) patching each symptom individually.

### A. The planner isn't constrained by the Phase 6 tool contracts yet

Phase 6 (Tool Framework, done 2026-07-09) gave every tool a declarative
`spec()`/`describe()` with typed `ToolParam`, capability tags, and
self-owned argument encoding - specifically so the LLM/planner would
have to work through structured contracts instead of free-form
guessing. But Problems 1, 2, and 4 all look like the planner is still
generating plans somewhat freely in natural language/JSON, not strictly
from those contracts:

- Problem 2: a plan step wrote `"allow_write": true` as a JSON field,
  but the tool actually gates on a CLI-style `--allow-write` flag. If
  the planner were generating strictly from the tool's own `spec()`,
  this mismatch couldn't happen - the tool's contract would define the
  one correct way to express "write permission," full stop.
- Problem 4: a folder-access request was translated into a mismatched
  `append_file` plan, suggesting the planner is inferring intent loosely
  rather than mapping to a capability the tool framework actually
  declares.
- Problem 1: without capability tags driving the decision, the planner
  seems to default to "always propose a formal plan," even for
  read-only lookups.

**Suggested direction:** treat this as closing the loop between Phase 6
and the planner, rather than three separate patches. Concretely:
- Gate `/run_plan` confirmation on whether any step's tool is tagged
  **mutating** (per Phase 6 capability tags). Read-only steps
  (`memory_search`, `project_status`, `list_files`) just run
  automatically - this alone fixes Problem 1.
- Make "permission to write" a single mechanism defined by the tool's
  own spec, not something a plan can express two different ways. This
  fixes Problem 2 at the root instead of just changing which flag wins.
- Folder/workspace-level access (Problem 4) may need to become a
  first-class capability in the tool framework (e.g. a configured
  writable directory scope) rather than something inferred per-request.

### B. Pipeline failures don't reliably surface to the conversation

Both crashes in Problem 3 happened invisibly from Gavin's side - Aegis
carried on as if nothing failed ("Yes, I'm here and ready to help").
Per vision.md Principle 5 ("reasoning is explainable"), a silently
swallowed crash during evidence extraction is the opposite of that: a
belief could end up missing evidence, or built from partial/malformed
data, with no trace anywhere.

Phase 8 Observability is marked "largely done," but this transcript
suggests a specific gap: tool/pipeline failures aren't reaching the
conversation layer, only the raw error string in the tool-activity
panel. Worth deciding as policy: a failed evidence write should never
fail silently to the user - even a minimal "I didn't quite catch that,
mind repeating it?" is better than proceeding as if it succeeded.

### Why this matters more than it might seem

The whole cognitive pipeline (curiosity -> evidence -> belief ->
identity) is only as trustworthy as the ingestion layer underneath it.
Right now that layer crashes on completely ordinary input ("I have 3
children"). Reflection, curiosity, and identity work all sit on top of
that ingestion layer - so hardening it likely deserves priority over
pushing further into Phase 7/9/10 territory right now.

---

## Problem 1 - Plan/confirm ceremony is overused

### Symptom

Nearly every user message - even a casual one like "how is your tool
usage these days" - spins up a `Tool plan` object that then sits idle
waiting for `/run_plan`. This adds a mandatory two-turn tax (propose,
then confirm) to things that don't need a multi-step plan, or don't need
tools at all.

### Evidence from transcript

```
G: hey aegis how are you
G: thats good so i was just thinking how is your usage of tools these days
i: Tool plan: Tool Plan for Usage Discussion
     1. memory_search "usage of tools"
     2. project_status
   This plan has not run yet. Use /run_plan to execute it.
```

A conversational, reflective question triggered a formal plan requiring
manual confirmation rather than either (a) answering conversationally, or
(b) just running the one or two read-only lookups automatically.

Gavin's own reaction later in the log: "ok this run plan thing is kinda
of annoying."

### Likely fix direction

- Distinguish **read-only / low-risk single-tool calls** (memory_search,
  project_status, list_files) from **multi-step or write-capable plans**.
  Only the latter should require explicit `/run_plan` confirmation.
- Casual conversational questions should be answerable without invoking
  the planner at all when no tool is actually required.

---

## Problem 2 - File writing is broken at the permission layer

### Symptom

Two different attempts to get Aegis to write a file both failed, in two
different ways, and neither failure explained the actual cause.

### Evidence from transcript

Attempt 1 - direct tool call:

```
🔧 write_file
Use: /tool write_file path/to/file :: text to write --allow-write
```

Instead of writing (or cleanly requesting permission), it just echoed
CLI usage syntax back.

Attempt 2 - via a generated plan:

```
Tool plan: File Writing Permission Request Plan
  1. memory_search
  2. append_file path=path content:text allow_write=true [write]

Step 2:
Tool: append_file
Status: failed
Use: /tool append_file path/to/file :: text to append --allow-write
```

The plan step included `"allow_write": true` as a JSON-style field, but
the tool appears to actually gate on a CLI-style `--allow-write` flag.
The plan's permission field never satisfies the tool's real check, so
the step is doomed before it runs, silently.

### Likely fix direction

- Unify how "permission to write" is expressed - one mechanism, not a
  JSON field in some paths and a CLI flag in others.
- When a write is blocked by missing permission, the failure message
  should say so explicitly ("blocked: write permission not granted"),
  not just restate tool usage syntax.
- End-to-end verify: user grants permission -> file actually gets
  written. This currently does not work at all via either path tried.

---

## Problem 3 - Crashes on list-shaped data

### Symptom

Two separate crashes, both immediately after the user gave information
that is naturally list-shaped (multiple children, multiple facts at
once).

### Evidence from transcript

```
G: ok my name is gavin and im N years old i also have several children
i: Error: Error binding parameter 4: type 'list' is not supported

G: i would love for you to just have access to a certain folder...
i: Error: sequence item 3: expected str instance, list found
```

### Likely fix direction

- Somewhere in evidence/fact extraction or storage, a value that comes
  back as a `list` (e.g. multiple children, multiple mentioned items) is
  being passed directly into a SQL parameter bind, or into a `str.join()`
  / string formatting call, without being serialized or flattened first.
- This is a genuine bug, not a UX issue - likely in `core/evidence.py` or
  wherever extracted values get written to the `evidence` table (per
  curiosity-implementation-plan.md schema v3). Worth adding a test case
  specifically for multi-value facts ("I have 3 children" / listing
  several interests in one message).

---

## Problem 4 - Folder/workspace access request misinterpreted as a file-write plan

### Symptom

Gavin asked for read/prototype access to a folder (a capability grant),
and Aegis generated a plan to append a specific file into that folder -
not the same request at all.

### Evidence from transcript

```
G: i would love for you to just have access to a certain folder that i
   could give you access to and then you could just prototype stuff
   inside there
i: Tool plan: Folder Access Plan
     1. append_file {"path": "project_folder/prototypes.txt", ...}
     2. list_files project_folder --limit 100
```

### Likely fix direction

- There's currently no distinct concept of "grant access to a
  workspace/folder" separate from "write this one file." Worth deciding
  whether this needs a first-class permission scope (e.g. a configured
  writable directory) rather than being inferred per-request from
  natural language into an ad hoc plan.

---

## Problem 5 - Replies stay generic even after successful memory retrieval

### Symptom

Several replies are boilerplate/filler immediately after a `memory_search`
that returned real, specific results - the retrieval works, but the
reply doesn't seem to reason over what came back.

### Evidence from transcript

```
i: Found 6 relevant memories.
   [stable_belief] Gavin's Interest: The Guitar: ...
...
Aegis: I'm glad to hear that I've been using my memory correctly and
   it's helped with the project. However, if you need any further
   assistance or have new questions, feel free to ask.
```

Nothing about the guitar belief, or any specific retrieved memory, made
it into the reply.

### Likely fix direction

- Related to memory-belief-integration.md Problem 1/6 (belief retrieval
  existing but not reliably reaching the reply) - this transcript
  suggests the same class of issue may still be present, or has
  regressed, specifically for `memory_search` tool results rather than
  the automatic stable-belief injection path.
- Worth a targeted test: run `memory_search`, confirm results are
  non-empty, then assert the reply text references at least one
  retrieved item.

---

## Priority / status

All five are now **fixed** (2026-07-09), each with regression tests; full
suite green (319 passed). Two shared structural causes were addressed
first, then each problem.

| # | Problem                                             | Type       | Status |
|---|------------------------------------------------------|-----------|--------|
| 1 | Plan/confirm ceremony overused for trivial requests   | UX/design | fixed  |
| 2 | File writing broken at permission layer               | Bug       | fixed  |
| 3 | Crashes on list-shaped evidence values                | Bug       | fixed  |
| 4 | Folder access request misread as file-write plan      | UX/design | fixed  |
| 5 | Generic replies despite successful memory retrieval   | Bug/regression | fixed |

## What was actually wrong (corrections to the hypotheses above)

- **Structural A** — the Phase 6 contracts existed but nothing *enforced*
  them: `ToolPlanner.sanitize_tool_request` never validated inputs and
  dropped params the LLM emitted at the top level of a step. Fixed:
  read-only plans auto-run (gate on mutating capability), and the planner
  now encodes top-level params via the tool's own contract.
- **Structural B** — a crash anywhere in a turn aborted it; the desktop
  routed the exception to the status bar only, so it "carried on as if
  nothing failed." Fixed: an error boundary in `ChatSession.handle`
  surfaces the detail and still replies.
- **Problem 2** — the doc's "JSON field vs CLI flag" theory was wrong:
  there is a single `allow_write` boolean mechanism. The real faults were
  (a) malformed arguments and (b) failure messages that echoed
  `--allow-write` for *any* failure, conflating bad-argument with
  permission. Fixed with honest, distinct messages + tolerant encoding.
- **Problem 3** — NOT in `core/evidence.py`/evidence inserts (those are
  deterministic strings). Root cause was `Provider.analyse` passing
  unvalidated LLM JSON into `ObservationAnalysis`; a list-shaped `reason`
  crashed both the observation SQL bind and `retrieval._observation_text`.
  Fixed by coercing perception fields to their declared types. Also
  widened `FactExtractor._children` so "i also have 3 children" registers.
- **Problem 5** — retrieval worked; `memory_search` results were siloed in
  the tool-result block whose prompt said "do not dump" and were rendered
  as a raw list repr. Fixed: memory hits now feed the "answer from this
  first" block; tool details render as lines.
