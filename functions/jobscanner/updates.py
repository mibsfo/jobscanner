"""Find and install new releases.

`check()` asks GitHub for the latest release and remembers the answer in <data folder>/update.json, so the scan
(a separate process) can look and the website can show it. `apply()` installs a release the way this copy was
installed: fast-forward the git checkout, or pip inside the pipx/pip environment. It checks that the new code
starts before anyone restarts into it, and puts a git checkout back if it doesn't.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
from datetime import datetime, timezone

import requests

from . import __version__, config, scheduler
from .uninstall import install_kind

REPO = os.environ.get("JOBSCANNER_REPO", "mibsfo/jobscanner")        # owner/name; set it to follow a fork
API = f"https://api.github.com/repos/{REPO}"
GIT_URL = f"https://github.com/{REPO}.git"
_VERSION = re.compile(r"v?(\d+)\.(\d+)\.(\d+)$")

_lock = threading.Lock()
JOB: dict = {"state": "idle", "step": "", "error": "", "version": ""}   # idle | running | restarting | failed


class UpdateError(RuntimeError):
    pass


def parse(v: str | None) -> tuple[int, ...] | None:
    m = _VERSION.match(v or "")
    return tuple(int(x) for x in m.groups()) if m else None


def newer(a: str | None, b: str | None) -> bool:
    pa, pb = parse(a), parse(b)
    return bool(pa and pb and pa > pb)


# --------------------------------------------------------------------------- checking
def _state_file():
    return config.HOME / "update.json"


def _read() -> dict:
    try:
        d = json.loads(_state_file().read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(d: dict) -> None:
    f = _state_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(d))
    tmp.replace(f)


def _latest() -> dict:
    hdr = {"Accept": "application/vnd.github+json", "User-Agent": f"JobScanner/{__version__}"}
    r = requests.get(f"{API}/releases/latest", headers=hdr, timeout=10)
    if r.status_code != 404:
        r.raise_for_status()
        j = r.json()
        if parse(j.get("tag_name")):
            return {"latest": j["tag_name"].lstrip("v"), "notes": (j.get("body") or "")[:5000], "url": j.get("html_url", "")}
    r = requests.get(f"{API}/tags?per_page=100", headers=hdr, timeout=10)     # tagged, but no release published
    r.raise_for_status()
    tags = sorted((t["name"] for t in r.json() if parse(t.get("name"))), key=parse)
    if not tags:
        raise UpdateError("No releases found.")
    return {"latest": tags[-1].lstrip("v"), "notes": "", "url": f"https://github.com/{REPO}/releases"}


def check() -> dict:
    """Ask GitHub now. Never raises: a failure is reported in `error` and the last known release is kept."""
    d = _read()
    try:
        d = {**_latest(), "error": ""}
    except Exception as e:
        d["error"] = str(e) if isinstance(e, UpdateError) else f"Couldn't reach GitHub ({type(e).__name__})."
    d["checked_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        _write(d)
    except OSError:
        pass
    return info(d)


def info(d: dict | None = None) -> dict:
    d = _read() if d is None else d
    return {"current": __version__, "latest": d.get("latest", ""), "available": newer(d.get("latest"), __version__),
            "notes": d.get("notes", ""), "url": d.get("url", ""), "checked_at": d.get("checked_at"), "error": d.get("error", "")}


def after_scan(settings: dict, log=print) -> None:
    if config.IS_CLOUD or not settings.get("updates", {}).get("auto_check", True):
        return
    i = check()
    if i["available"]:
        log(f"JobScanner {i['latest']} is available (you have {i['current']}). Update in Settings > System, or run: jobscanner update")


# --------------------------------------------------------------------------- installing
def manual_command() -> str:
    kind, _ = install_kind()
    if kind == "git":
        return f"cd {shlex.quote(str(config.REPO_ROOT))} && git pull && ./jobscanner setup"
    if kind == "pipx":
        return "pipx upgrade jobscanner && jobscanner setup"
    return f"{shlex.quote(sys.executable)} -m pip install --upgrade git+{GIT_URL}"


def _run(cmd: list[str], what: str, timeout: int = 600) -> str:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "PIP_DISABLE_PIP_VERSION_CHECK": "1"}
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise UpdateError(f"{what} failed: {type(e).__name__}") from e
    if r.returncode:
        tail = ((r.stderr or r.stdout).strip().splitlines() or ["no details"])[-1].strip()[-300:]
        raise UpdateError(f"{what} failed: {tail}")
    return r.stdout.strip()


def _git(*args: str, what: str = "git") -> str:
    return _run(["git", "-C", str(config.REPO_ROOT), *args], what)


def _is_ancestor(a: str, b: str) -> bool:
    return subprocess.run(["git", "-C", str(config.REPO_ROOT), "merge-base", "--is-ancestor", a, b],
                          capture_output=True).returncode == 0


def _setup() -> None:
    """Install dependencies and apply database changes with the code now on disk."""
    wrapper = config.REPO_ROOT / "jobscanner"
    if os.environ.get("JOBSCANNER_CMD") or sys.prefix == str(config.REPO_ROOT / ".venv"):
        _run([str(wrapper), "setup"], "Setup")                      # pip install -e, then migrate
    else:
        _run([sys.executable, "-m", "pip", "install", "-q", "-e", str(config.REPO_ROOT)], "Installing dependencies")
        _run([*scheduler.base_command(), "setup"], "Setup")


def _verify(version: str) -> None:
    out = _run([*scheduler.base_command(), "--version"], "Starting the new version", 60)
    got = parse(out.split()[-1] if out else "")
    if not got or got < parse(version):
        raise UpdateError(f"The new code reports '{out}' instead of {version}.")


def _apply_git(version: str, step) -> None:
    if not shutil.which("git"):
        raise UpdateError("git isn't installed.")
    if _git("status", "--porcelain", "--untracked-files=no"):
        raise UpdateError("This checkout has uncommitted changes. Commit or undo them, then update.")
    step("Downloading")
    old = _git("rev-parse", "HEAD")
    _git("fetch", "--quiet", "--no-tags", GIT_URL, f"refs/tags/v{version}", what="Download")
    new = _git("rev-parse", "FETCH_HEAD^{commit}")
    if not _is_ancestor(new, old):                                  # else: already pulled, only setup is left
        if not _is_ancestor(old, new):
            raise UpdateError("This checkout has its own commits, or predates a rewrite of the project's history, "
                              "so it can't be updated automatically. See Updating in docs/install.md.")
        step("Installing")
        _git("merge", "--ff-only", "--quiet", new, what="Installing")
    step("Installing")
    try:
        _setup()
        _verify(version)
    except UpdateError as e:
        if _git("rev-parse", "HEAD") == old:
            raise
        step("Going back to the previous version")
        _git("reset", "--keep", old, what="Going back")
        try:
            _setup()
        except UpdateError:
            pass
        raise UpdateError(f"{str(e).rstrip('.')}. Your previous version is back in place.") from e


def _apply_pip(version: str, step) -> None:
    from .db import dialect
    extra = "[postgres]" if dialect() != "sqlite" else ""
    step("Downloading and installing")
    # The environment's own pip, so anything added to it (pipx inject) stays.
    _run([sys.executable, "-m", "pip", "install", "-q", "--upgrade",
          f"jobscanner{extra} @ https://github.com/{REPO}/archive/refs/tags/v{version}.tar.gz"], "Install")
    _run([*scheduler.base_command(), "setup"], "Setup")
    _verify(version)


def apply(version: str, step=lambda s: None) -> None:
    """Install a release. Raises UpdateError with a message for the user."""
    if not parse(version) or version.startswith("v"):
        raise UpdateError("Not a release version.")
    if newer(__version__, version):
        raise UpdateError(f"You already have a newer version ({__version__}).")
    (_apply_git if install_kind()[0] == "git" else _apply_pip)(version, step)


def start(version: str, on_done) -> bool:
    """Install in the background; JOB reports progress. Returns False if an update is already running."""
    with _lock:
        if JOB["state"] in ("running", "restarting"):
            return False
        JOB.update(state="running", step="Starting", error="", version=version)

    def work():
        try:
            apply(version, lambda s: JOB.update(step=s))
        except Exception as e:
            JOB.update(state="failed", step="", error=str(e) if isinstance(e, UpdateError) else f"{type(e).__name__}: {e}")
            return
        JOB.update(state="restarting", step="Restarting")
        on_done()

    threading.Thread(target=work, name="jobscanner-update", daemon=True).start()
    return True
