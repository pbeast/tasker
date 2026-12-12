CREATE TABLE agent_sessions (
    harness TEXT NOT NULL,
    session_id TEXT NOT NULL,
    item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    applied_name TEXT,
    terminal_sent_name TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (harness, session_id)
);
