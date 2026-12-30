"""Default settings for a fresh install. The first-run wizard replaces most of these."""

SCORING = {
    "min_score": 4,
    "thresholds": {"high": 7, "medium": 5},      # score >= high -> High, >= medium -> Medium, else Low
    "max_pages": 3,
    "request_delay": 0.6,
    "keywords": [],                               # search terms sent to company job search APIs
    "seniority": [],                              # a title must match one of these ...
    "domain": [],                                 # ... and one of these (regex, case-insensitive)
    "exclude": [],                                # ... and none of these
    "bonus": [],                                  # [{pattern, points, label}]
    "roles": [],                                  # role preset ids chosen in the wizard
}

# Locations of interest: a match adds `bonus` points. `pattern` is a case-insensitive regex.
LOCATIONS = {
    "items": [],
    "require_match": False,   # True = drop roles whose location matches none of the items (remote roles still pass)
}

# Which work arrangements to keep, and their bonus points.
WORK_TYPES = {
    "onsite": {"enabled": True, "bonus": 0},
    "hybrid": {"enabled": True, "bonus": 1},
    "remote": {"enabled": True, "bonus": 2},
    "unknown": {"enabled": True, "bonus": 0},
}

ONBOARDING = {"completed": False}

# Daily scan. `builtin` = run it from `jobscanner serve`; otherwise use `jobscanner schedule install`
# (launchd on macOS, systemd on Linux, cron elsewhere). Scheduled runs are skipped if a scan already
# succeeded within `min_hours_between` hours, so two schedulers never double up.
SCHEDULE = {"time": "07:47", "builtin": False, "min_hours_between": 20}

# Minimum salary (annual USD; 0 = off). Roles that don't state pay are always kept. A role is hidden when the
# top of its posted range is more than `tolerance_pct` percent below `minimum`.
SALARY = {"minimum": 0, "tolerance_pct": 25}

# Look for a new JobScanner release after each full scan (one request to GitHub; nothing is installed by itself).
UPDATES = {"auto_check": True}

# Port of the background server. None = the one it was installed with (JOBSCANNER_PORT or 8787).
SERVER = {"port": None}

SETTINGS = {"scoring": SCORING, "locations": LOCATIONS, "work_types": WORK_TYPES, "onboarding": ONBOARDING,
            "schedule": SCHEDULE, "salary": SALARY, "updates": UPDATES, "server": SERVER}
