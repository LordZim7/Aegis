"""Episodic memory consolidation.

At startup, experiences from previous sessions that no episode covers
yet are consolidated into one episode per day: a short summary of what
happened, so Aegis can answer "what did we talk about yesterday?" and
carry shared history across sessions without replaying transcripts.

The LLM may phrase the summary (reflection role); the mechanical
fallback lists the day's topics. Either way the episode only describes
recorded experiences — no invention.
"""

CONVERSATION_SOURCES = {
    "user",
    "explicit_user_fact",
    "user_confirmed_belief",
}


class EpisodeConsolidator:

    def __init__(self, store, config, provider=None, owner="Gavin"):
        self.store = store
        self.config = config
        self.provider = provider
        self.owner = owner

    def consolidate(self):
        """Consolidate uncovered prior experiences into daily episodes.
        Returns the summaries created (empty when nothing to do)."""
        covered_until = self.store.last_episode_coverage()
        by_day = self._uncovered_by_day(covered_until)
        created = []

        for day in sorted(by_day):
            rows = by_day[day]
            summary = self._summarise(day, rows)
            self.store.save_episode(
                date=day,
                summary=summary,
                experience_count=len(rows),
                covered_until=max(
                    row["created_at"] for row in rows
                ),
            )
            created.append({"date": day, "summary": summary})

        return created

    def _uncovered_by_day(self, covered_until):
        by_day = {}

        with self.store._connect() as connection:
            if covered_until:
                rows = connection.execute(
                    "SELECT * FROM experiences WHERE created_at > ?"
                    " ORDER BY id",
                    (covered_until,),
                ).fetchall()
            else:
                rows = connection.execute(
                    "SELECT * FROM experiences ORDER BY id"
                ).fetchall()

        for row in rows:
            if row["source"] not in CONVERSATION_SOURCES:
                continue

            day = str(row["created_at"])[:10]
            by_day.setdefault(day, []).append(dict(row))

        return by_day

    def _summarise(self, day, rows):
        contents = [row["content"] for row in rows]
        mechanical = (
            f"{self.owner} and Aegis talked about: "
            + "; ".join(self._snippets(contents))
        )

        if not self.provider:
            return mechanical

        try:
            phrased = self.provider._chat(
                "Summarise this day's conversation between "
                f"{self.owner} and Aegis in ONE or TWO short "
                "sentences, third person, only describing what was "
                "actually said. Messages:\n"
                + "\n".join(f"- {content}" for content in contents[:30]),
                role="reflection",
            ).strip()
        except Exception:
            return mechanical

        if not phrased or len(phrased) > 400:
            return mechanical

        return phrased

    def _snippets(self, contents, limit=5):
        snippets = []

        for content in contents:
            snippet = content.strip().replace("\n", " ")[:60]

            if snippet and snippet not in snippets:
                snippets.append(snippet)

            if len(snippets) >= limit:
                break

        return snippets
