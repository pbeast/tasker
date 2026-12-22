CREATE TABLE memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    body TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'fact'
        CHECK (kind IN ('instruction', 'fact', 'procedure', 'exception', 'decision', 'reference', 'status')),
    priority TEXT CHECK (priority IN ('Critical', 'High', 'Medium', 'Low')),
    item_id INTEGER REFERENCES items (id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX memories_project ON memories (project_id);

CREATE VIRTUAL TABLE memories_fts USING fts5 (title, body, content = 'memories', content_rowid = 'id');

CREATE TRIGGER memories_fts_insert AFTER INSERT ON memories
BEGIN
    INSERT INTO memories_fts (rowid, title, body) VALUES (NEW.id, NEW.title, NEW.body);
END;

CREATE TRIGGER memories_fts_delete AFTER DELETE ON memories
BEGIN
    INSERT INTO memories_fts (memories_fts, rowid, title, body) VALUES ('delete', OLD.id, OLD.title, OLD.body);
END;

CREATE TRIGGER memories_fts_update AFTER UPDATE OF title, body ON memories
BEGIN
    INSERT INTO memories_fts (memories_fts, rowid, title, body) VALUES ('delete', OLD.id, OLD.title, OLD.body);
    INSERT INTO memories_fts (rowid, title, body) VALUES (NEW.id, NEW.title, NEW.body);
END;
