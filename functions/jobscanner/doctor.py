"""`./jobscanner doctor`: quick health check of the local install."""
from __future__ import annotations

import sys

from . import config


def main() -> int:
    ok = True

    def line(good: bool, label: str, detail: str = ""):
        nonlocal ok
        ok &= good
        print(f"  {'OK ' if good else 'FIX'}  {label}{(': ' + detail) if detail else ''}")

    print("JobScanner doctor")
    line(sys.version_info >= (3, 10), "Python", sys.version.split()[0])
    import sqlite3
    from .db import dialect, url
    safe_url = url().split("@")[-1]
    line(True, "Data folder", str(config.HOME))
    if dialect() == "sqlite":
        line(sqlite3.sqlite_version_info >= (3, 35), "SQLite", sqlite3.sqlite_version + ("" if sqlite3.sqlite_version_info >= (3, 35) else " (3.35+ needed)"))
    try:
        from . import repo, scheduler
        from .db import migrate
        migrate()
        repo.seed()
        line(True, "Database", safe_url)
        s = repo.get_settings()
        companies = repo.list_companies()
        enabled = [c for c in companies if c["enabled"] and c["ats_type"] != "manual"]
        line(bool(s["onboarding"].get("completed")), "Setup wizard",
             "done" if s["onboarding"].get("completed") else "open the website to finish setup")
        line(bool(enabled), "Companies", f"{len(enabled)} scanned, {len(companies) - len(enabled)} paused or manual")
        line(bool(s["scoring"]["keywords"]), "Keywords", f"{len(s['scoring']['keywords'])} search terms")
        runs = repo.list_runs(1)
        line(True, "Last scan", f"{str(runs[0]['started_at'])[:16].replace('T', ' ')} ({runs[0]['state']})" if runs else "never")
        sched = s["schedule"]
        installed = "not installed" not in scheduler.status()
        line(installed or sched.get("builtin"), "Daily scan",
             scheduler.status() + (", built-in on" if sched.get("builtin") else "")
             + ("" if installed or sched.get("builtin") else ": run `jobscanner schedule install`"))
    except Exception as e:
        line(False, "Database", f"{safe_url}: {type(e).__name__}: {e}")
        print("\n  Run `jobscanner setup`. For PostgreSQL, check that it is running and DATABASE_URL is right.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
