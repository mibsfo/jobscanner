#!/usr/bin/env python3
"""Secret guard: blocks commits and pushes that would publish secrets or stray files.

Install once for every repo on this machine:
    mkdir -p ~/.config/git/hooks
    cp secret_guard.py pre-commit pre-push ~/.config/git/hooks/ && chmod +x ~/.config/git/hooks/*
    git config --global core.hooksPath ~/.config/git/hooks

Blocks: .env files (except .env.example/.env.sample/.env.template), private keys and credential files,
archives (.tgz .tar .gz .zip .7z .rar), files over 5 MB, and content that looks like a secret (private key
blocks, cloud/API tokens, passwords in connection strings, non-empty *_PASS/*_SECRET/*_TOKEN/*_KEY assignments,
personal email addresses). There is deliberately no override flag. If a match is a false positive, change the
file (e.g. use a placeholder) rather than the guard.
"""
from __future__ import annotations

import re
import subprocess
import sys

MAX_BYTES = 5 * 1024 * 1024
ALLOWED_ENV = re.compile(r"(^|/)\.env\.(example|sample|template)$")
BLOCKED_NAMES = [
    (re.compile(r"(^|/)\.env($|\.)"), "an .env file"),
    (re.compile(r"\.(tgz|tar|gz|bz2|xz|zip|7z|rar)$", re.I), "an archive (could hide anything, including .env)"),
    (re.compile(r"(^|/)(id_rsa|id_ed25519|id_ecdsa)(\.pub)?$"), "an SSH key"),
    (re.compile(r"\.(pem|key|p12|pfx|keystore|jks)$", re.I), "a key or certificate file"),
    (re.compile(r"(^|/)(credentials|service[-_]?account|client_secret)[^/]*\.json$", re.I), "a credentials file"),
    (re.compile(r"(^|/)\.(netrc|pgpass|npmrc|pypirc)$"), "a credentials file"),
]
EMAIL_OK = re.compile(r"@(users\.noreply\.github\.com|noreply\.[\w.-]+|example\.(com|org|net)|[\w.-]*\.example|"
                      r"localhost|test|invalid)$", re.I)
SECRET_PATTERNS = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "a private key"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "an AWS access key"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"), "a GitHub token"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{40,}\b"), "a GitHub token"),
    (re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"), "a Google API key"),
    (re.compile(r"\bxox[abpors]-[A-Za-z0-9-]{10,}\b"), "a Slack token"),
    (re.compile(r"\bsk-(ant-|proj-|live_)?[A-Za-z0-9_\-]{20,}\b"), "an API secret key"),
    (re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s:/@'\"]+:(?P<v>[^\s@'\"<>{}]{2,})@", re.I), "a password in a connection URL"),
    (re.compile(r"^\s*(export\s+)?[A-Z0-9_]*(PASS|PASSWORD|SECRET|TOKEN|API_KEY|PRIVATE_KEY)[A-Z0-9_]*\s*[=:]\s*"
                r"(?P<v>\S{4,})", re.M), "a password/secret assignment"),
]
EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
# Obvious placeholders are allowed (docs, examples, throwaway CI databases); real values are not.
PLACEHOLDER = re.compile(r"^['\"]?(pass(word)?|pw|user|change_?me|changeme|postgres|test|example|dummy|placeholder|"
                         r"secret|x{3,}|\*{3,}|\.{3}|<[^>]*>|\$\{?\w+\}?|\{\{.*\}\}|your[-_].*|app-password)['\"]?$", re.I)


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], capture_output=True, check=True).stdout


def check_name(path: str) -> str | None:
    if ALLOWED_ENV.search(path):
        return None
    for rx, why in BLOCKED_NAMES:
        if rx.search(path):
            return why
    return None


def check_content(path: str, data: bytes) -> list[str]:
    if len(data) > MAX_BYTES:
        return [f"larger than {MAX_BYTES // 1024 // 1024} MB"]
    if b"\0" in data[:8000]:
        return []                                   # binary: covered by name rules
    text = data.decode("utf-8", "replace")
    found = []
    for rx, why in SECRET_PATTERNS:
        for m in rx.finditer(text):
            v = m.groupdict().get("v")
            if v is not None and PLACEHOLDER.match(v.strip().rstrip(",;")):
                continue
            line = text.count("\n", 0, m.start()) + 1
            found.append(f"{why} (line {line})")
            break
    for m in EMAIL.finditer(text):
        if not EMAIL_OK.search(m.group(0)):
            line = text.count("\n", 0, m.start()) + 1
            found.append(f"a personal email address (line {line})")
            break
    return found


def scan(entries: list[tuple[str, bytes]]) -> int:
    problems = []
    for path, data in entries:
        why = check_name(path)
        if why:
            problems.append(f"  {path}: {why}")
            continue
        problems += [f"  {path}: {w}" for w in check_content(path, data)]
    if problems:
        print("\nsecret guard: BLOCKED. These files would publish secrets or stray files:\n" + "\n".join(problems), file=sys.stderr)
        print("\nRemove them from the commit (git rm --cached <file>), add them to .gitignore, or replace the "
              "secret with a placeholder. There is no override.\n", file=sys.stderr)
        return 1
    return 0


def staged() -> list[tuple[str, bytes]]:
    names = [n for n in git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").decode().split("\0") if n]
    return [(n, git("show", f":{n}")) for n in names]


def outgoing(stdin: str) -> list[tuple[str, bytes]]:
    """Files added or changed by the commits being pushed (catches commits made with --no-verify)."""
    zero, out = "0" * 40, {}
    for line in stdin.splitlines():
        parts = line.split()
        if len(parts) != 4 or parts[1] == zero:
            continue                                # deleting a branch
        local, remote = parts[1], parts[3]
        known = remote != zero and subprocess.run(["git", "cat-file", "-e", f"{remote}^{{commit}}"],
                                                  capture_output=True).returncode == 0
        # New branch, or a force push after rewriting history: check every commit the remote doesn't have.
        rng = [f"{remote}..{local}"] if known else [local, "--not", "--remotes"]
        for commit in git("rev-list", *rng).decode().split():
            for n in git("diff-tree", "--no-commit-id", "--name-only", "-r", "--diff-filter=ACMR", "-z", "--root", commit).decode().split("\0"):
                if n and n not in out:
                    try:
                        out[n] = git("show", f"{commit}:{n}")
                    except subprocess.CalledProcessError:
                        pass
    return list(out.items())


def tracked() -> list[tuple[str, bytes]]:
    """Every tracked file (used in CI as a server-side backstop)."""
    names = [n for n in git("ls-files", "-z").decode().split("\0") if n]
    return [(n, git("show", f"HEAD:{n}")) for n in names]


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "pre-commit"
    try:
        entries = outgoing(sys.stdin.read()) if mode == "pre-push" else tracked() if mode == "all" else staged()
        sys.exit(scan(entries))
    except subprocess.CalledProcessError as e:
        print(f"secret guard: could not inspect the repository ({e}); blocking to be safe.", file=sys.stderr)
        sys.exit(1)
