# Changelog

All notable changes. Format based on [Keep a Changelog](https://keepachangelog.com); versions follow
[Semantic Versioning](https://semver.org).

## [Unreleased]

### Added
- Pariveda Solutions in the company catalog (Ashby).
- Zillow (Workday) and Compass (Greenhouse) in the company catalog, in a new "Real estate technology" group.

### Fixed
- The firm filter above the lists is in alphabetical order. Before, it was grouped by firm size first.

## [0.7.0] - 2027-01-01

### Added
- Bulk actions in every list: tick cards one by one or use **Select all** / **Deselect all**, then pick Reviewed,
  Applied, Ignore Similar, Ignore Location or Ignore Company from the **Action** menu. One Undo reverses the whole batch.
- `POST /api/jobs/bulk` changes the status of many roles in one step.

### Changed
- Ignoring several roles of the same firm, place or title makes one ignore rule, and undoing that rule brings all of
  them back.

### Fixed
- A role hidden by a rule no longer stays in Ignored after you mark it Reviewed or Applied.
- The status menu opens on the first click again after you close it with Escape.

## [0.6.0] - 2026-12-30

### Added
- Settings > System has two background services, each with its own switch: the **daily crawler**, with the time it
  runs, and the **JobScanner server**, with its port and a link to open it. Changing the port moves the running
  server and takes the page along.

### Changed
- System is a button beside "Run setup again" instead of a tab.
- The update option is now called "Check for updates to the JobScanner server during the daily scan".
- Saving a new time under Settings > Schedule also moves the background crawler. Before, it kept its old time.
- `jobscanner schedule install` won't replace the daily scan of another data folder.

## [0.5.0] - 2026-12-30

### Added
- Oracle Recruiting Cloud reader (`oracle`), with job board detection and an optional `location_id` to keep one
  country, state or city.
- JPMorgan Chase in the company catalog (United States roles).
- Updates: the daily scan looks for a new release and a banner links to the new Settings > System page, which has
  **Check for updates** and **Update and restart**. `jobscanner update` does the same from a terminal. A git
  checkout goes back to the previous version if the new one doesn't start.
- Optional background server: Settings > System or `jobscanner service install` keeps the website running from
  login on (launchd on macOS, systemd on Linux).
- Uninstall from Settings > System, with the choice to keep or delete your data.
- A live window shows each source while a manual scan runs, and the scan arrows turn until it finishes.

### Changed
- `jobscanner uninstall` also removes the background server, and leaves schedules that belong to another data
  folder alone (uninstalling a test copy used to remove the real daily scan).

## [0.4.0] - 2026-12-29

### Security
- Secret guard (`scripts/git-hooks/secret_guard.py`): pre-commit and pre-push hooks, plus a CI job, that block
  `.env` files, keys, credential files, archives, large files, secrets in code and personal email addresses.
- `.gitignore` covers `*.tgz` and `.transfer/`.

### Added
- Regions: each location of interest can name a region (for example "DC area"); roles get the regions their
  location matches. A region picker on every list (plus Remote and Other locations) filters roles and the
  counts, and is remembered on the device. Existing roles are assigned regions automatically.
- The email digest is split into region sections (each region, roles in several regions, Remote, Other).
- Seattle–Tacoma consulting firms in the catalog: Oliver Wyman, West Monroe, Point B, Logic20/20, Keystone
  Strategy, Unify Consulting and Kalles Group (scanned), plus Slalom, Avanade, SEI, AIM Consulting, Plaster Group
  and Fresh Consulting (links to check by hand). Seattle–Tacoma location preset.
- Workday reader options: `search_keywords`, `search_prefix` and `title_regex`, for one brand on a shared
  parent-company site (Oliver Wyman on Marsh McLennan's).

### Fixed
- Phone menu shows all seven sections (adds Reviewed and Scans) with smaller labels; icons only on
  very narrow screens.
- Phone layout: the filters under the search box wrap onto two rows (match + firm, work type + sort)
  instead of scrolling sideways; work-type chips drop their icons on phones to fit.
- "1 high matches" now reads "1 high match".

## [0.3.2] - 2026-12-25

### Added
- ManTech in the company catalog (Avature).
- Favicon matching the app's briefcase mark (SVG, ICO, PNG and Apple touch icon).
- Avature reader: pages through results with `jobOffset` (some sites show only 6 per page), reads
  `Location:`, `Posted Date:` and `Remote Type:` from result cards, drops tracking parameters from job links,
  and accepts per-company `search_keywords` and `max_pages` in the company config.

## [0.3.1] - 2026-12-25

### Changed
- The email digest is now a mobile-friendly HTML email: one card per new role (company, title, match pill,
  location, work type, pay, View posting button), High matches first, a summary header and a failed-sources card.
  No tables; inline styles only. Plain-text version included.

### Added
- `jobscanner digest` writes a preview of the digest from your To Review list; `--send` emails a test.

## [0.3.0] - 2026-12-09

### Added
- Minimum salary filter (Settings > Salary). Roles that don't state pay are always kept; a To Review role is
  hidden (moved to Ignored) when the top of its posted range is more than 25% (configurable) below the minimum.
  Applies instantly and skips low-paying roles in new-role alerts. Reviewed and Applied roles are never hidden.
- Pay extraction: Lever `salaryRange`, Ashby compensation (`includeCompensation=true`), Greenhouse job descriptions
  (`content=true`, text dropped after reading) and any `$` figures in other sources' data. Shown on cards and in details.
- Database columns `salary_min`, `salary_max`, `salary_text`, added automatically on upgrade.

### Fixed
- Links to job postings and boards no longer send a referrer (`Referrer-Policy: no-referrer` on every page and
  API response, a `no-referrer` meta tag, and `rel="noopener noreferrer"` on every outbound link). Some sites,
  such as BCG's CloudFront, blocked visits arriving from a localhost page. Email digest links are marked
  `noreferrer` too.

## [0.2.1] - 2026-12-07

### Added
- `jobscanner uninstall`: removes any installed schedule (launchd, systemd or cron), optionally deletes the data
  folder (`--delete-data`, with confirmation and safety checks), and prints how to remove the program and any
  PostgreSQL database. Documented in docs/install.md.

## [0.2.0] - 2026-12-07

### Added
- SQLite storage by default (`<data folder>/jobscanner.db`); PostgreSQL still supported via `DATABASE_URL`
  or `jobscanner setup --database-url`.
- Python packaging: `pipx install git+https://github.com/mibsfo/jobscanner.git` gives a `jobscanner` command
  with the website bundled. Data lives in a per-user folder (`JOBSCANNER_HOME` to override).
- `jobscanner schedule install|remove|status`: daily scan as a launchd agent (macOS) or systemd user timer
  (Linux), with a cron fallback. Scheduled scans skip if one succeeded recently, so catch-up runs don't double up.
- Optional scheduler inside `jobscanner serve`, and a Schedule tab in Settings.
- Shared company catalog in `functions/jobscanner/catalog/companies.json`; `jobscanner catalog-check`
  (an empty Greenhouse/Lever/Ashby/SmartRecruiters board is a warning, not a failure). Bain is listed as
  link-only because its site blocks automated access.
- GitHub Actions: CI (ruff, pytest on Python 3.10–3.12, SQLite and Postgres, wheel smoke test), weekly
  catalog check that opens an issue for broken entries, and tagged releases built from this changelog.
- Test suite with saved fixtures for the job-board readers, discovery, scoring, storage, API and scheduler.
- `jobscanner where` and a version in `/api/health`.

### Changed
- The CLI is now Python (`jobscanner.cli`); `./jobscanner` in a git checkout is a thin wrapper that keeps
  data in `./data`.
- `jobscanner cron` is replaced by `jobscanner schedule`.
- Website files moved into the package (`functions/jobscanner/web`); schemas into `functions/jobscanner/sql`.
- `scripts/setup_db.sh` is now `scripts/create_postgres_db.sh` and only needed for Postgres.

### Removed
- `scripts/bootstrap.sh`, `requirements-local.txt`, top-level `web/` and `db/`.

## [0.1.0] - 2026-12-07

First public version: setup wizard, company discovery, readers for Workday, Greenhouse, Lever, Ashby,
SmartRecruiters, iCIMS, Avature and several large consulting firms, scoring with match labels, ignore rules,
responsive dashboard with light and dark modes, PostgreSQL storage, Firebase deploy configuration.

[Unreleased]: https://github.com/mibsfo/jobscanner/compare/v0.4.0...HEAD
[0.4.0]: https://github.com/mibsfo/jobscanner/compare/v0.3.2...v0.4.0
[0.3.2]: https://github.com/mibsfo/jobscanner/compare/v0.3.1...v0.3.2
[0.3.1]: https://github.com/mibsfo/jobscanner/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/mibsfo/jobscanner/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/mibsfo/jobscanner/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/mibsfo/jobscanner/releases/tag/v0.2.0
[0.1.0]: https://github.com/mibsfo/jobscanner/commits/main
