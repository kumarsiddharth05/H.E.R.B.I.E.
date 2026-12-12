PRAGMA application_id = 0x48455243;
PRAGMA user_version = 1;
CREATE TABLE conversations (
    id TEXT PRIMARY KEY NOT NULL,
    created_at TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision >= 0)
);
CREATE TABLE messages (
    id TEXT PRIMARY KEY NOT NULL,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    position INTEGER NOT NULL CHECK (position > 0),
    role TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    effective_query TEXT,
    continuity TEXT,
    status TEXT,
    UNIQUE (conversation_id, position),
    CHECK (
        (role = 'user' AND position % 2 = 1 AND status IS NULL)
        OR (role = 'assistant' AND position % 2 = 0 AND status IS NOT NULL
            AND effective_query IS NULL AND continuity IS NULL)
    )
);
