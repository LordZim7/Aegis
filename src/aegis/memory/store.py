"""SQLite persistence, schema v2.

Persists the full audit trail: experiences, observations, proposals,
candidates (with evidence + aliases), beliefs (with evidence + append-only
history), and reflection runs. Nothing important is deleted — candidates
and beliefs carry status flags instead.
"""

import datetime
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from aegis.core.models import (
    Belief,
    CandidateBelief,
    Experience,
    Observation,
    ObservationAnalysis,
)


class SQLiteMemoryStore:

    SCHEMA_VERSION = 8

    def __init__(self, database_path):
        self.database_path = Path(database_path)

    def backup(self, directory=None, retain=14):
        """Copy the database to a dated file in ``directory`` (default:
        a ``backups`` folder beside it), keeping the newest ``retain``
        copies. The memory database is the one part of Aegis that cannot
        be rebuilt from code — beliefs, evidence, and history live only
        here — so every session starts by protecting it. Uses SQLite's
        online backup API (safe alongside other connections). At most
        one backup per day: an existing file for today is left alone.
        Returns the backup path, or None when there is nothing to back
        up. Never raises — a failed backup must not block startup."""
        try:
            if not self.database_path.exists():
                return None

            directory = (
                Path(directory)
                if directory
                else self.database_path.parent / "backups"
            )
            directory.mkdir(parents=True, exist_ok=True)

            stamp = datetime.date.today().isoformat()
            stem = self.database_path.stem
            target = directory / f"{stem}-{stamp}.db"

            if not target.exists():
                with self._connect() as source:
                    destination = sqlite3.connect(target)

                    try:
                        source.backup(destination)
                    finally:
                        destination.close()

            for stale in sorted(directory.glob(f"{stem}-*.db"))[:-retain]:
                stale.unlink()

            return target
        except Exception:  # noqa: BLE001
            return None

    def initialize(self):
        self.database_path.parent.mkdir(parents=True, exist_ok=True)

        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS schema_version (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    version INTEGER NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS experiences (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    content TEXT NOT NULL,
                    source TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS observations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    experience_id INTEGER NOT NULL,
                    topic TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    confidence INTEGER NOT NULL,
                    importance TEXT NOT NULL,
                    possible_beliefs TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (experience_id) REFERENCES experiences(id)
                );

                CREATE TABLE IF NOT EXISTS proposals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    observation_id INTEGER,
                    target_belief TEXT NOT NULL,
                    action TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    confidence INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    source TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (observation_id) REFERENCES observations(id)
                );

                CREATE TABLE IF NOT EXISTS candidate_beliefs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL UNIQUE,
                    understanding TEXT NOT NULL,
                    confidence INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active',
                    last_evidence_at TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS candidate_evidence (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    candidate_title TEXT NOT NULL,
                    observation_id INTEGER NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(candidate_title, observation_id),
                    FOREIGN KEY (observation_id) REFERENCES observations(id)
                );

                CREATE TABLE IF NOT EXISTS candidate_aliases (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    candidate_title TEXT NOT NULL,
                    alias TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(candidate_title, alias)
                );

                CREATE TABLE IF NOT EXISTS beliefs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL UNIQUE,
                    understanding TEXT NOT NULL,
                    confidence INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'stable',
                    last_reinforced_at TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS belief_evidence (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    belief_title TEXT NOT NULL,
                    observation_id INTEGER NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(belief_title, observation_id),
                    FOREIGN KEY (observation_id) REFERENCES observations(id)
                );

                CREATE TABLE IF NOT EXISTS belief_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    belief_title TEXT NOT NULL,
                    entry TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS reflection_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    run_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    summary TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS evidence (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    key TEXT NOT NULL,
                    value TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    polarity TEXT NOT NULL DEFAULT 'positive',
                    speaker TEXT NOT NULL,
                    supporting_text TEXT NOT NULL,
                    confidence INTEGER NOT NULL,
                    experience_id INTEGER,
                    investigation_id INTEGER,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS investigations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    topic TEXT NOT NULL UNIQUE,
                    status TEXT NOT NULL DEFAULT 'open',
                    confidence INTEGER NOT NULL DEFAULT 30,
                    open_questions TEXT NOT NULL,
                    asked_count INTEGER NOT NULL DEFAULT 0,
                    last_asked_at TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS observation_evidence (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    observation_id INTEGER NOT NULL,
                    evidence_id INTEGER NOT NULL,
                    UNIQUE(observation_id, evidence_id)
                );

                CREATE TABLE IF NOT EXISTS belief_confidence_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    belief_title TEXT NOT NULL,
                    confidence INTEGER NOT NULL,
                    reason TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS reflection_journal (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    report TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS episodes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    date TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    experience_count INTEGER NOT NULL,
                    covered_until TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS embeddings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text_hash TEXT NOT NULL UNIQUE,
                    vector TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS reasoning_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    question TEXT NOT NULL,
                    conclusion TEXT NOT NULL,
                    confidence INTEGER NOT NULL,
                    trace TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS goals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    completed_at TEXT
                );

                CREATE TABLE IF NOT EXISTS goal_tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    goal_id INTEGER NOT NULL,
                    description TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'todo',
                    blocker TEXT,
                    order_index INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (goal_id) REFERENCES goals(id)
                );
                """
            )
            self._migrate(connection)
            self._set_schema_version(connection)

    def _migrate(self, connection):
        """In-place upgrades for databases created by older schemas.
        Nothing is ever dropped."""
        columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(evidence)"
            )
        }

        if "polarity" not in columns:
            connection.execute(
                "ALTER TABLE evidence ADD COLUMN polarity TEXT"
                " NOT NULL DEFAULT 'positive'"
            )

    # -- loading -------------------------------------------------------

    def load_into(self, knowledge, working_limit=None):
        """Rehydrate knowledge. All records load for evidence linkage,
        but only the most recent working_limit experiences and
        observations enter working memory — learning lives in beliefs,
        not in an ever-growing transcript."""
        with self._connect() as connection:
            experiences_by_id = {}
            all_experiences = []

            for row in connection.execute(
                "SELECT * FROM experiences ORDER BY id"
            ):
                experience = Experience(
                    content=row["content"],
                    source=row["source"],
                )
                experience.id = row["id"]
                experience.created_at = row["created_at"]
                experiences_by_id[experience.id] = experience
                all_experiences.append(experience)

            observations_by_id = {}
            all_observations = []

            for row in connection.execute(
                "SELECT * FROM observations ORDER BY id"
            ):
                analysis = ObservationAnalysis(
                    topic=row["topic"],
                    summary=row["summary"],
                    reason=row["reason"],
                    confidence=row["confidence"],
                    importance=row["importance"],
                    possible_beliefs=json.loads(row["possible_beliefs"]),
                )
                observation = Observation(
                    experience=experiences_by_id[row["experience_id"]],
                    analysis=analysis,
                )
                observation.id = row["id"]
                observation.created_at = row["created_at"]
                observations_by_id[observation.id] = observation
                all_observations.append(observation)

            if working_limit:
                all_experiences = all_experiences[-working_limit:]
                all_observations = all_observations[-working_limit:]

            for experience in all_experiences:
                knowledge.add_experience(experience)

            for observation in all_observations:
                knowledge.add_observation(observation)

            knowledge.episodic.episodes = self.load_episodes()

            for row in connection.execute(
                "SELECT * FROM candidate_beliefs ORDER BY title"
            ):
                candidate = CandidateBelief(
                    title=row["title"],
                    understanding=row["understanding"],
                    confidence=row["confidence"],
                )
                candidate.id = row["id"]
                candidate.status = row["status"]
                candidate.last_evidence_at = row["last_evidence_at"]
                candidate.aliases = self._load_aliases(
                    connection, row["title"]
                )
                candidate.evidence = self._load_evidence(
                    connection,
                    "candidate_evidence",
                    "candidate_title",
                    row["title"],
                    observations_by_id,
                )
                # Append directly: rows were already merged/canonicalized
                # when first saved; re-merging on load would double-count.
                knowledge.semantic.candidate_beliefs.append(candidate)

            for row in connection.execute(
                "SELECT * FROM beliefs ORDER BY title"
            ):
                belief = Belief(
                    title=row["title"],
                    understanding=row["understanding"],
                    confidence=row["confidence"],
                )
                belief.id = row["id"]
                belief.status = row["status"]
                belief.last_reinforced_at = row["last_reinforced_at"]
                belief.evidence = self._load_evidence(
                    connection,
                    "belief_evidence",
                    "belief_title",
                    row["title"],
                    observations_by_id,
                )
                belief.history = self._load_history(
                    connection, row["title"]
                )
                knowledge.add_belief(belief)

    # -- saving --------------------------------------------------------

    def save_cycle(
        self,
        experience,
        observation,
        proposals,
        candidates,
        beliefs=None,
    ):
        beliefs = beliefs or []

        with self._connect() as connection:
            experience_id = self._save_experience(connection, experience)
            observation_id = self._save_observation(
                connection, observation, experience_id
            )

            for proposal in proposals:
                self._save_proposal(connection, proposal, observation_id)

            for candidate in candidates:
                self._upsert_candidate(connection, candidate)

                for evidence in candidate.evidence:
                    if hasattr(evidence, "id"):
                        self._link_evidence(
                            connection,
                            "candidate_evidence",
                            "candidate_title",
                            candidate.title,
                            evidence.id,
                        )

                for alias in candidate.aliases:
                    self._save_alias(connection, candidate.title, alias)

            for belief in beliefs:
                self._save_belief(connection, belief)

    def save_candidates(self, candidates):
        with self._connect() as connection:
            for candidate in candidates:
                self._upsert_candidate(connection, candidate)

                for alias in candidate.aliases:
                    self._save_alias(connection, candidate.title, alias)

                for evidence in candidate.evidence:
                    if hasattr(evidence, "id"):
                        self._link_evidence(
                            connection,
                            "candidate_evidence",
                            "candidate_title",
                            candidate.title,
                            evidence.id,
                        )

    def save_beliefs(self, beliefs):
        with self._connect() as connection:
            for belief in beliefs:
                self._save_belief(connection, belief)

    def _save_belief(self, connection, belief):
        self._upsert_belief(connection, belief)

        for evidence in belief.evidence:
            if hasattr(evidence, "id"):
                self._link_evidence(
                    connection,
                    "belief_evidence",
                    "belief_title",
                    belief.title,
                    evidence.id,
                )

        for entry in belief.history:
            self._save_history(connection, belief.title, entry)

    # -- evidence ---------------------------------------------------------

    def save_evidence(self, evidence):
        with self._connect() as connection:
            if getattr(evidence, "id", None) is not None:
                connection.execute(
                    """
                    UPDATE evidence
                    SET investigation_id = ?, confidence = ?
                    WHERE id = ?
                    """,
                    (
                        evidence.investigation_id,
                        evidence.confidence,
                        evidence.id,
                    ),
                )
                return evidence.id

            cursor = connection.execute(
                """
                INSERT INTO evidence (
                    key, value, kind, polarity, speaker,
                    supporting_text, confidence, experience_id,
                    investigation_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    evidence.key,
                    evidence.value,
                    evidence.kind,
                    getattr(evidence, "polarity", "positive"),
                    evidence.speaker,
                    evidence.supporting_text,
                    evidence.confidence,
                    evidence.experience_id,
                    evidence.investigation_id,
                ),
            )
            evidence.id = cursor.lastrowid
            return evidence.id

    def load_evidence(self, investigation_id=None):
        with self._connect() as connection:
            if investigation_id is not None:
                rows = connection.execute(
                    "SELECT * FROM evidence WHERE investigation_id = ?"
                    " ORDER BY id",
                    (investigation_id,),
                ).fetchall()
            else:
                rows = connection.execute(
                    "SELECT * FROM evidence ORDER BY id"
                ).fetchall()

            return [dict(row) for row in rows]

    def evidence_count_for_topic(self, topic):
        """Evidence rows mentioning this topic (by value or via the
        topic's investigation)."""
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT COUNT(*) AS n FROM evidence
                WHERE lower(value) = lower(?)
                OR investigation_id IN (
                    SELECT id FROM investigations
                    WHERE lower(topic) = lower(?)
                )
                """,
                (topic, topic),
            ).fetchone()

            return row["n"]

    def link_observation_evidence(self, observation_id, evidence_ids):
        with self._connect() as connection:
            for evidence_id in evidence_ids:
                connection.execute(
                    """
                    INSERT OR IGNORE INTO observation_evidence (
                        observation_id, evidence_id
                    )
                    VALUES (?, ?)
                    """,
                    (observation_id, evidence_id),
                )

    def evidence_for_observation(self, observation_id):
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT e.* FROM evidence e
                JOIN observation_evidence oe
                  ON oe.evidence_id = e.id
                WHERE oe.observation_id = ?
                ORDER BY e.id
                """,
                (observation_id,),
            ).fetchall()

            return [dict(row) for row in rows]

    # -- investigations -----------------------------------------------------

    def save_investigation(self, investigation):
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO investigations (
                    topic, status, confidence, open_questions,
                    asked_count, last_asked_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(topic) DO UPDATE SET
                    status = excluded.status,
                    confidence = excluded.confidence,
                    open_questions = excluded.open_questions,
                    asked_count = excluded.asked_count,
                    last_asked_at = excluded.last_asked_at,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (
                    investigation.topic,
                    investigation.status,
                    investigation.confidence,
                    json.dumps(investigation.open_questions),
                    investigation.asked_count,
                    investigation.last_asked_at,
                ),
            )

            if getattr(investigation, "id", None) is None:
                row = connection.execute(
                    "SELECT id FROM investigations WHERE topic = ?",
                    (investigation.topic,),
                ).fetchone()
                investigation.id = row["id"]

            return investigation.id

    def load_investigations(self, status=None):
        with self._connect() as connection:
            if status:
                rows = connection.execute(
                    "SELECT * FROM investigations WHERE status = ?"
                    " ORDER BY id",
                    (status,),
                ).fetchall()
            else:
                rows = connection.execute(
                    "SELECT * FROM investigations ORDER BY id"
                ).fetchall()

            return [dict(row) for row in rows]

    # -- belief confidence history -------------------------------------------

    def record_belief_confidence(self, title, confidence, reason):
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO belief_confidence_history (
                    belief_title, confidence, reason
                )
                VALUES (?, ?, ?)
                """,
                (title, confidence, reason),
            )

    def belief_confidence_history(self, title):
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM belief_confidence_history
                WHERE lower(belief_title) = lower(?)
                ORDER BY id
                """,
                (title,),
            ).fetchall()

            return [dict(row) for row in rows]

    # -- episodes ---------------------------------------------------------------

    def save_episode(self, date, summary, experience_count, covered_until):
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO episodes (
                    date, summary, experience_count, covered_until
                )
                VALUES (?, ?, ?, ?)
                """,
                (date, summary, experience_count, covered_until),
            )

    def load_episodes(self, limit=None):
        with self._connect() as connection:
            query = "SELECT * FROM episodes ORDER BY id"

            rows = connection.execute(query).fetchall()
            episodes = [dict(row) for row in rows]

            if limit:
                episodes = episodes[-limit:]

            return episodes

    def last_episode_coverage(self):
        """The latest experience timestamp already covered by an
        episode, or None."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT MAX(covered_until) AS m FROM episodes"
            ).fetchone()

            return row["m"]

    # -- goals ---------------------------------------------------------------------

    def create_goal(self, title):
        with self._connect() as connection:
            cursor = connection.execute(
                "INSERT INTO goals (title) VALUES (?)", (title,)
            )
            return cursor.lastrowid

    def add_goal_task(self, goal_id, description, order_index=0):
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO goal_tasks (
                    goal_id, description, order_index
                )
                VALUES (?, ?, ?)
                """,
                (goal_id, description, order_index),
            )
            return cursor.lastrowid

    def update_goal_task(self, task_id, status, blocker=None):
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE goal_tasks
                SET status = ?, blocker = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (status, blocker, task_id),
            )
            connection.execute(
                """
                UPDATE goals SET updated_at = CURRENT_TIMESTAMP
                WHERE id = (
                    SELECT goal_id FROM goal_tasks WHERE id = ?
                )
                """,
                (task_id,),
            )

    def set_goal_status(self, goal_id, status):
        with self._connect() as connection:
            completed = (
                "CURRENT_TIMESTAMP" if status == "completed" else "NULL"
            )
            connection.execute(
                f"""
                UPDATE goals
                SET status = ?, updated_at = CURRENT_TIMESTAMP,
                    completed_at = {completed}
                WHERE id = ?
                """,
                (status, goal_id),
            )

    def load_goals(self, status=None):
        with self._connect() as connection:
            if status:
                goal_rows = connection.execute(
                    "SELECT * FROM goals WHERE status = ? ORDER BY id",
                    (status,),
                ).fetchall()
            else:
                goal_rows = connection.execute(
                    "SELECT * FROM goals ORDER BY id"
                ).fetchall()

            goals = []

            for row in goal_rows:
                goal = dict(row)
                goal["tasks"] = [
                    dict(task)
                    for task in connection.execute(
                        "SELECT * FROM goal_tasks WHERE goal_id = ?"
                        " ORDER BY order_index, id",
                        (goal["id"],),
                    )
                ]
                goals.append(goal)

            return goals

    # -- reasoning log ------------------------------------------------------------

    def record_reasoning(self, trace):
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO reasoning_log (
                    question, conclusion, confidence, trace
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    trace.question,
                    trace.conclusion,
                    trace.confidence,
                    json.dumps(trace.as_dict()),
                ),
            )

    def recent_reasoning(self, limit=5):
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM reasoning_log ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()

            entries = []

            for row in rows:
                entry = dict(row)
                entry["trace"] = json.loads(entry["trace"])
                entries.append(entry)

            return entries

    # -- embedding cache ---------------------------------------------------------

    def get_embedding(self, text_hash):
        with self._connect() as connection:
            row = connection.execute(
                "SELECT vector FROM embeddings WHERE text_hash = ?",
                (text_hash,),
            ).fetchone()

            return json.loads(row["vector"]) if row else None

    def put_embedding(self, text_hash, vector):
        with self._connect() as connection:
            connection.execute(
                "INSERT OR IGNORE INTO embeddings (text_hash, vector)"
                " VALUES (?, ?)",
                (text_hash, json.dumps(vector)),
            )

    # -- reflection journal ----------------------------------------------------

    def record_journal(self, kind, report):
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO reflection_journal (kind, report)"
                " VALUES (?, ?)",
                (kind, json.dumps(report)),
            )

    def last_journal(self, kind=None):
        with self._connect() as connection:
            if kind:
                row = connection.execute(
                    "SELECT * FROM reflection_journal WHERE kind = ?"
                    " ORDER BY id DESC LIMIT 1",
                    (kind,),
                ).fetchone()
            else:
                row = connection.execute(
                    "SELECT * FROM reflection_journal"
                    " ORDER BY id DESC LIMIT 1"
                ).fetchone()

            if not row:
                return None

            entry = dict(row)
            entry["report"] = json.loads(entry["report"])
            return entry

    # -- reflection runs -------------------------------------------------

    def record_reflection_run(self, kind, summary, run_at=None):
        with self._connect() as connection:
            if run_at:
                connection.execute(
                    """
                    INSERT INTO reflection_runs (kind, run_at, summary)
                    VALUES (?, ?, ?)
                    """,
                    (kind, run_at, json.dumps(summary)),
                )
            else:
                connection.execute(
                    """
                    INSERT INTO reflection_runs (kind, summary)
                    VALUES (?, ?)
                    """,
                    (kind, json.dumps(summary)),
                )

    def last_reflection_run(self, kind):
        """Return the most recent run_at for this kind, or None."""
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT run_at
                FROM reflection_runs
                WHERE kind = ?
                ORDER BY id DESC
                LIMIT 1
                """,
                (kind,),
            ).fetchone()

            return row["run_at"] if row else None

    def reflection_runs(self, kind=None):
        with self._connect() as connection:
            if kind:
                rows = connection.execute(
                    "SELECT * FROM reflection_runs WHERE kind = ?"
                    " ORDER BY id",
                    (kind,),
                ).fetchall()
            else:
                rows = connection.execute(
                    "SELECT * FROM reflection_runs ORDER BY id"
                ).fetchall()

            return [dict(row) for row in rows]

    def get_schema_version(self):
        with self._connect() as connection:
            row = connection.execute(
                "SELECT version FROM schema_version WHERE id = 1"
            ).fetchone()

            return row["version"] if row else 0

    # -- internals -------------------------------------------------------

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row

        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    def _set_schema_version(self, connection):
        connection.execute(
            """
            INSERT INTO schema_version (id, version)
            VALUES (1, ?)
            ON CONFLICT(id) DO UPDATE SET
                version = excluded.version,
                updated_at = CURRENT_TIMESTAMP
            """,
            (self.SCHEMA_VERSION,),
        )

    def _save_experience(self, connection, experience):
        if hasattr(experience, "id"):
            return experience.id

        cursor = connection.execute(
            "INSERT INTO experiences (content, source) VALUES (?, ?)",
            (experience.content, experience.source),
        )
        experience.id = cursor.lastrowid
        return experience.id

    def _save_observation(self, connection, observation, experience_id):
        if hasattr(observation, "id"):
            return observation.id

        cursor = connection.execute(
            """
            INSERT INTO observations (
                experience_id, topic, summary, reason,
                confidence, importance, possible_beliefs
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                experience_id,
                observation.analysis.topic,
                observation.analysis.summary,
                observation.analysis.reason,
                observation.analysis.confidence,
                observation.analysis.importance,
                json.dumps(observation.analysis.possible_beliefs),
            ),
        )
        observation.id = cursor.lastrowid
        return observation.id

    def _save_proposal(self, connection, proposal, observation_id):
        connection.execute(
            """
            INSERT INTO proposals (
                observation_id, target_belief, action, reason,
                confidence, status, source
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                observation_id,
                proposal.target_belief,
                proposal.action,
                proposal.reason,
                proposal.confidence,
                proposal.status,
                proposal.source,
            ),
        )

    def _upsert_candidate(self, connection, candidate):
        connection.execute(
            """
            INSERT INTO candidate_beliefs (
                title, understanding, confidence, status, last_evidence_at
            )
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(title) DO UPDATE SET
                understanding = excluded.understanding,
                confidence = excluded.confidence,
                status = excluded.status,
                last_evidence_at = excluded.last_evidence_at,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                candidate.title,
                candidate.understanding,
                candidate.confidence,
                candidate.status,
                candidate.last_evidence_at,
            ),
        )

    def _upsert_belief(self, connection, belief):
        connection.execute(
            """
            INSERT INTO beliefs (
                title, understanding, confidence, status,
                last_reinforced_at
            )
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(title) DO UPDATE SET
                understanding = excluded.understanding,
                confidence = excluded.confidence,
                status = excluded.status,
                last_reinforced_at = excluded.last_reinforced_at,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                belief.title,
                belief.understanding,
                belief.confidence,
                belief.status,
                belief.last_reinforced_at,
            ),
        )

    def _link_evidence(
        self, connection, table, title_column, title, observation_id
    ):
        connection.execute(
            f"""
            INSERT OR IGNORE INTO {table} ({title_column}, observation_id)
            VALUES (?, ?)
            """,
            (title, observation_id),
        )

    def _save_alias(self, connection, candidate_title, alias):
        connection.execute(
            """
            INSERT OR IGNORE INTO candidate_aliases (
                candidate_title, alias
            )
            VALUES (?, ?)
            """,
            (candidate_title, alias),
        )

    def _save_history(self, connection, belief_title, entry):
        existing = connection.execute(
            """
            SELECT 1 FROM belief_history
            WHERE lower(belief_title) = lower(?) AND entry = ?
            """,
            (belief_title, entry),
        ).fetchone()

        if existing:
            return

        connection.execute(
            "INSERT INTO belief_history (belief_title, entry)"
            " VALUES (?, ?)",
            (belief_title, entry),
        )

    def _load_aliases(self, connection, candidate_title):
        rows = connection.execute(
            """
            SELECT alias FROM candidate_aliases
            WHERE lower(candidate_title) = lower(?)
            ORDER BY id
            """,
            (candidate_title,),
        ).fetchall()

        return [row["alias"] for row in rows]

    def _load_evidence(
        self, connection, table, title_column, title, observations_by_id
    ):
        rows = connection.execute(
            f"""
            SELECT observation_id FROM {table}
            WHERE lower({title_column}) = lower(?)
            ORDER BY id
            """,
            (title,),
        ).fetchall()

        return [
            observations_by_id[row["observation_id"]]
            for row in rows
            if row["observation_id"] in observations_by_id
        ]

    def _load_history(self, connection, belief_title):
        rows = connection.execute(
            """
            SELECT entry FROM belief_history
            WHERE lower(belief_title) = lower(?)
            ORDER BY id
            """,
            (belief_title,),
        ).fetchall()

        return [row["entry"] for row in rows]
