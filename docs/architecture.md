# Architecture

```
pyproject.toml                 Package metadata; `jobscanner` console command
jobscanner                     Git-checkout wrapper: makes .venv, runs the CLI with data in ./data
functions/                     All Python. Also the Firebase Functions source folder
  main.py                      Cloud Functions entry: wraps the Flask app
  jobscanner/
    cli.py                     setup, serve, scan, schedule, service, update, doctor, where, catalog-check, import-v0
    config.py                  Data folder (JOBSCANNER_HOME), .env loading, DATABASE_URL default
    db.py                      Thin SQLite/Postgres layer: `?` placeholders, JSON/bool columns, migrations
    sql/sqlite.sql, postgres.sql  Schemas (idempotent)
    repo.py                    All queries (portable SQL; swap for Firestore later)
    adapters.py                One reader per job system (Workday, Greenhouse, ...)
    discovery.py               Finds a company's job board and which reader fits
    scoring.py                 Title/location scoring, work-type detection, title similarity
    digest.py                  The email digest (card layout) and SMTP sending
    salary.py                  Salary parsing (text and structured) and the minimum-salary filter
    scanner.py                 A scan run: fetch, score, upsert, apply ignore rules, notify
    scheduler.py               launchd / systemd / cron units, and the in-process scheduler
    catalog/companies.json     Shared company catalog (grown by pull requests)
    catalog_check.py           Runs every catalog entry once (weekly GitHub Action)
    api.py                     Flask REST API, also serves web/ locally
    presets.py, defaults.py    Wizard choices; settings for a fresh install
    doctor.py, legacy.py       Health check; import from the original version
    uninstall.py               Removes the schedule, background server and (optionally) the data folder
    updates.py                 Finds releases on GitHub and installs them (git fast-forward or pip)
    service.py, runtime.py     Optional background server; restarting and stopping the running one
    system_api.py              Endpoints for the above, with stricter access checks
    web/                       Static site (no build step), bundled in the package
tests/                         pytest, with saved job-board responses in tests/fixtures
.github/workflows/             CI, weekly catalog check, tagged releases
scripts/create_postgres_db.sh  Optional: create a Postgres role + database
```

## Database layer

SQLite is the default (`<data folder>/jobscanner.db`, WAL mode). Set `DATABASE_URL=postgresql://...` to use
Postgres instead. `db.py` keeps the two interchangeable: queries are written once with `?` placeholders,
JSON columns are stored as JSON text (SQLite) or `jsonb` (Postgres) and always come back as Python objects,
timestamps are ISO-8601 UTC strings set by Python. `jobscanner setup` (and every start) applies the schema
for the active dialect. Tests run against both (`TEST_DATABASE_URL` selects Postgres).

## Scheduling

`jobscanner schedule install` writes a launchd agent (macOS), a systemd user timer (Linux) or, as a
fallback, a crontab line, each running `jobscanner scan --scheduled`. A scheduled scan exits early if one
succeeded within `schedule.min_hours_between` hours, so launchd's run-at-wake and systemd's `Persistent=`
catch-ups never double up. With `schedule.builtin` on, `jobscanner serve` checks once a minute and runs the
scan itself when it's due.

## Flow

1. **Setup wizard** (first visit) writes `scoring`, `locations` and `work_types` settings and the chosen companies.
2. **Scan** (`jobscanner scan`, the schedule or the Scans page) runs each enabled company's reader with the search keywords.
3. **Scoring**: a title is kept only if it matches a level term (seniority) and a field term (domain) and no skip
   term. Bonus rules, places of interest and work type add points. Score >= High threshold is a High match,
   >= Medium threshold Medium, otherwise Low; below the minimum it's dropped.
4. **Pay**: readers pull salary where the source has it (Lever `salaryRange`, Ashby compensation, the Greenhouse
   description; otherwise any `$` figure in the posting data). Amounts are annual USD (hourly x 2080) in
   `jobs.salary_min/max/text`. With a minimum set (Settings > Salary), To Review roles whose top of range is below
   `minimum x (1 - tolerance%)` are hidden at query time, so changing the setting applies instantly, and they're
   left out of new-role alerts. Roles with no stated pay are never hidden.
5. **Store**: roles are upserted by `source_key` (`company|job id`). New roles that match an ignore rule are stored
   hidden. Roles that disappear from a board are flagged `active = false`.
6. **Triage** in the website; every status change is recorded in `status_history`.

## Data model

| Table | Purpose |
| --- | --- |
| `companies` | `ats_type` picks the reader; `config` (JSON) holds its parameters |
| `jobs` | Relational columns for filtering, plus `raw` (posting as the source returned it) and `doc` (normalized JSON the API serves) |
| `ignore_rules` | Rules created by the Ignore statuses |
| `status_history` | Every status change |
| `settings` | `scoring`, `locations`, `work_types`, `salary`, `schedule`, `onboarding` as JSON |
| `scan_runs` | Per-run totals, per-source counts and errors |

`jobs.doc` is exactly what the API returns, so a Firestore version only needs a new `repo.py`.

## Ignore statuses

| Status | Rule | Now | Future scans |
| --- | --- | --- | --- |
| Ignore Similar | normalized title | hides To Review roles at any company with a near-identical title | similar new roles stored hidden |
| Ignore Location | the role's location text | hides To Review roles whose location contains it | same |
| Ignore Company | the company | hides its To Review roles | company paused |

Setting the role back to another status, or removing the rule in Settings, undoes it. Reviewed and Applied
roles are never touched by rules.

## Company discovery

`discovery.py` takes a name and/or URL:
- **URL**: fetch it, follow up to a few "careers / jobs / join us" links, and look for job-system fingerprints
  (Greenhouse embeds, `*.myworkdayjobs.com`, `jobs.lever.co`, `jobs.ashbyhq.com`, SmartRecruiters, iCIMS, Avature).
- **Name only**: try likely slugs against the public Greenhouse, Lever, Ashby and SmartRecruiters APIs.
- Every candidate is verified by running its reader once; the wizard shows the open-role count and sample titles.
- Recognized systems without a reader yet (Workable, Jobvite, BambooHR, Taleo, UKG, Paylocity) are offered as
  link-only companies.

## Work type

Read from location and title text and from remote/hybrid flags where the source has them. Many postings don't
say, so "Not stated" is common; it's kept by default.
