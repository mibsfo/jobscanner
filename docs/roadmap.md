# Roadmap: from personal tool to a tool anyone technical can run

JobScanner is **local-first**: it runs on your machine, scans on your schedule and keeps your data in your
database. That is the core idea, and the roadmap keeps it.

## Done

**0.2.0**
- SQLite by default, PostgreSQL optional; the same queries run on both
- Installable with `pipx install`; data in a per-user folder (`jobscanner where`), git checkout still works
- `jobscanner schedule`: launchd agent (macOS) or systemd timer (Linux) that catch up after sleep, plus an
  optional scheduler inside `jobscanner serve`
- Shared company catalog (`catalog/companies.json`), grown by pull requests and checked weekly by a GitHub Action
- pytest suite with saved fixtures for readers and discovery, CI on SQLite and Postgres, tagged releases with a changelog

**0.1.0**
- One CLI, no machine-specific paths; first-run wizard; company discovery; readers for Workday, Greenhouse,
  Lever, Ashby, SmartRecruiters, iCIMS, Avature and several large firms

## Next

- Publish to PyPI so `pipx install jobscanner` works without the git URL.
- Grow the catalog and its fixtures; record a fixture for each custom reader (KPMG, EY, IBM, McKinsey, BCG).

## Later

- **More job systems**: Workable, Jobvite, BambooHR, Recruitee, Teamtailor, Personio, Rippling, Oracle Recruiting Cloud.
- **Smarter matching**: fetch descriptions for salary, clearance and work-type extraction; optional AI scoring and
  one-line "why this fits" with your own API key.
- **Notifications**: Slack, Discord, ntfy and generic webhooks alongside email.
- **Pipeline tracking**: interview stages, contacts and reminders after Applied.
- **Optional hosted mode**: sign-in (email/password and Google), per-user data, Firestore storage, deploy to
  Firebase. Kept optional so local installs need none of it.

## Principles

- Local-first and private: nothing leaves your machine unless you deploy it.
- Polite scanning: one scan a day, delays between requests, honor sites that block automation.
- Readers are small and replaceable; the catalog is community-maintained.
