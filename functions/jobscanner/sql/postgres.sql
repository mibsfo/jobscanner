-- JobScanner schema (PostgreSQL 14+). Idempotent: safe to re-run.
-- Every job keeps relational columns for querying AND two JSON copies:
--   raw  = the posting exactly as the source ATS returned it
--   doc  = the normalized document the API serves (same shape a Firestore doc would have)

CREATE TABLE IF NOT EXISTS companies (
  id          SERIAL PRIMARY KEY,
  slug        TEXT NOT NULL UNIQUE,
  name        TEXT NOT NULL,
  category    TEXT NOT NULL DEFAULT 'boutique',          -- big | boutique | other
  ats_type    TEXT NOT NULL,                             -- workday | greenhouse | lever | ...
  config      JSONB NOT NULL DEFAULT '{}'::jsonb,        -- adapter params (host, tenant, slug, ...)
  board_url   TEXT,
  enabled     BOOLEAN NOT NULL DEFAULT TRUE,
  notes       TEXT,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS ignore_rules (
  id             SERIAL PRIMARY KEY,
  kind           TEXT NOT NULL CHECK (kind IN ('company','location','similar')),
  company_id     INT REFERENCES companies(id) ON DELETE CASCADE,
  pattern        TEXT,                                   -- location text or normalized title
  label          TEXT NOT NULL,                          -- what the UI shows
  source_job_id  BIGINT,
  active         BOOLEAN NOT NULL DEFAULT TRUE,
  created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS jobs (
  id                BIGSERIAL PRIMARY KEY,
  source_key        TEXT NOT NULL UNIQUE,                -- "<company slug>|<external id or url>"
  company_id        INT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
  external_id       TEXT,
  title             TEXT NOT NULL,
  title_norm        TEXT NOT NULL DEFAULT '',
  url               TEXT NOT NULL,
  location          TEXT NOT NULL DEFAULT '',
  work_type         TEXT NOT NULL DEFAULT 'unknown'
                    CHECK (work_type IN ('onsite','hybrid','remote','unknown')),
  posted_text       TEXT,
  score             INT NOT NULL DEFAULT 0,
  match             TEXT NOT NULL DEFAULT 'Low' CHECK (match IN ('High','Medium','Low')),
  reasons           JSONB NOT NULL DEFAULT '[]'::jsonb,
  status            TEXT NOT NULL DEFAULT 'to_review'
                    CHECK (status IN ('to_review','reviewed','applied',
                                      'ignore_similar','ignore_location','ignore_company')),
  status_changed_at TIMESTAMPTZ,
  suppressed_by     INT REFERENCES ignore_rules(id) ON DELETE SET NULL,  -- hidden by a learned rule
  notes             TEXT,
  active            BOOLEAN NOT NULL DEFAULT TRUE,       -- still listed on the firm's board
  first_seen_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
  last_seen_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
  raw               JSONB NOT NULL DEFAULT '{}'::jsonb,
  doc               JSONB NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS jobs_status_idx   ON jobs (status) WHERE suppressed_by IS NULL;
CREATE INDEX IF NOT EXISTS jobs_company_idx  ON jobs (company_id);
CREATE INDEX IF NOT EXISTS jobs_first_seen   ON jobs (first_seen_at DESC);

CREATE TABLE IF NOT EXISTS status_history (
  id          BIGSERIAL PRIMARY KEY,
  job_id      BIGINT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  from_status TEXT,
  to_status   TEXT NOT NULL,
  changed_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS settings (
  key         TEXT PRIMARY KEY,
  value       JSONB NOT NULL,
  updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS scan_runs (
  id           SERIAL PRIMARY KEY,
  started_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
  finished_at  TIMESTAMPTZ,
  state        TEXT NOT NULL DEFAULT 'running',         -- running | ok | partial | failed
  trigger      TEXT NOT NULL DEFAULT 'cron',            -- cron | manual
  totals       JSONB NOT NULL DEFAULT '{}'::jsonb,      -- {postings, matches, new}
  per_source   JSONB NOT NULL DEFAULT '[]'::jsonb,      -- [{company, postings, matches, error}]
  errors       JSONB NOT NULL DEFAULT '{}'::jsonb
);
