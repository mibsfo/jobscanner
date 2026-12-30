"""`jobscanner` command line."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__, config


def _redact(url: str) -> str:
    return url.split("@")[-1] if "@" in url else url


def cmd_setup(a) -> int:
    from . import repo
    from .db import migrate, set_url
    if a.database_url:
        config.write_env("DATABASE_URL", a.database_url)
        set_url(a.database_url)
    config.HOME.mkdir(parents=True, exist_ok=True)
    migrate()
    repo.seed()
    from .db import url
    print(f"Data folder: {config.HOME}")
    print(f"Database:    {_redact(url())}")
    print(f"\nNext: jobscanner serve   then open http://localhost:{config.API_PORT} to finish setup.")
    return 0


def cmd_serve(a) -> int:
    from . import repo, runtime, scheduler
    from .api import create_app
    from .db import migrate
    migrate()
    repo.seed()
    saved = repo.get_settings()["server"].get("port") if runtime.is_service() else None
    port = saved or a.port or config.API_PORT
    if not a.no_scheduler:
        scheduler.start_builtin()
    print(f"JobScanner {__version__} at http://localhost:{port}   (data: {config.HOME})", flush=True)
    runtime.serve(create_app(), a.host, port)
    return 0


def cmd_scan(a) -> int:
    from . import repo
    from .db import migrate
    from .scanner import run_scan
    migrate()
    repo.seed()
    trigger = "schedule" if a.scheduled else ("cron" if not sys.stdout.isatty() else "manual")
    r = run_scan(trigger, a.only, a.check)
    return 1 if r.get("errors") and not r.get("postings") else 0


def cmd_schedule(a) -> int:
    from . import repo, scheduler
    from .db import migrate
    migrate()
    repo.seed()
    sched = repo.get_settings()["schedule"]
    if a.time:
        sched = {**sched, "time": a.time}
        repo.put_setting("schedule", sched)
    if a.action == "install":
        try:
            print(scheduler.install(sched["time"]))
        except RuntimeError as e:
            print(e, file=sys.stderr)
            return 1
    elif a.action == "remove":
        print(scheduler.uninstall())
    else:
        print(scheduler.status())
        print(f"Time: {sched['time']}   built-in (while `jobscanner serve` runs): {'on' if sched['builtin'] else 'off'}")
        print(f"Command: {' '.join(scheduler.command())}")
    return 0


def cmd_service(a) -> int:
    from . import repo, service
    from .db import migrate
    if a.action == "install":
        try:
            migrate()
            repo.seed()
            port = a.port or repo.get_settings()["server"].get("port") or config.API_PORT
            repo.put_setting("server", {"port": port})
            print(service.install(a.host, port))
        except (RuntimeError, ValueError) as e:
            print(e, file=sys.stderr)
            return 1
        print("If `jobscanner serve` is open in a terminal, stop it with Ctrl+C so this one can use the port.")
    elif a.action == "remove":
        print("\n".join(service.remove()) or "The background server isn't installed.")
    else:
        print(f"Background server: {service.status()}\nLog: {config.LOG_DIR / 'server.log'}")
    return 0


def cmd_update(a) -> int:
    from . import service, updates
    i = updates.check()
    if i["error"]:
        print(i["error"], file=sys.stderr)
        return 1
    if not i["available"]:
        print(f"JobScanner {i['current']} is up to date.")
        return 0
    print(f"JobScanner {i['latest']} is available (you have {i['current']}).  {i['url']}")
    if a.check:
        return 0
    try:
        updates.apply(i["latest"], lambda s: print(f"  {s}..."))
    except updates.UpdateError as e:
        print(f"Not updated. {e}", file=sys.stderr)
        return 1
    print(f"Updated to {i['latest']}. " + ("The background server was restarted." if service.restart()
          else "If `jobscanner serve` is running, restart it."))
    return 0


def cmd_doctor(a) -> int:
    from .doctor import main
    return main()


def cmd_catalog(a) -> int:
    from .catalog_check import check
    report = check(only=a.only)
    if a.json:
        with open(a.json, "w") as f:
            json.dump(report, f, indent=2)
    bad = [r for r in report["results"] if not r["ok"]]
    for r in report["results"]:
        mark = "FAIL" if not r["ok"] else "WARN" if r.get("warning") else "OK  "
        note = r["error"] or r.get("warning") or ""
        print(f"{mark} {r['name']:<24} {r['ats_type']:<16} {r['postings'] if r['postings'] is not None else '-':>5}  {note}")
    warn = sum(1 for r in report["results"] if r["ok"] and r.get("warning"))
    print(f"\n{len(report['results']) - len(bad)} ok ({warn} with warnings), {len(bad)} failing")
    return 1 if bad else 0


def cmd_digest(a) -> int:
    from . import digest
    jobs = digest.sample(a.limit)
    if a.send:
        if not digest.send(jobs, {}):
            print("Email isn't set up: add SMTP_HOST and DIGEST_TO to the .env in your data folder (see .env.example).")
            return 1
        print(f"Sent a test digest with {len(jobs)} role(s).")
        return 0
    out = Path(a.preview or (config.HOME / "digest-preview.html"))
    out.write_text(digest.render(jobs, {}, os.environ.get("JOBSCANNER_URL") or "http://localhost:8787", digest._region_order())[2])
    print(f"Wrote {out} with {len(jobs)} role(s) from To Review. Open it in a browser.")
    return 0


def cmd_uninstall(a) -> int:
    from .uninstall import run
    return run(delete_data=a.delete_data, yes=a.yes)


def cmd_import(a) -> int:
    from .legacy import import_sqlite
    import_sqlite(a.path)
    return 0


def cmd_where(a) -> int:
    from .db import url
    print(f"Data folder: {config.HOME}\nSettings:    {config.ENV_FILE}\nDatabase:    {_redact(url())}\n"
          f"Logs:        {config.LOG_DIR}\nWeb files:   {config.WEB_DIR}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="jobscanner", description="Daily scanner for company career sites.")
    p.add_argument("--version", action="version", version=f"jobscanner {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("setup", help="create the data folder and database")
    s.add_argument("--database-url", help="use PostgreSQL (postgresql://user:pass@host/db) instead of SQLite")
    s.set_defaults(fn=cmd_setup)

    s = sub.add_parser("serve", help="run the website (and the built-in scheduler, if enabled)")
    s.add_argument("--port", type=int)
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--no-scheduler", action="store_true")
    s.set_defaults(fn=cmd_serve)

    s = sub.add_parser("scan", help="scan company job boards now")
    s.add_argument("--check", action="store_true", help="dry run: fetch and score, write nothing")
    s.add_argument("--only", help="only companies whose name contains this text")
    s.add_argument("--scheduled", action="store_true", help="used by schedulers; skips if a scan ran recently")
    s.set_defaults(fn=cmd_scan)

    s = sub.add_parser("schedule", help="install, remove or show the daily scan")
    s.add_argument("action", nargs="?", choices=["install", "remove", "status"], default="status")
    s.add_argument("--time", help="HH:MM, 24-hour (default 07:47)")
    s.set_defaults(fn=cmd_schedule)

    s = sub.add_parser("service", help="run the website in the background from login on (optional)")
    s.add_argument("action", nargs="?", choices=["install", "remove", "status"], default="status")
    s.add_argument("--port", type=int)
    s.add_argument("--host", default="127.0.0.1", help="0.0.0.0 to reach it from your phone or other devices")
    s.set_defaults(fn=cmd_service)

    s = sub.add_parser("update", help="install the latest release")
    s.add_argument("--check", action="store_true", help="only say whether there is one")
    s.set_defaults(fn=cmd_update)

    s = sub.add_parser("doctor", help="check the install")
    s.set_defaults(fn=cmd_doctor)

    s = sub.add_parser("catalog-check", help="verify every company in the shared catalog can be read")
    s.add_argument("--only", help="only entries whose name contains this text")
    s.add_argument("--json", help="write a JSON report to this file")
    s.set_defaults(fn=cmd_catalog)

    s = sub.add_parser("import-v0", help="import history from the original SQLite scanner")
    s.add_argument("path")
    s.set_defaults(fn=cmd_import)

    s = sub.add_parser("digest", help="preview or send a test of the email digest")
    s.add_argument("--preview", metavar="FILE", help="write the HTML here (default: digest-preview.html in the data folder)")
    s.add_argument("--send", action="store_true", help="email a test digest to DIGEST_TO")
    s.add_argument("--limit", type=int, default=8, help="how many To Review roles to include (default 8)")
    s.set_defaults(fn=cmd_digest)

    s = sub.add_parser("uninstall", help="remove the scheduled scan and background server (and, with --delete-data, your data)")
    s.add_argument("--delete-data", action="store_true", help="also delete the data folder (asks first)")
    s.add_argument("--yes", action="store_true", help="don't ask for confirmation")
    s.set_defaults(fn=cmd_uninstall)

    s = sub.add_parser("where", help="show where data, settings and logs live")
    s.set_defaults(fn=cmd_where)

    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
