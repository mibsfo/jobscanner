# JobScanner

[![CI](https://github.com/mibsfo/jobscanner/actions/workflows/ci.yml/badge.svg)](https://github.com/mibsfo/jobscanner/actions/workflows/ci.yml)

**Your own daily job radar.** JobScanner checks the career sites of the companies you care about every
morning, scores each opening against the roles and places you want, and gives you a fast dashboard to
triage them. It reads each company's own job board, so new roles show up before they reach LinkedIn.

Runs on your machine. No accounts, no tracking, no third-party job site in the middle.

![Dashboard in light mode](docs/images/dashboard-light.png)

## Features

- **Reads company job boards directly.** Built-in readers for Workday, Greenhouse, Lever, Ashby, SmartRecruiters,
  iCIMS, Avature and Oracle Recruiting, plus custom readers for several large consulting firms.
- **Finds a company's job board for you.** Type a name or a careers page URL; JobScanner works out which
  hiring system the company uses and checks it can read it.
- **First-run setup wizard.** Pick your places, work arrangements, role types and companies in four steps.
- **Regions.** Group your locations into regions (say, DC area and Seattle–Tacoma), switch between them with one
  picker that remembers your last choice, and get the daily email split by region.
- **Salary floor.** Set a minimum in Settings; roles whose posted pay tops out more than 25% below it are hidden.
  Roles that don't state pay always stay. Pay is read from Greenhouse, Lever and Ashby, and from any posting text that has it.
- **Match quality you can see.** Each role is scored and labeled High, Medium or Low match, by color and text.
- **Triage that learns.** Mark roles To Review, Reviewed or Applied, or ignore them by similar title,
  location or company. Ignoring hides matching roles now and in every future scan, and can be undone.
- **Works on any screen.** Cards on desktop and phone, light by default with a dark mode.
- **Runs itself.** A daily scan via launchd (macOS) or a systemd timer (Linux) that catches up after sleep, or from the web server.
- **Stays current.** A banner tells you about new releases; update and restart from Settings with one click.
- **Your data, portable.** SQLite out of the box; PostgreSQL if you want it. Each role is stored as columns and as JSON, ready to move to Firestore.

| | |
| --- | --- |
| ![Setup: location](docs/images/wizard-1-location.png) | ![Setup: roles](docs/images/wizard-2-roles.png) |
| ![Setup: companies](docs/images/wizard-3-companies.png) | ![Role detail](docs/images/role-detail.png) |
| ![Dark mode](docs/images/dashboard-dark.png) | ![Status menu](docs/images/status-menu.png) |

<p align="center">
  <img src="docs/images/mobile-light.png" width="260" alt="Mobile, light">
  <img src="docs/images/mobile-dark.png" width="260" alt="Mobile, dark">
</p>

## Install

You need **Python 3.10+**. macOS and Linux are supported (Windows under WSL).

```bash
pipx install git+https://github.com/mibsfo/jobscanner.git
jobscanner setup             # creates the data folder and a SQLite database
jobscanner serve             # open http://localhost:8787 and follow the setup wizard
jobscanner schedule install  # scan every morning (launchd on macOS, systemd on Linux)
```

Prefer a git checkout (to hack on it, or to keep data next to the code)? `./jobscanner` creates its own
virtualenv and stores data in `./data`:

```bash
git clone https://github.com/mibsfo/jobscanner.git && cd jobscanner
./jobscanner setup && ./jobscanner serve
```

Want PostgreSQL instead of SQLite? See [docs/install.md](docs/install.md#postgresql-optional).

## Commands

| Command | What it does |
| --- | --- |
| `jobscanner setup` | Create the data folder and database (safe to re-run). `--database-url` to use Postgres |
| `jobscanner serve` | Website and API on port 8787 (`--port`, or `JOBSCANNER_PORT`) |
| `jobscanner scan` | Scan now. `--check` is a dry run; `--only NAME` scans one company |
| `jobscanner schedule [install\|remove\|status]` | Daily scan as a launchd agent or systemd timer (`--time 06:30`) |
| `jobscanner service [install\|remove\|status]` | Optional: keep the website running in the background from login on (`--host 0.0.0.0` for your phone) |
| `jobscanner update` | Install the latest release (`--check` only looks) |
| `jobscanner doctor` | Check the database, setup, companies, schedule and last scan |
| `jobscanner where` | Show where data, settings and logs live |
| `jobscanner catalog-check` | Check every company in the shared catalog can still be read |
| `jobscanner digest` | Preview the email digest, or `--send` a test |
| `jobscanner uninstall` | Remove the scheduled scan and background server; `--delete-data` also deletes your data ([details](docs/install.md#uninstall)) |

## Docs

| | |
| --- | --- |
| [Install](docs/install.md) | pipx or git, data folder, PostgreSQL, scheduling, email digest |
| [Architecture](docs/architecture.md) | How scanning, scoring, ignore rules and the data model work |
| [Adding companies](docs/adding-companies.md) | Auto-detection, supported job systems, writing a new reader |
| [API](docs/api.md) | REST endpoints |
| [Deploying](docs/deploy.md) | Firebase Hosting + Cloud Functions |
| [Contributing](CONTRIBUTING.md) | Catalog entries, readers, tests, releases |
| [Changelog](CHANGELOG.md) | What changed |
| [Roadmap](docs/roadmap.md) | Where this is going |
| [Design](docs/DESIGN.md) | Visual system |

## Be a good citizen

JobScanner makes a few dozen polite requests per company per day, about what a person browsing would.
Keep the delay in Settings, scan once a day, and respect each site's terms. Some sites block automated
access (Bain does today); those show up as failed sources and can be checked by hand.

## License

[MIT](LICENSE). Icons by [Phosphor](https://phosphoricons.com) (MIT).
