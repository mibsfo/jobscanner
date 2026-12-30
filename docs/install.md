# Install

## Requirements

| | |
| --- | --- |
| Python | 3.10 or newer |
| OS | macOS or Linux. Windows works under WSL |
| Database | Nothing to install: SQLite is built in. PostgreSQL 14+ is optional |

## Option A: pipx (recommended)

```bash
brew install pipx        # or: python3 -m pip install --user pipx
pipx install git+https://github.com/mibsfo/jobscanner.git
jobscanner setup
jobscanner serve         # http://localhost:8787
```

For a specific release: `pipx install --force git+https://github.com/mibsfo/jobscanner.git@v0.5.0`.

## Option B: git checkout

```bash
git clone https://github.com/mibsfo/jobscanner.git
cd jobscanner
./jobscanner setup       # creates .venv (picks the newest python3.10+; override with PYTHON=...)
./jobscanner serve
```

`./jobscanner` is a small wrapper: it installs the project into `.venv` in editable mode and runs the same CLI.

## Where your data lives

| Install | Data folder |
| --- | --- |
| pipx on macOS | `~/Library/Application Support/JobScanner` |
| pipx on Linux | `~/.local/share/jobscanner` (or `$XDG_DATA_HOME/jobscanner`) |
| git checkout | `./data` |
| Any | `JOBSCANNER_HOME=/some/folder` overrides it |

The folder holds `jobscanner.db` (SQLite), `.env` (optional settings, mode 600) and `logs/`.
`jobscanner where` prints the paths. Back up by copying the folder.

## Finish setup in the browser

Open http://localhost:8787. The setup wizard asks for places, work arrangements, role types and companies,
saves them and starts the first scan. Re-run it anytime from Settings, **Run setup again**.

## Updating

From 0.5.0 on, open Settings > System and press **Update and restart**, or run `jobscanner update`. After each daily
scan JobScanner asks GitHub whether there is a newer release and shows a banner if so (turn this off on the same page).

From 0.4.0 or older, update by hand once. Your data and settings stay where they are:

| Installed with | Run, then restart `jobscanner serve` |
| --- | --- |
| git checkout | `git pull && ./jobscanner setup` |
| pipx | `pipx upgrade jobscanner && jobscanner setup` |

If `git pull` says the branches have diverged, your checkout predates December 29, 2026, when the project's history
was rewritten. As long as you have no changes of your own to keep, run this inside the checkout. It replaces the code
and leaves `data/` and `.env` alone:

```bash
git fetch origin && git reset --hard origin/main && ./jobscanner setup
```

The updater refuses to touch a git checkout with uncommitted changes or commits of its own.
To follow a fork's releases instead, set `JOBSCANNER_REPO=owner/name` in the data folder's `.env`.

## Run in the background (optional)

```bash
jobscanner service install                  # only this computer
jobscanner service install --host 0.0.0.0   # also your phone and other devices on your network
jobscanner service status
jobscanner service remove
```

This keeps the website running from login on and restarts it if it stops: a launchd agent
(`~/Library/LaunchAgents/io.github.jobscanner.server.plist`) on macOS, a systemd user service
(`jobscanner-server.service`) on Linux. Settings > System has the same switch, with the port (default 8787, or
`--port` above) and a link to the site. It keeps the address the server was started with. Logs go to `logs/server.log` in the data folder. It is separate from the daily scan below.

## Schedule the daily scan

Turn on **Daily crawler** in Settings > System and pick a time, or use the command line:

```bash
jobscanner schedule install              # daily at the time in Settings > Schedule (default 07:47)
jobscanner schedule install --time 06:30
jobscanner schedule status
jobscanner schedule remove
```

| OS | What gets installed | Missed runs |
| --- | --- | --- |
| macOS | launchd agent `~/Library/LaunchAgents/io.github.jobscanner.scan.plist` | Runs at wake if the Mac slept through the time |
| Linux | systemd user timer `jobscanner-scan.timer` | `Persistent=true` runs it after boot |
| Neither available | a crontab line | Skipped |

Scheduled scans skip themselves if a scan already succeeded in the last 20 hours (Settings > Schedule),
so catch-up runs never double up. Logs go to `logs/scan.log` in the data folder.

Alternatively turn on **Run scans from the web server** in Settings > Schedule: `jobscanner serve` then
scans at that time while it is running. Use one or the other.

Moving from the old cron line? Remove it with `crontab -l | grep -v jobscanner | crontab -`.

## PostgreSQL (optional)

Useful if you already run Postgres, want to query the data with other tools, or plan to move to the cloud.

```bash
pipx inject jobscanner "psycopg[binary]"     # pipx only; ./jobscanner does this for you
jobscanner setup --database-url postgresql://USER:PASS@localhost:5432/jobscanner
```

`setup --database-url` saves the URL to the data folder's `.env` and creates the tables.
To create the role and database too (git checkout):

| Situation | Command |
| --- | --- |
| Homebrew / Postgres.app | `scripts/create_postgres_db.sh` |
| Admin user is `postgres` with a password | `PGADMIN_URL=postgresql://postgres:PASSWORD@localhost:5432/postgres scripts/create_postgres_db.sh` |
| Postgres in Docker | `docker compose up -d db`, then the line above with password `postgres` |
| Different database name | `JOBSCANNER_DB=jobscanner_test scripts/create_postgres_db.sh` |

## Email digest (optional)

Copy the `SMTP_*`, `DIGEST_TO` and `DIGEST_FROM` lines from `.env.example` into the data folder's `.env`.
After each scan you get an email with one card per new role (company, title, match, location, work type,
pay when posted, and a View posting button), grouped by region and sorted High first, plus any sources that failed. It uses no
tables, so it reads well on a phone. Hidden roles are left out. On macOS you also get a notification.

```bash
jobscanner digest              # write a preview (digest-preview.html in the data folder) from To Review
jobscanner digest --send       # email yourself a test digest
```

Set `JOBSCANNER_URL` to add an Open JobScanner button.

## Running a second copy (testing)

Give it its own data folder and port:

```bash
JOBSCANNER_HOME=~/jobscanner-test jobscanner setup
JOBSCANNER_HOME=~/jobscanner-test jobscanner serve --port 8788
```

Don't install the schedule for a test copy unless you want two daily scans.

## Uninstall

```bash
jobscanner uninstall                 # remove the scheduled scan and background server; keep your data
jobscanner uninstall --delete-data   # also delete the data folder (asks you to type 'delete')
```

Or use Settings > System > Uninstall, on the computer JobScanner runs on.

`uninstall` removes whatever schedule is installed (launchd agent, systemd timer or crontab line), then
prints the last step for how you installed it:

| Installed with | Remove the program |
| --- | --- |
| pipx | `pipx uninstall jobscanner` |
| git checkout | `rm -rf /path/to/jobscanner` (this also deletes `./data`) |
| pip | `pip uninstall jobscanner` |

What is and isn't removed:

| Item | Removed by |
| --- | --- |
| Scheduled scan and background server | `jobscanner uninstall` |
| Data folder (SQLite database, `.env`, logs) | `--delete-data`, or delete the folder shown by `jobscanner where` |
| PostgreSQL database | Never automatic. `dropdb jobscanner && dropuser jobscanner` (the command prints the names) |
| A test copy | `JOBSCANNER_HOME=~/jobscanner-test jobscanner uninstall --delete-data` |
| Firebase deploy | `firebase hosting:disable` and `firebase functions:delete api` in the project folder |

`--delete-data` refuses to delete a folder that doesn't contain JobScanner files, your home folder or `/`.
Add `--yes` to skip the confirmation (for scripts).

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `jobscanner doctor` shows Database FIX | SQLite: check the data folder is writable. Postgres: start it; check `DATABASE_URL` |
| Website says the server isn't reachable | Is `jobscanner serve` still running? In the background: `jobscanner service status` and `logs/server.log` |
| A source fails on every scan | The site changed or blocks scripts. See Scans for the error; edit or pause the company in Settings |
| Find a company returns nothing | Paste the careers page URL instead of the name, or add the company by hand |
| Scheduled scan didn't run | `jobscanner schedule status`, then check `logs/scan.log` in the data folder |
