"""Transient-belief filter: keeps noise out of long-term memory.

Perception often proposes belief titles that describe the immediate
task, not persistent knowledge about Gavin ("Code Has Bugs", "Needs
Debugging", "Project metadata inquiry"). Those are observations, not
beliefs — they stay recorded as observations but never become
candidates.

Deterministic keyword rules; the LLM does not decide what is
persistent.
"""

import re

TRANSIENT_PATTERNS = [
    r"\bbugs?\b",
    r"\bdebug\w*\b",
    r"\berrors?\b",
    r"\bfix\w*\b",
    r"\binquir\w+\b",
    r"\brequests?\b",
    r"\bquestions?\b",
    r"\bdetails?\b",
    r"\bmetadata\b",
    r"\btest\s*(framework|suite|run)s?\b",
    r"\bcurrent\s+(task|file|session)\b",
    r"\binsufficient\b",
    r"\bunclear\b",
    r"\bneeds\b",
    r"\btroubleshoot\w*\b",
    r"\bfile\s+(read|listing|contents?)\b",
    r"\btool\s+(use|usage|run)\b",
    # Conversation-meta titles: they describe the exchange itself, not
    # Gavin ("The speaker is initiating a conversation", "User agrees
    # with the prior statement", "Positive reception of a proposal").
    r"\bconversations?\b",
    r"\bgreetings?\b",
    r"\binitiat\w+\b",
    r"\bprior statement\b",
    r"\bagree\w*\b",
    r"\bconfirmations?\b",
    r"\bproposals?\b",
    r"\breception\b",
    r"\bsystem status\b",
    r"\bchecking\b",
    r"\bpermission\b",
    r"\bseeking\b",
    r"\bassistance\b",
    r"\bengagement\b",
    r"\bvalidation\b",
    r"\bclarification\b",
    r"\bcontinuation\b",
    r"\bfocus change\b",
    r"\bno (?:immediate|short-term|specific)\b",
    r"\bupcoming\b",
]

_COMPILED = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in TRANSIENT_PATTERNS
]


def is_transient(title):
    """True when a proposed belief title describes a temporary
    situation rather than persistent knowledge."""
    return any(pattern.search(title) for pattern in _COMPILED)


def filter_proposals(proposals):
    """Split proposals into (persistent, transient)."""
    persistent = []
    transient = []

    for proposal in proposals:
        if is_transient(proposal.target_belief):
            transient.append(proposal)
        else:
            persistent.append(proposal)

    return persistent, transient
