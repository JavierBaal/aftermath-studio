"""SQLite schema of canon.db.

In-world time is an integer ``day``: day 0 is the universe's starting point and each
universe maps days to its own calendar when it displays them. Real time (when
something was recorded) is an ISO 8601 UTC string.
"""

SCHEMA_VERSION = 1

# Order matters: it is the creation order, the dump order and the restore order.
TABLES = (
    "characters",
    "relationships",
    "facts",
    "knowledge",
    "threads",
    "arcs",
    "rounds",
    "episodes",
    "episode_facts",
    "disagreements",
    "events",
)

SCHEMA = """
CREATE TABLE characters (
    id           TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'active'
                 CHECK (status IN ('active', 'background', 'retired')),
    arrival_day  INTEGER NOT NULL DEFAULT 0,
    profile      TEXT NOT NULL
);

-- One open row (to_day IS NULL) per pair. A change closes it and opens a new one.
-- Pairs are stored sorted (a < b); direction, if any, goes in the description.
CREATE TABLE relationships (
    id        INTEGER PRIMARY KEY,
    a         TEXT NOT NULL REFERENCES characters(id),
    b         TEXT NOT NULL REFERENCES characters(id),
    type      TEXT NOT NULL,
    past      TEXT NOT NULL DEFAULT '',
    tension   TEXT NOT NULL DEFAULT '',
    from_day  INTEGER NOT NULL,
    to_day    INTEGER,
    CHECK (a < b),
    CHECK (to_day IS NULL OR to_day >= from_day)
);
CREATE UNIQUE INDEX relationships_open_pair ON relationships (a, b) WHERE to_day IS NULL;

CREATE TABLE facts (
    id          TEXT PRIMARY KEY,
    text        TEXT NOT NULL,
    day         INTEGER NOT NULL,
    origin      TEXT NOT NULL CHECK (origin IN ('simulation', 'episode', 'author', 'amendment')),
    source      TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'voided')),
    voided_by   TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);
CREATE INDEX facts_day ON facts (day);

CREATE TABLE knowledge (
    character  TEXT NOT NULL REFERENCES characters(id),
    fact       TEXT NOT NULL REFERENCES facts(id),
    since_day  INTEGER NOT NULL,
    how        TEXT NOT NULL,
    PRIMARY KEY (character, fact)
);
CREATE INDEX knowledge_fact ON knowledge (fact);

CREATE TABLE threads (
    id           TEXT PRIMARY KEY,
    description  TEXT NOT NULL,
    opened_in    TEXT NOT NULL DEFAULT '',
    opened_day   INTEGER NOT NULL,
    closed_in    TEXT NOT NULL DEFAULT '',
    closed_day   INTEGER,
    status       TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed', 'abandoned')),
    created_at   TEXT NOT NULL
);

CREATE TABLE arcs (
    id          TEXT PRIMARY KEY,
    start_day   INTEGER NOT NULL,
    end_day     INTEGER NOT NULL,
    status      TEXT NOT NULL DEFAULT 'planned'
                CHECK (status IN ('planned', 'running', 'done', 'discarded')),
    trial       INTEGER NOT NULL DEFAULT 0,
    summary     TEXT NOT NULL DEFAULT '',
    CHECK (end_day >= start_day)
);

CREATE TABLE rounds (
    id                 TEXT PRIMARY KEY,
    arc                TEXT NOT NULL REFERENCES arcs(id),
    start_day          INTEGER NOT NULL,
    end_day            INTEGER NOT NULL,
    active_characters  TEXT NOT NULL DEFAULT '[]',
    status             TEXT NOT NULL DEFAULT 'planned'
                       CHECK (status IN ('planned', 'running', 'done', 'failed')),
    CHECK (end_day >= start_day)
);

CREATE TABLE episodes (
    id               TEXT PRIMARY KEY,
    title            TEXT NOT NULL DEFAULT '',
    character        TEXT REFERENCES characters(id),
    status           TEXT NOT NULL DEFAULT 'idea'
                     CHECK (status IN ('idea', 'written', 'approved', 'produced', 'published')),
    planned_week     TEXT NOT NULL DEFAULT '',
    current_version  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE episode_facts (
    episode  TEXT NOT NULL REFERENCES episodes(id),
    fact     TEXT NOT NULL REFERENCES facts(id),
    PRIMARY KEY (episode, fact)
);

CREATE TABLE disagreements (
    id               INTEGER PRIMARY KEY,
    topic            TEXT NOT NULL,
    author_position  TEXT NOT NULL,
    claude_position  TEXT NOT NULL,
    resolution       TEXT NOT NULL DEFAULT '',
    resolved_how     TEXT CHECK (resolved_how IS NULL OR resolved_how IN
                     ('agreement', 'ab_versions', 'editorial_council', 'author_decision')),
    created_at       TEXT NOT NULL,
    resolved_at      TEXT
);

CREATE TABLE events (
    id                 INTEGER PRIMARY KEY,
    time               TEXT NOT NULL,
    type               TEXT NOT NULL,
    actor              TEXT NOT NULL DEFAULT '',
    data               TEXT NOT NULL DEFAULT '{}',
    model              TEXT NOT NULL DEFAULT '',
    cache_hit_tokens   INTEGER NOT NULL DEFAULT 0,
    cache_miss_tokens  INTEGER NOT NULL DEFAULT 0,
    output_tokens      INTEGER NOT NULL DEFAULT 0,
    cost_usd           REAL NOT NULL DEFAULT 0
);
CREATE INDEX events_type ON events (type);
"""
