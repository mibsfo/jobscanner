"""Run a scan: fetch every enabled company, score, upsert, apply learned ignore rules, notify."""
from __future__ import annotations

import html
import os
import smtplib
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from . import repo
from .adapters import ADAPTERS, Http
from .db import J, now, placeholders, tx
from . import salary as pay
from .scoring import Scorer, normalize_title


def recently_scanned(hours: float) -> bool:
    last = repo.last_successful_run()
    if not last:
        return False
    started = datetime.fromisoformat(str(last["started_at"]).replace("Z", "+00:00"))
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - started < timedelta(hours=hours)


def run_scan(trigger: str = "cron", only: str | None = None, dry_run: bool = False, log=print) -> dict:
    settings = repo.get_settings()
    if trigger in ("cron", "schedule") and not only and not dry_run:
        hours = float(settings["schedule"].get("min_hours_between", 20))
        if recently_scanned(hours):
            log(f"Skipped: a scan already succeeded in the last {hours:g} hours.")
            return {"skipped": True}
    scorer = Scorer(settings)
    sc = settings["scoring"]
    http = Http(float(sc.get("request_delay", 0.6)))
    with tx() as con:
        companies = con.execute("SELECT * FROM companies WHERE enabled = ? AND ats_type <> 'manual' ORDER BY name",
                                (True,)).fetchall()
        rules = repo.active_rules(con)
        run_id = None if dry_run else con.execute(
            "INSERT INTO scan_runs(trigger, started_at) VALUES (?, ?) RETURNING id", (trigger, now())).fetchone()["id"]

    per_source, errors, new_jobs, total_postings, total_matches = [], {}, [], 0, 0
    for c in companies:
        if only and only.lower() not in c["name"].lower():
            continue
        try:
            postings = ADAPTERS[c["ats_type"]](http, c["config"] or {}, sc["keywords"], int(sc.get("max_pages", 3)))
        except Exception as e:  # keep going; report per source
            msg = f"{type(e).__name__}: {str(e)[:200]}"
            errors[c["name"]] = msg
            per_source.append({"company": c["name"], "postings": 0, "matches": 0, "error": msg})
            log(f"{c['name']:<22} ERROR {msg}")
            continue
        kept = []
        for p in postings:
            hint = p.raw.get("remoteType", "") if isinstance(p.raw, dict) else ""
            res = scorer.score(p.title, p.location, hint)
            if res.keep:
                if p.salary is None:
                    p.salary = pay.from_raw(p.raw)
                kept.append((p, res))
        total_postings += len(postings)
        total_matches += len(kept)
        per_source.append({"company": c["name"], "postings": len(postings), "matches": len(kept), "error": None})
        log(f"{c['name']:<22} {len(postings):>4} postings {len(kept):>3} matches")
        if dry_run:
            for p, r in sorted(kept, key=lambda x: -x[1].score)[:10]:
                log(f"    [{r.match} {r.score}] {p.title} | {p.location} | {r.work_type} | {pay.label(p.salary) or 'pay not stated'}")
            continue
        new_jobs += store(c, kept, rules, pay.floor(settings))

    summary = {"postings": total_postings, "matches": total_matches, "new": len(new_jobs)}
    if not dry_run:
        state = "ok" if not errors else ("failed" if len(errors) == len(per_source) else "partial")
        with tx() as con:
            con.execute("""UPDATE scan_runs SET finished_at = ?, state = ?, totals = ?, per_source = ?, errors = ?
                           WHERE id = ?""", (now(), state, J(summary), J(per_source), J(errors), run_id))
        notify(new_jobs, errors)
    log(f"\n{summary['new']} new / {summary['matches']} matches / {summary['postings']} postings")
    return {"run_id": run_id, **summary, "errors": errors}


def store(company: dict, kept: list, rules: list[dict], salary_floor: int | None = None) -> list[dict]:
    """Upsert matches for one company; mark its unseen jobs inactive. Returns newly inserted, visible jobs."""
    new, ts = [], now()
    with tx() as con:
        seen_keys = []
        for p, r in kept:
            key = f"{company['slug']}|{p.external_id or p.url}"
            seen_keys.append(key)
            tnorm = normalize_title(p.title)
            sal = p.salary or {}
            smin, smax, stext = sal.get("min"), sal.get("max"), sal.get("text")
            existing = con.execute("SELECT id FROM jobs WHERE source_key = ?", (key,)).fetchone()
            if existing:
                con.execute("""UPDATE jobs SET title = ?, title_norm = ?, url = ?, location = ?, work_type = ?,
                                 posted_text = ?, score = ?, match = ?, reasons = ?, raw = ?, active = ?, last_seen_at = ?,
                                 salary_min = ?, salary_max = ?, salary_text = ?
                               WHERE id = ?""",
                            (p.title, tnorm, p.url, p.location, r.work_type, p.posted_text, r.score, r.match,
                             J(r.reasons), J(p.raw), True, ts, smin, smax, stext, existing["id"]))
                continue
            suppress = next((rule["id"] for rule in rules
                             if repo.rule_matches(rule, company["id"], p.location, tnorm)), None)
            con.execute("""INSERT INTO jobs (source_key, company_id, external_id, title, title_norm, url, location,
                             work_type, posted_text, score, match, reasons, suppressed_by, raw, first_seen_at, last_seen_at,
                             salary_min, salary_max, salary_text)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (key, company["id"], p.external_id, p.title, tnorm, p.url, p.location, r.work_type,
                         p.posted_text, r.score, r.match, J(r.reasons), suppress, J(p.raw), ts, ts, smin, smax, stext))
            if suppress is None and not pay.below(p.salary, salary_floor):
                new.append({"company": company["name"], "title": p.title, "url": p.url, "location": p.location,
                            "match": r.match, "score": r.score})
        if seen_keys:
            con.execute(f"UPDATE jobs SET active = ? WHERE company_id = ? AND source_key NOT IN ({placeholders(len(seen_keys))})",
                        (False, company["id"], *seen_keys))
        else:
            con.execute("UPDATE jobs SET active = ? WHERE company_id = ?", (False, company["id"]))
        repo.refresh_docs(con, "j.company_id = ?", (company["id"],))
    return new


# --------------------------------------------------------------------------- notifications
def notify(new_jobs: list[dict], errors: dict) -> None:
    if not new_jobs and not errors:
        return
    if sys.platform == "darwin" and new_jobs:
        subprocess.run(["osascript", "-e", f'display notification "{len(new_jobs)} new role(s)" '
                        'with title "JobScanner"'], check=False, capture_output=True)
    env = {k: os.environ.get(k) for k in ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASS", "DIGEST_TO",
                                          "DIGEST_FROM", "JOBSCANNER_URL")}
    if not (env["SMTP_HOST"] and env["DIGEST_TO"]):
        return
    order = {"High": 0, "Medium": 1, "Low": 2}
    rows = "".join(
        f"<tr><td>{j['match']}</td><td>{html.escape(j['company'])}</td><td><a rel='noreferrer' href='{html.escape(j['url'])}'>"
        f"{html.escape(j['title'])}</a></td><td>{html.escape(j['location'] or '')}</td></tr>"
        for j in sorted(new_jobs, key=lambda j: (order[j["match"]], -j["score"])))
    errs = "".join(f"<li>{html.escape(k)}: {html.escape(v)}</li>" for k, v in errors.items())
    link = f"<p><a href='{env['JOBSCANNER_URL']}'>Open JobScanner</a></p>" if env["JOBSCANNER_URL"] else ""
    body = (f"<h3>{len(new_jobs)} new role(s)</h3>{link}<table cellpadding=6>{rows}</table>"
            + (f"<h4>Sources that failed</h4><ul>{errs}</ul>" if errs else ""))
    msg = EmailMessage()
    msg["Subject"] = f"JobScanner: {len(new_jobs)} new role(s)"
    msg["To"], msg["From"] = env["DIGEST_TO"], env["DIGEST_FROM"] or env["SMTP_USER"]
    msg.set_content("\n".join(f"[{j['match']}] {j['company']}: {j['title']} {j['url']}" for j in new_jobs))
    msg.add_alternative(body, subtype="html")
    try:
        with smtplib.SMTP(env["SMTP_HOST"], int(env["SMTP_PORT"] or 587), timeout=30) as s:
            s.starttls()
            if env["SMTP_USER"]:
                s.login(env["SMTP_USER"], env["SMTP_PASS"] or "")
            s.send_message(msg)
    except Exception as e:
        print(f"email failed: {e}")
