-- JobScanner schema for SQLite (default backend). Idempotent: safe to re-run.
-- JSON columns are TEXT holding JSON; booleans are 0/1; timestamps are ISO-8601 UTC strings.

CREATE TABLE IF NOT EXISTS companies (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  slug        TEXT NOT NULL UNIQUE,
  name        TEXT NOT NULL,
  category    TEXT NOT NULL DEFAULT 'boutique',
  ats_type    TEXT NOT NULL,
  config      TEXT NOT NULL DEFAULT '{}',
  board_url   TEXT,
  enabled     INTEGER NOT NULL DEFAULT 1,
  notes       TEXT,
  created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  updated_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE IF NOT EXISTS ignore_rules (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  kind           TEXT NOT NULL CHECK (kind IN ('company','location','similar')),
  company_id     INTEGER REFERENCES companies(id) ON DELETE CASCADE,
  pattern        TEXT,
  label          TEXT NOT NULL,
  source_job_id  INTEGER,
  active         INTEGER NOT NULL DEFAULT 1,
  created_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE IF NOT EXISTS jobs (
  id                INTEGER PRIMARY KEY AUTOINCREMENT,
  source_key        TEXT NOT NULL UNIQUE,
  company_id        INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  external_id       TEXT,
  title             TEXT NOT NULL,
  title_norm        TEXT NOT NULL DEFAULT '',
  url               TEXT NOT NULL,
  location          TEXT NOT NULL DEFAULT '',
  work_type         TEXT NOT NULL DEFAULT 'unknown' CHECK (work_type IN ('onsite','hybrid','remote','unknown')),
  posted_text       TEXT,
  score             INTEGER NOT NULL DEFAULT 0,
  match             TEXT NOT NULL DEFAULT 'Low' CHECK (match IN ('High','Medium','Low')),
  reasons           TEXT NOT NULL DEFAULT '[]',
  status            TEXT NOT NULL DEFAULT 'to_review'
                    CHECK (status IN ('to_review','reviewed','applied','ignore_similar','ignore_location','ignore_company')),
  status_changed_at TEXT,
  suppressed_by     INTEGER REFERENCES ignore_rules(id) ON DELETE SET NULL,
  notes             TEXT,
  active            INTEGER NOT NULL DEFAULT 1,
  first_seen_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  last_seen_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  raw               TEXT NOT NULL DEFAULT '{}',
  doc               TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS jobs_status_idx  ON jobs (status, suppressed_by);
CREATE INDEX IF NOT EXISTS jobs_company_idx ON jobs (company_id);
CREATE INDEX IF NOT EXISTS jobs_first_seen  ON jobs (first_seen_at);

CREATE TABLE IF NOT EXISTS status_history (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id      INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  from_status TEXT,
  to_status   TEXT NOT NULL,
  changed_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE IF NOT EXISTS settings (
  key         TEXT PRIMARY KEY,
  value       TEXT NOT NULL,
  updated_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE IF NOT EXISTS scan_runs (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  started_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
  finished_at  TEXT,
  state        TEXT NOT NULL DEFAULT 'running',
  trigger      TEXT NOT NULL DEFAULT 'cron',
  totals       TEXT NOT NULL DEFAULT '{}',
  per_source   TEXT NOT NULL DEFAULT '[]',
  errors       TEXT NOT NULL DEFAULT '{}'
);
