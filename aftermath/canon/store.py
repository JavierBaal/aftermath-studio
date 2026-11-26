"""The canon store: what is true in a universe, who knows it and since when.

``canon.db`` is the working copy. After every committed change the whole database is
written to ``canon.jsonl``, a readable dump that git can diff. If ``canon.db`` is lost
or damaged, it is rebuilt from the dump.
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import BaseModel

from .schema import SCHEMA, SCHEMA_VERSION, TABLES

CharacterStatus = Literal["active", "background", "retired"]
FactOrigin = Literal["simulation", "episode", "author", "amendment"]
Resolution = Literal["agreement", "ab_versions", "editorial_council", "author_decision"]


class CanonError(ValueError):
    """A change that would break the canon's rules."""


class Character(BaseModel):
    id: str
    name: str
    status: CharacterStatus
    arrival_day: int
    profile: str


class Relationship(BaseModel):
    id: int
    a: str
    b: str
    type: str
    past: str
    tension: str
    from_day: int
    to_day: int | None


class Fact(BaseModel):
    id: str
    text: str
    day: int
    origin: FactOrigin
    source: str
    status: Literal["active", "voided"]
    voided_by: str
    created_at: str


class KnownFact(Fact):
    since_day: int
    how: str


class Knower(BaseModel):
    character: str
    since_day: int
    how: str


class Thread(BaseModel):
    id: str
    description: str
    opened_in: str
    opened_day: int
    closed_in: str
    closed_day: int | None
    status: Literal["open", "closed", "abandoned"]
    created_at: str


class Arc(BaseModel):
    id: str
    start_day: int
    end_day: int
    status: Literal["planned", "running", "done", "discarded"]
    trial: bool
    summary: str


class Round(BaseModel):
    id: str
    arc: str
    start_day: int
    end_day: int
    active_characters: list[str]
    status: Literal["planned", "running", "done", "failed"]


class Disagreement(BaseModel):
    id: int
    topic: str
    author_position: str
    claude_position: str
    resolution: str
    resolved_how: Resolution | None
    created_at: str
    resolved_at: str | None


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


class Canon:
    """Access to one universe's ``canon.db``.

    Every public method that writes runs in a transaction. Group several writes
    atomically (for example, approving an episode) with ``transaction()``; the dump is
    written once, when the outermost transaction commits.
    """

    def __init__(self, conn: sqlite3.Connection, dump_path: Path | None) -> None:
        self._conn = conn
        self._dump_path = dump_path
        self._depth = 0

    # ------------------------------------------------------------------ lifecycle

    @classmethod
    def create(
        cls, db_path: str | os.PathLike, dump_path: str | os.PathLike | None = None
    ) -> Canon:
        db_path = Path(db_path)
        if db_path.exists():
            raise CanonError(f"{db_path} already exists")
        conn = _connect(db_path)
        conn.executescript(SCHEMA)
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        canon = cls(conn, Path(dump_path) if dump_path else None)
        canon._write_dump()
        return canon

    @classmethod
    def open(cls, db_path: str | os.PathLike, dump_path: str | os.PathLike | None = None) -> Canon:
        """Open a canon, rebuilding ``canon.db`` from the dump when it is missing."""
        db_path = Path(db_path)
        dump = Path(dump_path) if dump_path else None
        if not db_path.exists():
            if dump is None or not dump.exists():
                raise CanonError(f"neither {db_path} nor its dump exist")
            rebuild(dump, db_path)
        conn = _connect(db_path)
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version != SCHEMA_VERSION:
            conn.close()
            raise CanonError(f"{db_path} has schema version {version}; expected {SCHEMA_VERSION}")
        return cls(conn, dump)

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        if self._depth == 0:
            self._conn.execute("BEGIN IMMEDIATE")
        self._depth += 1
        try:
            yield
        except BaseException:
            self._depth -= 1
            if self._depth == 0:
                self._conn.execute("ROLLBACK")
            raise
        self._depth -= 1
        if self._depth == 0:
            self._conn.execute("COMMIT")
            self._write_dump()

    # ---------------------------------------------------------------- characters

    def add_character(
        self,
        id: str,
        name: str,
        profile: str,
        arrival_day: int = 0,
        status: CharacterStatus = "active",
    ) -> Character:
        with self.transaction():
            if self.get_character(id):
                raise CanonError(f"character {id!r} already exists")
            self._conn.execute(
                "INSERT INTO characters (id, name, status, arrival_day, profile) VALUES (?, ?, ?, ?, ?)",
                (id, name, status, arrival_day, profile),
            )
        return self._character(id)

    def get_character(self, id: str) -> Character | None:
        row = self._conn.execute("SELECT * FROM characters WHERE id = ?", (id,)).fetchone()
        return Character.model_validate(dict(row)) if row else None

    def characters(self, status: CharacterStatus | None = None) -> list[Character]:
        sql, args = "SELECT * FROM characters", ()
        if status:
            sql, args = sql + " WHERE status = ?", (status,)
        rows = self._conn.execute(sql + " ORDER BY arrival_day, id", args)
        return [Character.model_validate(dict(r)) for r in rows]

    def set_character_status(self, id: str, status: CharacterStatus) -> Character:
        self._character(id)
        with self.transaction():
            self._conn.execute("UPDATE characters SET status = ? WHERE id = ?", (status, id))
        return self._character(id)

    def _character(self, id: str) -> Character:
        c = self.get_character(id)
        if c is None:
            raise CanonError(f"unknown character {id!r}")
        return c

    # ------------------------------------------------------------- relationships

    def relate(
        self, a: str, b: str, type: str, day: int, tension: str = "", past: str = ""
    ) -> Relationship:
        """Set the relationship between two characters from ``day`` on.

        An existing open relationship is closed on ``day``; if it started that same
        day, it is replaced instead, so no zero-length rows are left behind.
        """
        if a == b:
            raise CanonError("a character cannot relate to themselves")
        self._character(a)
        self._character(b)
        a, b = sorted((a, b))
        with self.transaction():
            current = self._open_relationship(a, b)
            if current and day < current.from_day:
                raise CanonError(
                    f"{a}–{b} changed on day {current.from_day}; cannot set it again on day {day}"
                )
            if current and day == current.from_day:
                self._conn.execute("DELETE FROM relationships WHERE id = ?", (current.id,))
            elif current:
                self._conn.execute(
                    "UPDATE relationships SET to_day = ? WHERE id = ?", (day, current.id)
                )
            cur = self._conn.execute(
                "INSERT INTO relationships (a, b, type, past, tension, from_day) VALUES (?, ?, ?, ?, ?, ?)",
                (a, b, type, past, tension, day),
            )
            new_id = cur.lastrowid
        row = self._conn.execute("SELECT * FROM relationships WHERE id = ?", (new_id,)).fetchone()
        return Relationship.model_validate(dict(row))

    def end_relationship(self, a: str, b: str, day: int) -> None:
        a, b = sorted((a, b))
        current = self._open_relationship(a, b)
        if current is None:
            raise CanonError(f"{a} and {b} have no current relationship")
        if day < current.from_day:
            raise CanonError(
                f"{a}–{b} started on day {current.from_day}; cannot end it on day {day}"
            )
        with self.transaction():
            self._conn.execute(
                "UPDATE relationships SET to_day = ? WHERE id = ?", (day, current.id)
            )

    def relationships(
        self, character: str | None = None, day: int | None = None
    ) -> list[Relationship]:
        """Relationships in force on ``day`` (or the current ones when ``day`` is None)."""
        where, args = [], []
        if day is None:
            where.append("to_day IS NULL")
        else:
            where.append("from_day <= ? AND (to_day IS NULL OR to_day > ?)")
            args += [day, day]
        if character:
            where.append("(a = ? OR b = ?)")
            args += [character, character]
        rows = self._conn.execute(
            f"SELECT * FROM relationships WHERE {' AND '.join(where)} ORDER BY a, b", args
        )
        return [Relationship.model_validate(dict(r)) for r in rows]

    def relationship_history(self, a: str, b: str) -> list[Relationship]:
        a, b = sorted((a, b))
        rows = self._conn.execute(
            "SELECT * FROM relationships WHERE a = ? AND b = ? ORDER BY from_day", (a, b)
        )
        return [Relationship.model_validate(dict(r)) for r in rows]

    def _open_relationship(self, a: str, b: str) -> Relationship | None:
        row = self._conn.execute(
            "SELECT * FROM relationships WHERE a = ? AND b = ? AND to_day IS NULL", (a, b)
        ).fetchone()
        return Relationship.model_validate(dict(row)) if row else None

    # --------------------------------------------------------------------- facts

    def add_fact(self, text: str, day: int, origin: FactOrigin, source: str = "") -> Fact:
        if not text.strip():
            raise CanonError("a fact needs text")
        with self.transaction():
            fact_id = self._next_id("facts", "F")
            self._conn.execute(
                "INSERT INTO facts (id, text, day, origin, source, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (fact_id, text.strip(), day, origin, source, _now()),
            )
        return self._fact(fact_id)

    def get_fact(self, id: str) -> Fact | None:
        row = self._conn.execute("SELECT * FROM facts WHERE id = ?", (id,)).fetchone()
        return Fact.model_validate(dict(row)) if row else None

    def facts(
        self,
        until_day: int | None = None,
        origin: FactOrigin | None = None,
        include_voided: bool = False,
    ) -> list[Fact]:
        where, args = [], []
        if until_day is not None:
            where.append("day <= ?")
            args.append(until_day)
        if origin:
            where.append("origin = ?")
            args.append(origin)
        if not include_voided:
            where.append("status = 'active'")
        sql = "SELECT * FROM facts" + (f" WHERE {' AND '.join(where)}" if where else "")
        rows = self._conn.execute(sql + " ORDER BY day, id", args)
        return [Fact.model_validate(dict(r)) for r in rows]

    def void_fact(self, id: str, voided_by: str) -> Fact:
        """Mark a fact as no longer true, keeping it on record (amendments, US-38)."""
        if not voided_by.strip():
            raise CanonError("say what voids the fact (for example, the amendment id)")
        self._fact(id)
        with self.transaction():
            self._conn.execute(
                "UPDATE facts SET status = 'voided', voided_by = ? WHERE id = ?", (voided_by, id)
            )
        return self._fact(id)

    def _fact(self, id: str) -> Fact:
        f = self.get_fact(id)
        if f is None:
            raise CanonError(f"unknown fact {id!r}")
        return f

    # ----------------------------------------------------------------- knowledge

    def grant_knowledge(self, character: str, fact: str, since_day: int, how: str) -> None:
        """Record that ``character`` knows ``fact`` from ``since_day`` on.

        Nobody can know a fact before it happens. If the character already knew it,
        the earliest date wins and keeps its ``how``.
        """
        self._character(character)
        f = self._fact(fact)
        if since_day < f.day:
            raise CanonError(
                f"{character} cannot know {fact} on day {since_day}; it happens on day {f.day}"
            )
        with self.transaction():
            self._conn.execute(
                """
                INSERT INTO knowledge (character, fact, since_day, how) VALUES (?, ?, ?, ?)
                ON CONFLICT (character, fact) DO UPDATE SET
                    how = CASE WHEN excluded.since_day < since_day THEN excluded.how ELSE how END,
                    since_day = MIN(since_day, excluded.since_day)
                """,
                (character, fact, since_day, how),
            )

    def what_knows(self, character: str, day: int) -> list[KnownFact]:
        """The facts ``character`` knows on ``day``: dated on or before it, known since on
        or before it, and not voided. The question every agent call and continuity check
        depends on."""
        self._character(character)
        rows = self._conn.execute(
            """
            SELECT f.*, k.since_day, k.how
            FROM knowledge k JOIN facts f ON f.id = k.fact
            WHERE k.character = ? AND k.since_day <= ? AND f.day <= ? AND f.status = 'active'
            ORDER BY f.day, f.id
            """,
            (character, day, day),
        )
        return [KnownFact.model_validate(dict(r)) for r in rows]

    def who_knows(self, fact: str, day: int | None = None) -> list[Knower]:
        self._fact(fact)
        sql = "SELECT character, since_day, how FROM knowledge WHERE fact = ?"
        args: list[Any] = [fact]
        if day is not None:
            sql += " AND since_day <= ?"
            args.append(day)
        rows = self._conn.execute(sql + " ORDER BY since_day, character", args)
        return [Knower.model_validate(dict(r)) for r in rows]

    # ------------------------------------------------------------------- threads

    def open_thread(self, description: str, day: int, opened_in: str = "") -> Thread:
        with self.transaction():
            thread_id = self._next_id("threads", "T")
            self._conn.execute(
                "INSERT INTO threads (id, description, opened_in, opened_day, created_at) VALUES (?, ?, ?, ?, ?)",
                (thread_id, description, opened_in, day, _now()),
            )
        return self._thread(thread_id)

    def close_thread(
        self, id: str, day: int, closed_in: str = "", abandoned: bool = False
    ) -> Thread:
        t = self._thread(id)
        if t.status != "open":
            raise CanonError(f"thread {id} is already {t.status}")
        if day < t.opened_day:
            raise CanonError(
                f"thread {id} opened on day {t.opened_day}; cannot close it on day {day}"
            )
        with self.transaction():
            self._conn.execute(
                "UPDATE threads SET status = ?, closed_day = ?, closed_in = ? WHERE id = ?",
                ("abandoned" if abandoned else "closed", day, closed_in, id),
            )
        return self._thread(id)

    def threads(
        self, status: Literal["open", "closed", "abandoned"] | None = "open"
    ) -> list[Thread]:
        sql, args = "SELECT * FROM threads", ()
        if status:
            sql, args = sql + " WHERE status = ?", (status,)
        return [
            Thread.model_validate(dict(r))
            for r in self._conn.execute(sql + " ORDER BY opened_day, id", args)
        ]

    def _thread(self, id: str) -> Thread:
        row = self._conn.execute("SELECT * FROM threads WHERE id = ?", (id,)).fetchone()
        if row is None:
            raise CanonError(f"unknown thread {id!r}")
        return Thread.model_validate(dict(row))

    # -------------------------------------------------------------- arcs, rounds

    def create_arc(self, id: str, start_day: int, end_day: int) -> Arc:
        if self.get_arc(id):
            raise CanonError(f"arc {id!r} already exists")
        with self.transaction():
            self._conn.execute(
                "INSERT INTO arcs (id, start_day, end_day, status) VALUES (?, ?, ?, 'running')",
                (id, start_day, end_day),
            )
        return self.get_arc(id)

    def get_arc(self, id: str) -> Arc | None:
        row = self._conn.execute("SELECT * FROM arcs WHERE id = ?", (id,)).fetchone()
        return Arc.model_validate(dict(row)) if row else None

    def arcs(self) -> list[Arc]:
        rows = self._conn.execute("SELECT * FROM arcs ORDER BY start_day, id")
        return [Arc.model_validate(dict(r)) for r in rows]

    def finish_arc(self, id: str, status: Literal["done", "discarded"], summary: str = "") -> Arc:
        if not self.get_arc(id):
            raise CanonError(f"unknown arc {id!r}")
        with self.transaction():
            self._conn.execute(
                "UPDATE arcs SET status = ?, summary = ? WHERE id = ?", (status, summary, id)
            )
        return self.get_arc(id)

    def record_round(
        self,
        id: str,
        arc: str,
        start_day: int,
        end_day: int,
        active_characters: list[str],
        status: Literal["done", "failed"],
    ) -> Round:
        with self.transaction():
            self._conn.execute(
                """INSERT INTO rounds (id, arc, start_day, end_day, active_characters, status)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (id, arc, start_day, end_day, json.dumps(active_characters), status),
            )
        return self.rounds(arc)[-1]

    def rounds(self, arc: str | None = None) -> list[Round]:
        sql, args = "SELECT * FROM rounds", ()
        if arc:
            sql, args = sql + " WHERE arc = ?", (arc,)
        out = []
        for r in self._conn.execute(sql + " ORDER BY start_day, rowid", args):
            row = dict(r)
            row["active_characters"] = json.loads(row["active_characters"])
            out.append(Round.model_validate(row))
        return out

    def last_day(self) -> int:
        """The latest in-world day the canon has reached (end of the last finished round,
        or the latest fact)."""
        row = self._conn.execute(
            """SELECT MAX(d) FROM (
                 SELECT MAX(end_day) AS d FROM rounds WHERE status = 'done'
                 UNION ALL SELECT MAX(day) FROM facts WHERE status = 'active')"""
        ).fetchone()
        return row[0] if row and row[0] is not None else 0

    # ------------------------------------------------------------- disagreements

    def record_disagreement(
        self, topic: str, author_position: str, claude_position: str
    ) -> Disagreement:
        with self.transaction():
            cur = self._conn.execute(
                "INSERT INTO disagreements (topic, author_position, claude_position, created_at) VALUES (?, ?, ?, ?)",
                (topic, author_position, claude_position, _now()),
            )
            new_id = cur.lastrowid
        return self._disagreement(new_id)

    def resolve_disagreement(self, id: int, resolution: str, how: Resolution) -> Disagreement:
        d = self._disagreement(id)
        if d.resolved_how:
            raise CanonError(f"disagreement {id} is already resolved")
        with self.transaction():
            self._conn.execute(
                "UPDATE disagreements SET resolution = ?, resolved_how = ?, resolved_at = ? WHERE id = ?",
                (resolution, how, _now(), id),
            )
        return self._disagreement(id)

    def disagreements(self, open_only: bool = False) -> list[Disagreement]:
        sql = "SELECT * FROM disagreements" + (" WHERE resolved_how IS NULL" if open_only else "")
        return [
            Disagreement.model_validate(dict(r)) for r in self._conn.execute(sql + " ORDER BY id")
        ]

    def _disagreement(self, id: int) -> Disagreement:
        row = self._conn.execute("SELECT * FROM disagreements WHERE id = ?", (id,)).fetchone()
        if row is None:
            raise CanonError(f"unknown disagreement {id}")
        return Disagreement.model_validate(dict(row))

    # -------------------------------------------------------------------- events

    def log_event(
        self,
        type: str,
        actor: str = "",
        data: dict[str, Any] | None = None,
        *,
        model: str = "",
        cache_hit_tokens: int = 0,
        cache_miss_tokens: int = 0,
        output_tokens: int = 0,
        cost_usd: float = 0.0,
    ) -> int:
        with self.transaction():
            cur = self._conn.execute(
                """INSERT INTO events (time, type, actor, data, model, cache_hit_tokens,
                   cache_miss_tokens, output_tokens, cost_usd) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    _now(),
                    type,
                    actor,
                    json.dumps(data or {}, ensure_ascii=False, sort_keys=True),
                    model,
                    cache_hit_tokens,
                    cache_miss_tokens,
                    output_tokens,
                    cost_usd,
                ),
            )
            return cur.lastrowid

    def events(self, type: str | None = None, since_id: int = 0) -> list[dict[str, Any]]:
        sql, args = "SELECT * FROM events WHERE id > ?", [since_id]
        if type:
            sql += " AND type = ?"
            args.append(type)
        out = []
        for r in self._conn.execute(sql + " ORDER BY id", args):
            row = dict(r)
            row["data"] = json.loads(row["data"])
            out.append(row)
        return out

    def total_cost(self, since_id: int = 0) -> float:
        return self._conn.execute(
            "SELECT COALESCE(SUM(cost_usd), 0) FROM events WHERE id > ?", (since_id,)
        ).fetchone()[0]

    # ------------------------------------------------------------------- scratch

    def scratch_copy(self, path: str | os.PathLike) -> Canon:
        """A throwaway copy of this canon at ``path``, with no dump: what a trial
        simulation writes there never reaches the real canon (US-36)."""
        target = _connect(Path(path))
        self._conn.backup(target)
        return Canon(target, None)

    # ----------------------------------------------------------------- internals

    def _next_id(self, table: str, prefix: str) -> str:
        n = self._conn.execute(
            f"SELECT COALESCE(MAX(CAST(SUBSTR(id, ?) AS INTEGER)), 0) FROM {table} WHERE id LIKE ?",
            (len(prefix) + 1, prefix + "%"),
        ).fetchone()[0]
        return f"{prefix}{n + 1:04d}"

    def _write_dump(self) -> None:
        if self._dump_path:
            dump(self._conn, self._dump_path)


# ---------------------------------------------------------------------- dump/restore


def dump(conn: sqlite3.Connection, path: str | os.PathLike) -> None:
    """Write every row as one JSON line, in a stable order, so git diffs stay small."""
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"schema_version": SCHEMA_VERSION}) + "\n")
        for table in TABLES:
            f.writelines(
                json.dumps({"table": table, "row": dict(row)}, ensure_ascii=False, sort_keys=True)
                + "\n"
                for row in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")
            )
    os.replace(tmp, path)


def rebuild(dump_path: str | os.PathLike, db_path: str | os.PathLike) -> None:
    """Create ``db_path`` from a ``canon.jsonl`` dump."""
    db_path = Path(db_path)
    if db_path.exists():
        raise CanonError(f"{db_path} already exists; move it aside before rebuilding")
    with open(dump_path, encoding="utf-8") as f:
        lines = [json.loads(line) for line in f if line.strip()]
    if not lines or lines[0].get("schema_version") != SCHEMA_VERSION:
        raise CanonError(f"{dump_path} is not a schema-{SCHEMA_VERSION} canon dump")
    conn = _connect(db_path)
    try:
        conn.executescript(SCHEMA)
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        columns = {t: {c[1] for c in conn.execute(f"PRAGMA table_info({t})")} for t in TABLES}
        conn.execute("BEGIN")
        for entry in lines[1:]:
            table, row = entry["table"], entry["row"]
            if table not in TABLES:
                raise CanonError(f"unknown table {table!r} in dump")
            if not set(row) <= columns[table]:
                raise CanonError(f"unknown columns in {table}: {sorted(set(row) - columns[table])}")
            cols = ", ".join(row)
            marks = ", ".join("?" for _ in row)
            conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", list(row.values()))
        conn.execute("COMMIT")
    except BaseException:
        conn.close()
        db_path.unlink(missing_ok=True)
        raise
    conn.close()
