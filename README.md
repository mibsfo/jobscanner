# JobScanner

[![CI](https://github.com/mibsfo/jobscanner/actions/workflows/ci.yml/badge.svg)](https://github.com/mibsfo/jobscanner/actions/workflows/ci.yml)

**Your own daily job radar.** JobScanner checks the career sites of the companies you care about every
morning, scores each opening against the roles and places you want, and gives you a fast dashboard to
triage them. It reads each company's own job board, so new roles show up before they reach LinkedIn.

Runs on your machine. No accounts, no tracking, no third-party job site in the middle.

![Dashboard in light mode](docs/images/dashboard-light.png)

<sub>The roles in these screenshots, and the companies offering them, are made up.</sub>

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
  location or company, one at a time or many at once. Ignoring hides matching roles now and in every future scan, and can be undone.
- **Works on any screen.** Cards on desktop and phone, light by default with a dark mode.
- **Runs itself.** Two optional background services, each with its own switch in Settings: a daily crawler at the time
  you pick, and the website itself. They use launchd on macOS and systemd on Linux.
- **Shows its work.** Start a scan from the website and watch each company as it's checked.
- **Stays current.** A banner tells you about new releases; update and restart from Settings with one click.
- **Your data, portable.** SQLite out of the box; PostgreSQL if you want it. Each role is stored as columns and as JSON, ready to move to Firestore.

| | |
| --- | --- |
| ![Setup: location](docs/images/wizard-1-location.png) | ![Setup: roles](docs/images/wizard-2-roles.png) |
| ![Setup: companies](docs/images/wizard-3-companies.png) | ![Role detail](docs/images/role-detail.png) |
| ![Live scan window](docs/images/scan-window.png) | ![Status menu](docs/images/status-menu.png) |
| ![Settings: companies](docs/images/settings-companies.png) | ![Dark mode](docs/images/dashboard-dark.png) |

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
```

That's the last time you need the terminal for everyday use: the rest is on the [System page](#run-update-and-uninstall-from-the-website).

Prefer a git checkout (to hack on it, or to keep data next to the code)? `./jobscanner` creates its own
virtualenv and stores data in `./data`:

```bash
git clone https://github.com/mibsfo/jobscanner.git && cd jobscanner
./jobscanner setup && ./jobscanner serve
```

Want PostgreSQL instead of SQLite? See [docs/install.md](docs/install.md#postgresql-optional).

## Run, update and uninstall from the website

Open **Settings** and press the blue **System** button (http://localhost:8787/#/settings/system).

![Settings, System: updates, background services and uninstall](docs/images/settings-system.png)

The background and uninstall controls only work on the computer JobScanner runs on, not from your phone.

### Start

The very first start needs a terminal (`jobscanner serve`), because the website can't start itself. Then, under
**Run in the background**:

| Service | What the switch does | You can set |
| --- | --- | --- |
| **JobScanner server** | Starts the website when you log in and restarts it if it stops. Click the link to open it | Port (default 8787) |
| **Daily crawler** | Scans your companies once a day, even when the website isn't running | Time |

Change the time or port and press **Save**. Once the server is on, you can close the terminal window. Turning it off stops
the website; start it again with `jobscanner serve`. To scan right away, open **Scans** and press **Scan now**.

### Update

![An update is available, with an Update and restart button](docs/images/update-available.png)

1. JobScanner looks for a new release during the daily scan and shows a banner. To look now, press **Check for updates**.
2. Press **Update and restart**. The page reloads on the new version when it's ready. Your data and settings are kept.

Nothing is installed until you press the button. This works from version 0.5.0 on. From an older version, stop the server
and update by hand once:

| Installed with | Run |
| --- | --- |
| pipx | `pipx upgrade jobscanner && jobscanner setup && jobscanner serve` |
| git checkout | `git pull && ./jobscanner setup && ./jobscanner serve` |

### Uninstall

1. Under **Uninstall**, choose whether to turn on **Also delete my data**. Deleted data can't be recovered.
2. Type `uninstall` and press **Uninstall**. This removes both background services and stops JobScanner.
3. The page then shows one last command that deletes the program itself, such as `pipx uninstall jobscanner`.
   With a git checkout, your data is inside that folder by default, so copy `data/` elsewhere first if you want to keep it.

A PostgreSQL database is never deleted. More detail: [updating](docs/install.md#updating), [uninstall](docs/install.md#uninstall).

## Commands

Everything on the System page can also be done from a terminal. In a git checkout, use `./jobscanner`.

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
