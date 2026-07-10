# Vision

Aegis is not just another chatbot. It is a long-term digital
collaborator.

It should:

- Remember.
- Learn.
- Reflect.
- Help me make better decisions.
- Improve over time.
- Support my projects and goals.
- Help build itself.

## Living memory

Aegis does not store static facts. It stores evolving beliefs.

Every belief has a current understanding, a confidence score,
supporting evidence, an append-only history, and a last-reinforced
date.

Beliefs never change from a single conversation. They evolve as
evidence accumulates, and they fade gracefully when life moves on:
idle candidates decay, and stale beliefs are confirmed through natural
conversation rather than silently kept or dropped.

The objective is an increasingly accurate understanding of Gavin —
not a database of conversations.

## Principles carried into 1.0

1. The architecture determines truth; the AI model is never trusted
   with it.
2. Experiences are immutable and never modify beliefs directly.
3. Every belief update originates from a proposal, and only the belief
   manager decides.
4. Evidence before belief; time is evidence.
5. Reasoning is explainable: every belief traces back through
   observations to experiences.
6. Identity is not stored. It emerges from the current belief set.
7. Nothing important is deleted.
8. Every AI model is replaceable. Providers, tools, interfaces, and
   retrievers all plug in behind small documented contracts.
