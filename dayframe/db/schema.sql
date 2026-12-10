-- DAYFRAME schema v1
CREATE TABLE IF NOT EXISTS tasks (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    title               TEXT NOT NULL,
    description         TEXT DEFAULT '',
    category            TEXT DEFAULT 'Other',
    priority            TEXT DEFAULT 'Medium' CHECK (priority IN ('Critical','High','Medium','Low')),
    status              TEXT DEFAULT 'Pending' CHECK (status IN ('Pending','In progress','Completed','Cancelled')),
    source              TEXT DEFAULT 'Typed instruction',
    original_text       TEXT DEFAULT '',
    deadline            TEXT,            -- ISO date, only when explicitly given by the user
    planned_date        TEXT,            -- ISO date, suggested execution date
    planned_locked      INTEGER DEFAULT 0, -- 1 = user explicitly requested this date
    estimated_minutes   INTEGER DEFAULT 30,
    dependencies        TEXT DEFAULT '[]', -- JSON list of task ids
    notes               TEXT DEFAULT '',
    is_recurring        INTEGER DEFAULT 0,
    recurrence_rule     TEXT DEFAULT '',
    delegable           INTEGER DEFAULT 0,
    needs_followup      INTEGER DEFAULT 0,
    needs_clarification INTEGER DEFAULT 0,
    clarification_note  TEXT DEFAULT '',
    group_key           TEXT DEFAULT '',
    schedule_flag       TEXT DEFAULT '',
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL,
    completed_at        TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
CREATE INDEX IF NOT EXISTS idx_tasks_planned ON tasks(planned_date);

CREATE TABLE IF NOT EXISTS audit_log (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id   INTEGER,
    action    TEXT NOT NULL,     -- created / updated / completed / rescheduled / deleted / reopened
    changes   TEXT DEFAULT '{}', -- JSON {field: [old, new]}
    actor     TEXT DEFAULT 'user', -- user / ai / scheduler
    batch_id  TEXT DEFAULT '',
    at        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_task ON audit_log(task_id);

-- Reminders, ideas and context the AI did not turn into tasks. Never silently discarded.
CREATE TABLE IF NOT EXISTS inbox_items (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    kind       TEXT NOT NULL,
    text       TEXT NOT NULL,
    source     TEXT DEFAULT '',
    batch_id   TEXT DEFAULT '',
    archived   INTEGER DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS plan_runs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id      TEXT DEFAULT '',
    horizon_start TEXT,
    horizon_end   TEXT,
    summary       TEXT DEFAULT '{}',
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);
