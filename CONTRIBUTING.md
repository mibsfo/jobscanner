# Contributing

Thanks for helping. The most useful contributions are **catalog entries** and **readers** for job systems.

## Set up

```bash
git clone https://github.com/mibsfo/jobscanner.git && cd jobscanner
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q && .venv/bin/ruff check .
```

`./jobscanner serve` runs the site with data in `./data`. To run the tests against Postgres too:
`TEST_DATABASE_URL=postgresql://USER:PASS@localhost:5432/jobscanner_test pytest -q` (the test schema is reset).

## Add a company to the catalog

1. Find its job board: `jobscanner serve`, Settings, Companies, **Add company**, **Detect job board**.
2. Add an entry to the right group in `functions/jobscanner/catalog/companies.json`.
3. `jobscanner catalog-check --only "Name"` must print `OK` with a posting count.
4. `pytest tests/test_catalog.py`, then open a pull request.

The weekly **Catalog check** workflow re-runs every entry and opens an issue when one breaks.

## Add or fix a reader

Readers live in `functions/jobscanner/adapters.py` (see [docs/adding-companies.md](docs/adding-companies.md)).

1. Save a real, trimmed response from the job board in `tests/fixtures/` (a few postings is plenty; remove
   long descriptions and anything personal).
2. Add a test in `tests/test_adapters.py` using the `fake_http` fixture, which serves fixtures by URL substring.
3. Write the reader, register it in `ADAPTERS`, and add a fingerprint to `SIGNATURES` in `discovery.py`.

## Secret guard

`scripts/git-hooks/secret_guard.py` blocks commits and pushes containing `.env` files, keys, credential files,
archives, files over 5 MB, secrets in code (tokens, passwords in connection URLs, `*_PASS=` values) and personal
email addresses. CI runs it on every push. Install it for all your repos:

```bash
mkdir -p ~/.config/git/hooks
cp scripts/git-hooks/{secret_guard.py,pre-commit,pre-push} ~/.config/git/hooks/
chmod +x ~/.config/git/hooks/*
git config --global core.hooksPath ~/.config/git/hooks
```

There is no override. If it flags a placeholder, use an obvious one (`CHANGE_ME`, `user:pass`, `<token>`).

## Style

- Python 3.10+, `ruff check .` clean, no new runtime dependencies without a good reason.
- SQL goes in `repo.py` only, with `?` placeholders so it runs on SQLite and Postgres.
- Be polite to job sites: one request at a time, keep the delay, no scraping behind logins.
- Never commit secrets or personal email addresses; keep them in the data folder's `.env`.

## Releases (maintainers)

1. Installed copies offer a release to their users as soon as it is published, so `main` must be ready.
   Move the `[Unreleased]` notes in `CHANGELOG.md` under a new version heading and bump
   `functions/jobscanner/__init__.py`.
2. Commit, then `git tag vX.Y.Z && git push --tags`. The Release workflow tests, builds and publishes
   the GitHub release with that changelog section.
