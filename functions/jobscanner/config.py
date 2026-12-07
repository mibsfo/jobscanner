"""Runtime configuration.

Where things live:
  JOBSCANNER_HOME  data folder: .env, the SQLite database, logs. Defaults:
                   - a git checkout run via ./jobscanner: <repo>/data  (set by the wrapper)
                   - macOS: ~/Library/Application Support/JobScanner
                   - Linux: $XDG_DATA_HOME/jobscanner or ~/.local/share/jobscanner
  DATABASE_URL     sqlite:///path/to/file.db (default: <home>/jobscanner.db) or postgresql://...
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
WEB_DIR = PACKAGE_DIR / "web"
SQL_DIR = PACKAGE_DIR / "sql"
CATALOG_FILE = PACKAGE_DIR / "catalog" / "companies.json"
REPO_ROOT = PACKAGE_DIR.parent.parent          # only meaningful in a git checkout


def default_home() -> Path:
    if os.environ.get("JOBSCANNER_HOME"):
        return Path(os.environ["JOBSCANNER_HOME"]).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "JobScanner"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "jobscanner"


def _load_env_file(f: Path) -> None:
    if f.exists():
        for line in f.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


HOME = default_home()
ENV_FILE = HOME / ".env"
# Older checkouts kept .env at the repo root; still honored.
for _f in (ENV_FILE, REPO_ROOT / ".env", PACKAGE_DIR.parent / ".env"):
    _load_env_file(_f)

DATABASE_URL = os.environ.get("DATABASE_URL") or f"sqlite:///{HOME / 'jobscanner.db'}"
API_PORT = int(os.environ.get("JOBSCANNER_PORT", "8787"))
LOG_DIR = HOME / "logs"
# Local-only conveniences (manual scan, scheduler) are disabled when running in Cloud Functions.
IS_CLOUD = bool(os.environ.get("K_SERVICE") or os.environ.get("FUNCTION_TARGET"))


def is_sqlite(url: str | None = None) -> bool:
    return (url or DATABASE_URL).startswith("sqlite")


def sqlite_path(url: str | None = None) -> Path:
    return Path((url or DATABASE_URL).split("sqlite:///", 1)[1]).expanduser()


def write_env(key: str, value: str) -> None:
    """Set KEY=value in the data folder's .env (created with mode 600)."""
    HOME.mkdir(parents=True, exist_ok=True)
    lines = ENV_FILE.read_text().splitlines() if ENV_FILE.exists() else []
    lines = [l for l in lines if not l.startswith(f"{key}=")] + [f"{key}={value}"]
    ENV_FILE.write_text("\n".join(lines) + "\n")
    ENV_FILE.chmod(0o600)
    os.environ[key] = value
