"""Daily scan scheduling.

Two ways, both guarded by `schedule.min_hours_between` so they never double up:
  * built-in: `jobscanner serve` runs the scan at the set time while it's running, and catches up
    on start if a scheduled run was missed.
  * system: `jobscanner schedule install` writes a launchd agent (macOS) or a systemd user timer
    (Linux). Both run a missed scan after the computer wakes. Falls back to cron elsewhere.
"""
from __future__ import annotations

import os
import plistlib
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from . import config

LABEL = "io.github.jobscanner.scan"
PLIST = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
SYSTEMD_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "systemd" / "user"
UNIT = "jobscanner-scan"


# --------------------------------------------------------------------------- built-in
def _due(schedule: dict, last_started: datetime | None, now: datetime) -> bool:
    """True when today's scheduled time has passed and no scan has started since then."""
    hh, mm = (int(x) for x in schedule["time"].split(":"))
    slot = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if now < slot:
        slot -= timedelta(days=1)          # the most recent slot is yesterday's
    return last_started is None or last_started < slot


def _last_started() -> datetime | None:
    from . import repo
    runs = repo.list_runs(1)
    if not runs:
        return None
    dt = datetime.fromisoformat(str(runs[0]["started_at"]).replace("Z", "+00:00"))
    return dt.astimezone().replace(tzinfo=None)


def start_builtin(poll_seconds: int = 60) -> threading.Thread | None:
    if config.IS_CLOUD:
        return None

    def loop():
        from . import repo
        from .scanner import run_scan
        while True:
            try:
                sched = repo.get_settings()["schedule"]
                if sched.get("builtin") and _due(sched, _last_started(), datetime.now()):
                    run_scan("schedule", log=lambda *_: None)
            except Exception as e:  # never kill the server over a scan
                print(f"scheduler: {type(e).__name__}: {e}", file=sys.stderr)
            time.sleep(poll_seconds)

    t = threading.Thread(target=loop, name="jobscanner-scheduler", daemon=True)
    t.start()
    return t


# --------------------------------------------------------------------------- system units
def base_command() -> list[str]:
    """How to run this copy: the ./jobscanner wrapper, the installed command, or python -m."""
    if os.environ.get("JOBSCANNER_CMD"):
        return [os.environ["JOBSCANNER_CMD"]]
    exe = shutil.which("jobscanner", path=str(Path(sys.executable).parent)) or shutil.which("jobscanner")
    return [exe] if exe else [sys.executable, "-m", "jobscanner"]


def command() -> list[str]:
    """How the OS should invoke a scan."""
    return [*base_command(), "scan", "--scheduled"]


def owned(path: Path) -> bool:
    """Does this launchd/systemd file belong to our data folder? (A test copy must not touch the real one.)"""
    try:
        if path.suffix == ".plist":
            home = plistlib.loads(path.read_bytes()).get("EnvironmentVariables", {}).get("JOBSCANNER_HOME")
        else:
            m = re.search(r"^Environment=(.*JOBSCANNER_HOME=.*)$", path.read_text(), re.M)
            home = " ".join(shlex.split(m.group(1))).split("JOBSCANNER_HOME=", 1)[1] if m else None
    except (OSError, ValueError, plistlib.InvalidFileException):
        return True
    return not home or Path(home).expanduser().resolve() == config.HOME.resolve()


def _our_cron(line: str) -> bool:
    if "jobscanner" not in line.lower() or "scan" not in line:
        return False
    return "JOBSCANNER_HOME=" not in line or f"JOBSCANNER_HOME={shlex.quote(str(config.HOME))} " in line


def backend() -> str:
    if sys.platform == "darwin":
        return "launchd"
    if sys.platform.startswith("linux") and shutil.which("systemctl"):
        return "systemd"
    return "cron"


def _plist(hh: int, mm: int) -> str:
    args = "".join(f"\n    <string>{a}</string>" for a in command())
    log = config.LOG_DIR / "scan.log"
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>{LABEL}</string>
  <key>ProgramArguments</key>
  <array>{args}
  </array>
  <key>EnvironmentVariables</key>
  <dict><key>JOBSCANNER_HOME</key><string>{config.HOME}</string></dict>
  <key>StartCalendarInterval</key>
  <dict><key>Hour</key><integer>{hh}</integer><key>Minute</key><integer>{mm}</integer></dict>
  <key>StandardOutPath</key><string>{log}</string>
  <key>StandardErrorPath</key><string>{log}</string>
</dict>
</plist>
"""


def _file() -> Path | None:
    """The file that holds our settings for this system's scheduler (None for cron)."""
    return {"launchd": PLIST, "systemd": SYSTEMD_DIR / f"{UNIT}.service"}.get(backend())


def installed() -> bool:
    """True when the daily scan for *this* data folder is set up."""
    f = _file()
    if f:
        return f.exists() and owned(f)
    if not shutil.which("crontab"):
        return False
    return any(_our_cron(ln) for ln in subprocess.run(["crontab", "-l"], capture_output=True, text=True).stdout.splitlines())


def installed_time() -> str:
    """The time the installed job really runs at, which can differ from the saved setting. '' if unknown."""
    try:
        if backend() == "launchd":
            t = plistlib.loads(PLIST.read_bytes())["StartCalendarInterval"]
            return f"{t['Hour']:02d}:{t['Minute']:02d}"
        if backend() == "systemd":
            m = re.search(r"^OnCalendar=.* (\d\d:\d\d):00$", (SYSTEMD_DIR / f"{UNIT}.timer").read_text(), re.M)
            return m.group(1) if m else ""
    except (OSError, ValueError, KeyError, TypeError, plistlib.InvalidFileException):
        pass
    return ""


def install(time_hhmm: str) -> str:
    hh, mm = (int(x) for x in time_hhmm.split(":"))
    if _file() and _file().exists() and not owned(_file()):
        raise RuntimeError(f"Another JobScanner copy already has a daily scan ({_file()}). Remove that one first.")
    config.LOG_DIR.mkdir(parents=True, exist_ok=True)
    b = backend()
    if b == "launchd":
        PLIST.parent.mkdir(parents=True, exist_ok=True)
        uid = os.getuid()
        subprocess.run(["launchctl", "bootout", f"gui/{uid}/{LABEL}"], capture_output=True)
        PLIST.write_text(_plist(hh, mm))
        r = subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(PLIST)], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"launchctl bootstrap failed: {r.stderr.strip()}")
        return f"launchd agent {PLIST} runs daily at {time_hhmm} (and after wake if missed)"
    if b == "systemd":
        SYSTEMD_DIR.mkdir(parents=True, exist_ok=True)
        (SYSTEMD_DIR / f"{UNIT}.service").write_text(
            "[Unit]\nDescription=JobScanner daily scan\n\n[Service]\nType=oneshot\n"
            f"Environment=JOBSCANNER_HOME={config.HOME}\nExecStart={shlex.join(command())}\n")
        (SYSTEMD_DIR / f"{UNIT}.timer").write_text(
            f"[Unit]\nDescription=Run JobScanner daily\n\n[Timer]\nOnCalendar=*-*-* {hh:02d}:{mm:02d}:00\n"
            "Persistent=true\n\n[Install]\nWantedBy=timers.target\n")
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
        subprocess.run(["systemctl", "--user", "enable", "--now", f"{UNIT}.timer"], check=True)
        return f"systemd user timer {UNIT}.timer runs daily at {time_hhmm} (Persistent=true catches up after sleep)"
    line = f"{mm} {hh} * * * JOBSCANNER_HOME={shlex.quote(str(config.HOME))} {shlex.join(command())} >> {shlex.quote(str(config.LOG_DIR / 'scan.log'))} 2>&1"
    current = subprocess.run(["crontab", "-l"], capture_output=True, text=True).stdout.splitlines()
    keep = [l for l in current if "jobscanner" not in l.lower() or "scan" not in l]
    subprocess.run(["crontab", "-"], input="\n".join(keep + [line]) + "\n", text=True, check=True)
    return f"cron: {line}"


def uninstall() -> str:
    b = backend()
    if b == "launchd":
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], capture_output=True)
        PLIST.unlink(missing_ok=True)
        return "Removed the launchd agent."
    if b == "systemd":
        subprocess.run(["systemctl", "--user", "disable", "--now", f"{UNIT}.timer"], capture_output=True)
        for ext in ("timer", "service"):
            (SYSTEMD_DIR / f"{UNIT}.{ext}").unlink(missing_ok=True)
        return "Removed the systemd timer."
    current = subprocess.run(["crontab", "-l"], capture_output=True, text=True).stdout.splitlines()
    keep = [l for l in current if "jobscanner" not in l.lower() or "scan" not in l]
    subprocess.run(["crontab", "-"], input="\n".join(keep) + "\n", text=True, check=True)
    return "Removed the cron entry."


def remove_all() -> list[str]:
    """Remove every kind of scheduled scan this copy may have installed (used by `jobscanner uninstall`)."""
    done = []
    if PLIST.exists() and owned(PLIST):
        if shutil.which("launchctl"):
            subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], capture_output=True)
        PLIST.unlink(missing_ok=True)
        done.append(f"Removed the launchd agent ({PLIST})")
    timer = SYSTEMD_DIR / f"{UNIT}.timer"
    svc = SYSTEMD_DIR / f"{UNIT}.service"
    if (timer.exists() or svc.exists()) and owned(svc):
        if shutil.which("systemctl"):
            subprocess.run(["systemctl", "--user", "disable", "--now", f"{UNIT}.timer"], capture_output=True)
        for ext in ("timer", "service"):
            (SYSTEMD_DIR / f"{UNIT}.{ext}").unlink(missing_ok=True)
        if shutil.which("systemctl"):
            subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True)
        done.append(f"Removed the systemd timer ({timer})")
    if shutil.which("crontab"):
        r = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
        lines = r.stdout.splitlines() if r.returncode == 0 else []
        keep = [ln for ln in lines if not _our_cron(ln)]
        if len(keep) != len(lines):
            subprocess.run(["crontab", "-"], input="\n".join(keep) + "\n", text=True, check=True)
            done.append(f"Removed {len(lines) - len(keep)} crontab line(s)")
    return done


def status() -> str:
    b = backend()
    if b == "launchd":
        return f"launchd: {'installed' if PLIST.exists() else 'not installed'} ({PLIST})"
    if b == "systemd":
        timer = SYSTEMD_DIR / f"{UNIT}.timer"
        return f"systemd: {'installed' if timer.exists() else 'not installed'} ({timer})"
    current = subprocess.run(["crontab", "-l"], capture_output=True, text=True).stdout
    return "cron: installed" if "jobscanner" in current.lower() else "cron: not installed"
