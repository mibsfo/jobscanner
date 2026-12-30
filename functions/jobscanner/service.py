"""Optional: keep the website running in the background, from login on.

macOS gets a launchd agent and Linux a systemd user service. Both restart the server if it stops, which is
also how an update restarts it. The daily scan is separate (scheduler.py).
"""
from __future__ import annotations

import os
import plistlib
import shlex
import subprocess
import time
from pathlib import Path

from . import config, runtime, scheduler

LABEL = "io.github.jobscanner.server"
PLIST = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
UNIT = "jobscanner-server.service"
UNIT_FILE = scheduler.SYSTEMD_DIR / UNIT


def supported() -> bool:
    return not config.IS_CLOUD and scheduler.backend() in ("launchd", "systemd")


def _file() -> Path:
    return PLIST if scheduler.backend() == "launchd" else UNIT_FILE


def installed() -> bool:
    """True when the background server for *this* data folder is set up."""
    return supported() and _file().exists() and scheduler.owned(_file())


def _command(host: str, port: int) -> list[str]:
    return [*scheduler.base_command(), "serve", "--host", host, "--port", str(port)]


def _env() -> dict:
    # Never put settings from .env here: the server reads them itself.
    return {"JOBSCANNER_HOME": str(config.HOME), runtime.SERVICE_ENV: "1",
            "PATH": os.environ.get("PATH", "/usr/bin:/bin:/usr/sbin:/sbin")}


def plist(host: str, port: int) -> bytes:
    log = str(config.LOG_DIR / "server.log")
    return plistlib.dumps({"Label": LABEL, "ProgramArguments": _command(host, port), "EnvironmentVariables": _env(),
                           "RunAtLoad": True, "KeepAlive": True, "WorkingDirectory": str(config.HOME),
                           "StandardOutPath": log, "StandardErrorPath": log})


def unit(host: str, port: int) -> str:
    env = "".join(f"Environment={shlex.quote(f'{k}={v}')}\n" for k, v in _env().items())
    return ("[Unit]\nDescription=JobScanner website\nStartLimitIntervalSec=0\n\n[Service]\n"
            f"{env}ExecStart={shlex.join(_command(host, port))}\nRestart=always\nRestartSec=2\n\n"
            "[Install]\nWantedBy=default.target\n")


def install(host: str = "127.0.0.1", port: int | None = None) -> str:
    port = port or config.API_PORT
    if not supported():
        raise RuntimeError("Running in the background needs launchd (macOS) or systemd (Linux).")
    if _file().exists() and not scheduler.owned(_file()):
        raise RuntimeError(f"Another JobScanner copy already runs in the background ({_file()}). Remove that one first.")
    config.LOG_DIR.mkdir(parents=True, exist_ok=True)
    _file().parent.mkdir(parents=True, exist_ok=True)
    if scheduler.backend() == "launchd":
        dom = f"gui/{os.getuid()}"
        subprocess.run(["launchctl", "bootout", f"{dom}/{LABEL}"], capture_output=True)
        PLIST.write_bytes(plist(host, port))
        for _ in range(10):                  # bootout finishes in the background; bootstrap fails until it has
            r = subprocess.run(["launchctl", "bootstrap", dom, str(PLIST)], capture_output=True, text=True)
            if not r.returncode:
                break
            time.sleep(0.5)
        else:
            PLIST.unlink(missing_ok=True)
            raise RuntimeError(f"launchctl bootstrap failed: {r.stderr.strip()}")
    else:
        UNIT_FILE.write_text(unit(host, port))
        try:
            subprocess.run(["systemctl", "--user", "daemon-reload"], check=True, capture_output=True, text=True)
            subprocess.run(["systemctl", "--user", "enable", UNIT], check=True, capture_output=True, text=True)
            subprocess.run(["systemctl", "--user", "restart", UNIT], check=True, capture_output=True, text=True)
        except subprocess.CalledProcessError as e:
            UNIT_FILE.unlink(missing_ok=True)
            raise RuntimeError(f"systemctl failed: {(e.stderr or '').strip()}") from e
    return f"JobScanner now runs in the background on port {port} and starts when you log in ({_file()})"


def installed_port() -> int | None:
    """The port in the installed file. The saved setting, if any, wins when the server starts."""
    try:
        if scheduler.backend() == "launchd":
            args = plistlib.loads(PLIST.read_bytes())["ProgramArguments"]
        else:
            args = shlex.split(next(ln for ln in UNIT_FILE.read_text().splitlines() if ln.startswith("ExecStart=")))
        return int(args[args.index("--port") + 1])
    except (OSError, ValueError, KeyError, IndexError, StopIteration, plistlib.InvalidFileException):
        return None


def rewrite(host: str, port: int) -> None:
    """Record a new port while we are the background server. Reinstalling would stop us half way; instead the
    caller saves the port setting and restarts, and `serve` reads the setting. This keeps the file in step."""
    if scheduler.backend() == "launchd":
        PLIST.write_bytes(plist(host, port))
    else:
        UNIT_FILE.write_text(unit(host, port))
        subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True)


def remove() -> list[str]:
    """Remove the background server. If we *are* that server, it stops a moment later so the caller can reply."""
    if not installed():
        return []
    path = _file()
    if scheduler.backend() == "launchd":
        cmd = ["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"]
    else:
        subprocess.run(["systemctl", "--user", "disable", UNIT], capture_output=True)
        cmd = ["systemctl", "--user", "stop", "--no-block", UNIT]
    path.unlink(missing_ok=True)
    if runtime.is_service():
        runtime._later(lambda: subprocess.Popen(cmd, start_new_session=True), 1.5)
    else:
        subprocess.run(cmd, capture_output=True)
    return [f"Removed the background server ({path})"]


def restart() -> bool:
    """Restart the background server from another process (after `jobscanner update`)."""
    if not installed():
        return False
    cmd = (["launchctl", "kickstart", "-k", f"gui/{os.getuid()}/{LABEL}"] if scheduler.backend() == "launchd"
           else ["systemctl", "--user", "restart", UNIT])
    return subprocess.run(cmd, capture_output=True).returncode == 0


def status() -> str:
    if not supported():
        return "not available on this system"
    return f"installed ({_file()})" if installed() else "not installed"
