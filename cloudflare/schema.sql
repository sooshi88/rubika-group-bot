-- D1 schema for the Rubika bot Worker.
-- The Worker also runs these statements itself on the first request of an
-- isolate, so a fresh database works with no manual step.
-- To apply it by hand: wrangler d1 execute rubika-bot --file=schema.sql --remote

CREATE TABLE IF NOT EXISTS groups (
    chat_id       TEXT PRIMARY KEY,
    title         TEXT NOT NULL DEFAULT '',
    anti_link     INTEGER NOT NULL DEFAULT 1,
    anti_forward  INTEGER NOT NULL DEFAULT 1,
    anti_spam     INTEGER NOT NULL DEFAULT 1,
    welcome       INTEGER NOT NULL DEFAULT 1,
    welcome_text  TEXT NOT NULL DEFAULT '',
    spam_max      INTEGER NOT NULL DEFAULT 6,
    spam_window   INTEGER NOT NULL DEFAULT 10,
    mute_minutes  INTEGER NOT NULL DEFAULT 10,
    warn_limit    INTEGER NOT NULL DEFAULT 3,
    warn_action   TEXT NOT NULL DEFAULT 'mute',
    locked        INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS admins (
    chat_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    PRIMARY KEY (chat_id, user_id)
);

CREATE TABLE IF NOT EXISTS muted (
    chat_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    until   INTEGER NOT NULL,
    PRIMARY KEY (chat_id, user_id)
);

CREATE TABLE IF NOT EXISTS banned (
    chat_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    PRIMARY KEY (chat_id, user_id)
);

CREATE TABLE IF NOT EXISTS warnings (
    chat_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    count   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (chat_id, user_id)
);

CREATE TABLE IF NOT EXISTS seen (
    chat_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    PRIMARY KEY (chat_id, user_id)
);

-- Anti-spam window. Times are wall-clock seconds, so they survive between
-- Worker isolates (memory does not).
CREATE TABLE IF NOT EXISTS flood (
    chat_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    ts      REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS flood_key ON flood (chat_id, user_id);

-- Small key/value store: the registered webhook URL.
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
