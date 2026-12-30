"""`jobscanner uninstall`: remove the scheduled scan, the background server and, if asked, the data folder.

The program itself is removed with the tool that installed it (pipx, pip or deleting the git checkout);
this prints the exact command. A PostgreSQL database is never dropped automatically.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from . import config, scheduler

DATA_MARKERS = ("jobscanner.db", ".env", "logs")


def install_kind() -> tuple[str, str]:
    """How this copy was installed, and the command that removes the program."""
    prefix = Path(sys.prefix).resolve()
    if "pipx" in prefix.parts:
        return "pipx", "pipx uninstall jobscanner"
    root = config.REPO_ROOT
    if (root / ".git").exists() and (root / "pyproject.toml").exists():
        return "git", f"rm -rf {_q(root)}"
    return "pip", f"{_q(Path(sys.executable))} -m pip uninstall jobscanner"


def _q(p: Path) -> str:
    s = str(p)
    return f'"{s}"' if " " in s else s


def safe_to_delete(home: Path) -> str | None:
    """Return a reason not to delete `home`, or None if it looks like a JobScanner data folder."""
    home = home.resolve()
    if not home.exists():
        return "it does not exist"
    if home in (Path("/"), Path.home().resolve()) or len(home.parts) < 3:
        return "it is not a dedicated data folder"
    if not any((home / m).exists() for m in DATA_MARKERS):
        return "it doesn't look like a JobScanner data folder"
    return None


def run(delete_data: bool = False, yes: bool = False, inp=input, out=print) -> int:
    url = os.environ.get("DATABASE_URL") or config.DATABASE_URL
    home = config.HOME

    from . import service
    out("Scheduled scans and background server:")
    removed = scheduler.remove_all() + service.remove()
    for line in removed or ["none installed"]:
        out(f"  {line.strip()}")

    out("\nData:")
    if delete_data:
        reason = safe_to_delete(home)
        if reason:
            out(f"  Not deleting {home}: {reason}.")
            return 1
        if not yes:
            answer = inp(f"  Delete {home} and everything in it (database, settings, logs)? Type 'delete' to confirm: ")
            if answer.strip().lower() != "delete":
                out("  Kept your data.")
                delete_data = False
        if delete_data:
            shutil.rmtree(home)
            out(f"  Deleted {home}")
    else:
        out(f"  Kept {home}  (run again with --delete-data to remove it)")

    if url.startswith("postgres"):
        db = url.rsplit("/", 1)[-1].split("?")[0]
        out(f"\nPostgreSQL database '{db}' was left alone. To remove it:")
        out(f"  dropdb {db} && dropuser {db}      # or: psql -c 'DROP DATABASE {db}' -c 'DROP ROLE {db}'")
    if (config.REPO_ROOT / ".env").exists():
        out(f"\nNote: {config.REPO_ROOT / '.env'} holds settings too; it goes when you delete the checkout.")

    kind, cmd = install_kind()
    out(f"\nLast step, remove the program ({kind} install):\n  {cmd}")
    if kind == "git" and home.exists() and config.REPO_ROOT.resolve() in home.resolve().parents:
        out(f"  (this also deletes {home}, which is inside the checkout)")
    return 0
