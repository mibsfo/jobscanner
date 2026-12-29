#!/usr/bin/env python3
"""Rotate JobScanner's secrets: the PostgreSQL password and the SMTP (email digest) password.

    python scripts/rotate_secrets.py            # rotate both
    python scripts/rotate_secrets.py --db       # only the database password
    python scripts/rotate_secrets.py --smtp     # only the email password
    python scripts/rotate_secrets.py --dry-run  # show what would change, touch nothing

Database: generates a strong random password, sets it on the PostgreSQL role (using the current password,
or an admin connection if that fails), checks the new one works, then updates DATABASE_URL in every
JobScanner .env file.

Email: app passwords (Gmail, iCloud, Outlook) can only be created on the provider's website, so the script
opens that page, waits while you revoke the old password and create a new one, then reads the new one from
your clipboard (or a hidden prompt), tests it with an SMTP login, saves it and clears the clipboard.

Secrets are never printed, logged or passed on a command line. .env files stay readable only by you (600).
"""
from __future__ import annotations

import argparse
import getpass
import os
import re
import secrets
import shutil
import smtplib
import subprocess
import sys
import webbrowser
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parent.parent
APP_PASSWORD_PAGES = {
    "gmail.com": "https://myaccount.google.com/apppasswords",
    "googlemail.com": "https://myaccount.google.com/apppasswords",
    "icloud.com": "https://account.apple.com/account/manage",
    "me.com": "https://account.apple.com/account/manage",
    "outlook.com": "https://account.live.com/proofs/AppPassword",
    "office365.com": "https://account.live.com/proofs/AppPassword",
}
PSQL_DIRS = ["/opt/homebrew/bin", "/usr/local/bin", "/Applications/Postgres.app/Contents/Versions/latest/bin",
             *sorted(map(str, Path("/opt/homebrew/opt").glob("postgresql@*/bin")), reverse=True),
             *sorted(map(str, Path("/usr/local/opt").glob("postgresql@*/bin")), reverse=True)]


# --------------------------------------------------------------------------- .env helpers
def env_files() -> list[Path]:
    """Every .env JobScanner reads: the data folder's and the repo root's."""
    homes = [os.environ.get("JOBSCANNER_HOME"), ROOT / "data",
             Path.home() / "Library/Application Support/JobScanner", Path.home() / ".local/share/jobscanner"]
    found = [Path(h) / ".env" for h in homes if h] + [ROOT / ".env"]
    out = []
    for f in found:
        if f.is_file() and f.resolve() not in [o.resolve() for o in out]:
            out.append(f)
    return out


def read_env(path: Path) -> dict[str, str]:
    vals = {}
    for line in path.read_text().splitlines():
        m = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$", line)
        if m:
            vals[m.group(1)] = m.group(2).strip().strip("'\"")
    return vals


def set_env(path: Path, key: str, value: str, dry: bool) -> bool:
    lines, done = path.read_text().splitlines(), False
    for i, line in enumerate(lines):
        if re.match(rf"\s*(?:export\s+)?{key}\s*=", line):
            lines[i], done = f"{key}={value}", True
    if not done:
        return False
    if not dry:
        tmp = path.with_suffix(".tmp")
        tmp.write_text("\n".join(lines) + "\n")
        os.chmod(tmp, 0o600)
        tmp.replace(path)
        os.chmod(path, 0o600)
    return True


def mask(s: str) -> str:
    return f"{s[:2]}…{s[-2:]} ({len(s)} chars)" if s and len(s) > 6 else "(set)"


# --------------------------------------------------------------------------- clipboard (macOS)
def clipboard_get() -> str:
    try:
        return subprocess.run(["pbpaste"], capture_output=True, text=True, timeout=5).stdout
    except (FileNotFoundError, subprocess.SubprocessError):
        return ""


def clipboard_clear() -> None:
    try:
        subprocess.run(["pbcopy"], input="", text=True, timeout=5)
    except (FileNotFoundError, subprocess.SubprocessError):
        pass


# --------------------------------------------------------------------------- database
def find_psql() -> str | None:
    p = shutil.which("psql")
    if p:
        return p
    for d in PSQL_DIRS:
        if Path(d, "psql").exists():
            return str(Path(d, "psql"))
    return None


def psql(psql_bin: str, *, host, port, user, db, password=None, sql: str, admin_url: str | None = None):
    env = {**os.environ}
    env.pop("PGPASSWORD", None)
    if admin_url:
        u = urlsplit(admin_url)
        args = [psql_bin, "-X", "-q", "-v", "ON_ERROR_STOP=1", "-h", u.hostname or "localhost",
                "-p", str(u.port or 5432), "-U", unquote(u.username or getpass.getuser()), "-d", (u.path or "/postgres")[1:] or "postgres"]
        if u.password:
            env["PGPASSWORD"] = unquote(u.password)
    else:
        args = [psql_bin, "-X", "-q", "-v", "ON_ERROR_STOP=1", "-h", host, "-p", str(port), "-U", user, "-d", db]
        if password is not None:
            env["PGPASSWORD"] = password
    # SQL (which may contain the new password) goes on stdin, never on the command line.
    return subprocess.run(args, input=sql, text=True, capture_output=True, env=env, timeout=30)


def rotate_db(dry: bool) -> bool:
    files = [f for f in env_files() if read_env(f).get("DATABASE_URL", "").startswith("postgres")]
    if not files:
        print("Database: no PostgreSQL DATABASE_URL found in", ", ".join(map(str, env_files())) or "any .env", "- skipping.")
        return True
    url = read_env(files[0])["DATABASE_URL"]
    u = urlsplit(url)
    user, old = unquote(u.username or ""), unquote(u.password or "")
    host, port, db = u.hostname or "localhost", u.port or 5432, (u.path or "/")[1:]
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", user):
        print(f"Database: unexpected role name {user!r}; rotate it by hand."); return False
    new = secrets.token_urlsafe(30)                       # ~240 bits, URL-safe: no escaping problems
    print(f"Database: role {user} on {host}:{port}/{db}, found in {len(files)} .env file(s).")
    if dry:
        print(f"  [dry run] would set a new {len(new)}-character password and update DATABASE_URL.")
        return True
    psql_bin = find_psql()
    if not psql_bin:
        print("  psql not found. Install it (brew install libpq) or add Postgres to your PATH, then re-run."); return False
    sql = f"ALTER ROLE \"{user}\" WITH PASSWORD '{new}';\n"
    r = psql(psql_bin, host=host, port=port, user=user, db=db, password=old, sql=sql)
    if r.returncode != 0:
        print("  Couldn't change it as the role itself; trying an admin connection.")
        admin = os.environ.get("PGADMIN_URL")
        r = psql(psql_bin, host=host, port=port, user=user, db=db, sql=sql, admin_url=admin or f"postgresql://{quote(getpass.getuser())}@{host}:{port}/postgres")
        if r.returncode != 0:
            admin = getpass.getpass("  Admin connection URL (e.g. postgresql://postgres:…@localhost:5432/postgres), hidden: ").strip()
            r = psql(psql_bin, host=host, port=port, user=user, db=db, sql=sql, admin_url=admin) if admin else r
    if r.returncode != 0:
        print("  Failed to change the password:", (r.stderr or "").strip().splitlines()[-1:] or "unknown error"); return False
    check = psql(psql_bin, host=host, port=port, user=user, db=db, password=new, sql="SELECT 1;\n")
    if check.returncode != 0:
        print("  The new password was set but logging in with it failed; .env files were NOT changed. Check pg_hba.conf.")
        return False
    netloc = f"{quote(user)}:{quote(new, safe='')}@{host}" + (f":{u.port}" if u.port else "")
    new_url = urlunsplit((u.scheme, netloc, u.path, u.query, u.fragment))
    for f in files:
        set_env(f, "DATABASE_URL", new_url, dry)
        print(f"  Updated DATABASE_URL in {f}")
    print("  Done: new password set and verified.")
    return True


# --------------------------------------------------------------------------- email (SMTP)
def rotate_smtp(dry: bool) -> bool:
    files = [f for f in env_files() if read_env(f).get("SMTP_PASS")]
    if not files:
        print("Email: no SMTP_PASS found in any .env - skipping."); return True
    env = read_env(files[0])
    host, port, user = env.get("SMTP_HOST", ""), int(env.get("SMTP_PORT") or 587), env.get("SMTP_USER", "")
    domain = user.rsplit("@", 1)[-1].lower() if "@" in user else ""
    page = APP_PASSWORD_PAGES.get(domain) or ("https://myaccount.google.com/apppasswords" if "gmail" in host else None)
    print(f"\nEmail: {user or '(no SMTP_USER)'} via {host}:{port}, found in {len(files)} .env file(s).")
    if dry:
        print("  [dry run] would open the app-password page, read the new password, test it and save it.")
        return True
    print("  1. Revoke the old app password (the one JobScanner used). Revoking it is what makes the leaked copy useless.")
    print("  2. Create a new app password, named for example 'JobScanner', and COPY it.")
    if page:
        print(f"  Opening {page}")
        webbrowser.open(page)
    else:
        print("  Open your email provider's app-password page in your browser.")
    for attempt in range(3):
        input("  3. Press Enter here once the new password is copied to your clipboard (or just press Enter to type it)... ")
        new = re.sub(r"\s+", "", clipboard_get())
        if not new or len(new) < 8 or len(new) > 64:
            new = re.sub(r"\s+", "", getpass.getpass("  Paste or type the new app password (hidden): "))
        if not new:
            print("  Nothing entered."); continue
        try:
            with smtplib.SMTP(host, port, timeout=30) as s:
                s.starttls()
                s.login(user, new)
        except smtplib.SMTPAuthenticationError:
            print("  The provider rejected that password. Copy the new one again and retry."); continue
        except (OSError, smtplib.SMTPException) as e:
            print(f"  Couldn't reach {host}:{port} to test it ({type(e).__name__}). Not saved."); return False
        for f in files:
            set_env(f, "SMTP_PASS", new, dry)
            print(f"  Updated SMTP_PASS in {f}")
        clipboard_clear()
        print("  Done: new password tested, saved, and clipboard cleared.")
        return True
    print("  Gave up after 3 tries; SMTP_PASS was not changed."); return False


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", action="store_true", help="only rotate the database password")
    ap.add_argument("--smtp", action="store_true", help="only rotate the email password")
    ap.add_argument("--dry-run", action="store_true", help="show what would change; touch nothing")
    a = ap.parse_args()
    both = not (a.db or a.smtp)
    files = env_files()
    print("JobScanner secret rotation\n.env files:", ", ".join(map(str, files)) or "none found")
    ok = True
    if both or a.db:
        ok &= rotate_db(a.dry_run)
    if both or a.smtp:
        ok &= rotate_smtp(a.dry_run)
    if ok and not a.dry_run:
        print("\nAll set. Restart the website (Ctrl+C, then ./jobscanner serve --host 0.0.0.0) so it reads the new"
              "\nvalues; scheduled scans pick them up on their own. Test the email with: ./jobscanner digest --send")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
