CREATE TABLE projects (
    id INTEGER PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'paused', 'archived')),
    created_from_item INTEGER REFERENCES items (id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE repositories (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects (id),
    canonical_remote TEXT UNIQUE,
    root_commit TEXT,
    label TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX repositories_project ON repositories (project_id);
CREATE INDEX repositories_root_commit ON repositories (root_commit);

CREATE TABLE repo_aliases (
    remote TEXT PRIMARY KEY,
    repository_id INTEGER NOT NULL REFERENCES repositories (id) ON DELETE CASCADE
);

CREATE TABLE repo_paths (
    path TEXT PRIMARY KEY,
    repository_id INTEGER NOT NULL REFERENCES repositories (id) ON DELETE CASCADE,
    last_seen TEXT NOT NULL
);

CREATE TABLE workspaces (
    path TEXT PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
    created_at TEXT NOT NULL
);

CREATE TABLE items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL CHECK (kind IN ('task', 'idea')),
    project_id INTEGER REFERENCES projects (id),
    repository_id INTEGER REFERENCES repositories (id),
    status TEXT NOT NULL,
    type TEXT NOT NULL DEFAULT 'feature' CHECK (type IN ('bug', 'feature', 'improvement', 'chore')),
    severity TEXT CHECK (severity IN ('Critical', 'High', 'Medium', 'Low')),
    priority TEXT NOT NULL DEFAULT 'Medium' CHECK (priority IN ('High', 'Medium', 'Low')),
    group_name TEXT,
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    body TEXT NOT NULL DEFAULT '',
    summary TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    closed_at TEXT,
    CHECK (
        (kind = 'task' AND status IN ('backlog', 'current', 'done', 'cancelled'))
        OR (kind = 'idea' AND status IN ('open', 'promoted', 'cancelled'))
    ),
    CHECK (severity IS NULL OR type = 'bug'),
    CHECK (kind = 'idea' OR project_id IS NOT NULL),
    CHECK (project_id IS NOT NULL OR repository_id IS NULL)
);

CREATE INDEX items_project_status ON items (project_id, status);
CREATE INDEX items_kind_status ON items (kind, status);

CREATE TRIGGER items_repository_in_project_insert
BEFORE INSERT ON items
WHEN NEW.repository_id IS NOT NULL
    AND NOT EXISTS (SELECT 1 FROM repositories WHERE id = NEW.repository_id AND project_id IS NEW.project_id)
BEGIN
    SELECT RAISE(ABORT, 'repository does not belong to the item''s project');
END;

CREATE TRIGGER items_repository_in_project_update
BEFORE UPDATE OF repository_id, project_id ON items
WHEN NEW.repository_id IS NOT NULL
    AND NOT EXISTS (SELECT 1 FROM repositories WHERE id = NEW.repository_id AND project_id IS NEW.project_id)
BEGIN
    SELECT RAISE(ABORT, 'repository does not belong to the item''s project');
END;

CREATE TRIGGER repositories_project_change
BEFORE UPDATE OF project_id ON repositories
WHEN EXISTS (SELECT 1 FROM items WHERE repository_id = OLD.id AND project_id IS NOT NEW.project_id)
BEGIN
    SELECT RAISE(ABORT, 'items of another project reference this repository');
END;

CREATE TABLE links (
    id INTEGER PRIMARY KEY,
    item_id INTEGER NOT NULL REFERENCES items (id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('issue', 'pr', 'branch', 'plan', 'url', 'discovered-from')),
    repo TEXT,
    number INTEGER,
    ref TEXT,
    target_item_id INTEGER REFERENCES items (id),
    state TEXT,
    state_fetched_at TEXT,
    created_at TEXT NOT NULL,
    CHECK (kind NOT IN ('issue', 'pr') OR (repo IS NOT NULL AND number IS NOT NULL)),
    CHECK (kind NOT IN ('branch', 'plan', 'url') OR ref IS NOT NULL),
    CHECK (kind <> 'discovered-from' OR target_item_id IS NOT NULL)
);

CREATE UNIQUE INDEX links_unique_github ON links (item_id, kind, repo, number) WHERE kind IN ('issue', 'pr');
CREATE UNIQUE INDEX links_unique_ref ON links (item_id, kind, ref) WHERE kind IN ('branch', 'plan', 'url');
CREATE UNIQUE INDEX links_unique_item ON links (item_id, target_item_id) WHERE kind = 'discovered-from';
CREATE INDEX links_github ON links (kind, repo, number);
CREATE INDEX links_target ON links (target_item_id);

CREATE TABLE events (
    id INTEGER PRIMARY KEY,
    item_id INTEGER NOT NULL REFERENCES items (id) ON DELETE CASCADE,
    at TEXT NOT NULL,
    action TEXT NOT NULL,
    data TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(data))
);

CREATE INDEX events_item ON events (item_id);

CREATE VIRTUAL TABLE items_fts USING fts5 (title, body, summary, content = 'items', content_rowid = 'id');

CREATE TRIGGER items_fts_insert AFTER INSERT ON items
BEGIN
    INSERT INTO items_fts (rowid, title, body, summary)
    VALUES (NEW.id, NEW.title, NEW.body, coalesce(NEW.summary, ''));
END;

CREATE TRIGGER items_fts_delete AFTER DELETE ON items
BEGIN
    INSERT INTO items_fts (items_fts, rowid, title, body, summary)
    VALUES ('delete', OLD.id, OLD.title, OLD.body, coalesce(OLD.summary, ''));
END;

CREATE TRIGGER items_fts_update AFTER UPDATE OF title, body, summary ON items
BEGIN
    INSERT INTO items_fts (items_fts, rowid, title, body, summary)
    VALUES ('delete', OLD.id, OLD.title, OLD.body, coalesce(OLD.summary, ''));
    INSERT INTO items_fts (rowid, title, body, summary)
    VALUES (NEW.id, NEW.title, NEW.body, coalesce(NEW.summary, ''));
END;
