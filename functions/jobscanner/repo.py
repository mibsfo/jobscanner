"""Data access. All SQL lives here (portable across SQLite and Postgres), so another store such as
Firestore can replace this module later."""
from __future__ import annotations

import copy
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from . import defaults, regions as reg, salary
from .db import J, now, placeholders, tx
from .scoring import normalize_title, similar

STATUSES = ["to_review", "reviewed", "applied", "ignore_similar", "ignore_location", "ignore_company"]
IGNORE_KIND = {"ignore_similar": "similar", "ignore_location": "location", "ignore_company": "company"}
MAX_BULK = 1000
VIEWS = {
    "inbox": "j.status = 'to_review' AND j.suppressed_by IS NULL",
    "reviewed": "j.status = 'reviewed'",
    "applied": "j.status = 'applied'",
    "ignored": "(j.status LIKE 'ignore_%' OR j.suppressed_by IS NOT NULL)",
    "all": "j.suppressed_by IS NULL",
}


def _below_salary_sql() -> str:
    """SQL that is true for To Review roles under the salary floor (always false when the filter is off).
    Reviewed and Applied roles are never hidden by it."""
    fl = salary.floor(get_settings())
    if fl is None:
        return "1=0"
    top = "COALESCE(j.salary_max, j.salary_min)"
    return f"(j.status = 'to_review' AND {top} IS NOT NULL AND {top} < {int(fl)})"


def views() -> dict:
    below = _below_salary_sql()
    v = dict(VIEWS)
    v["inbox"] = f"{VIEWS['inbox']} AND NOT {below}"
    v["all"] = f"{VIEWS['all']} AND NOT {below}"
    v["ignored"] = f"({VIEWS['ignored']} OR {below})"
    return v
JOB_COLS = ("j.id, j.source_key, j.external_id, j.title, j.url, j.location, j.work_type, j.posted_text, j.score, "
            "j.match, j.reasons, j.status, j.status_changed_at, j.suppressed_by, j.notes, j.active, "
            "j.first_seen_at, j.last_seen_at, j.salary_min, j.salary_max, j.salary_text, j.regions, c.id AS c_id, c.slug AS c_slug, c.name AS c_name, c.category AS c_category")


def make_doc(r: dict) -> dict:
    """Normalized document stored in jobs.doc: the API response shape, and Firestore-ready."""
    return {
        "id": r["id"], "sourceKey": r["source_key"], "externalId": r["external_id"],
        "company": {"id": r["c_id"], "slug": r["c_slug"], "name": r["c_name"], "category": r["c_category"]},
        "title": r["title"], "url": r["url"], "location": r["location"], "workType": r["work_type"],
        "postedText": r["posted_text"], "score": r["score"], "match": r["match"], "reasons": r["reasons"] or [],
        "status": r["status"], "statusChangedAt": r["status_changed_at"], "suppressedBy": r["suppressed_by"],
        "notes": r["notes"], "active": bool(r["active"]), "firstSeenAt": r["first_seen_at"],
        "lastSeenAt": r["last_seen_at"],
        "regions": reg.decode(r.get("regions")),
        "salary": ({"min": r["salary_min"], "max": r["salary_max"], "text": r["salary_text"] or ""}
                   if r.get("salary_min") is not None or r.get("salary_max") is not None else None),
    }


def refresh_docs(con, where: str = "1=1", params: tuple = ()) -> None:
    rows = con.execute(f"SELECT {JOB_COLS} FROM jobs j JOIN companies c ON c.id = j.company_id WHERE {where}",
                       params).fetchall()
    for r in rows:
        con.execute("UPDATE jobs SET doc = ? WHERE id = ?", (J(make_doc(r)), r["id"]))


# --------------------------------------------------------------------------- settings
def get_settings() -> dict:
    with tx() as con:
        rows = {r["key"]: r["value"] for r in con.execute("SELECT key, value FROM settings")}
    out = copy.deepcopy(defaults.SETTINGS)
    for k, v in rows.items():
        out[k] = {**out[k], **v} if isinstance(out.get(k), dict) and isinstance(v, dict) else v
    return out


def _upsert_setting(con, key: str, value) -> None:
    con.execute("""INSERT INTO settings(key, value, updated_at) VALUES (?, ?, ?)
                   ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at""",
                (key, J(value), now()))


def put_setting(key: str, value: Any) -> None:
    if key not in defaults.SETTINGS:
        raise KeyError(key)
    _validate_setting(key, value)
    with tx() as con:
        _upsert_setting(con, key, value)
    if key == "locations":
        assign_regions(value)


def assign_regions(locations: dict | None = None, only_missing: bool = False) -> int:
    """(Re)compute jobs.regions from the locations-of-interest items. Returns rows updated."""
    compiled = reg.compile_items(locations if locations is not None else get_settings()["locations"])
    with tx() as con:
        where = "regions IS NULL" if only_missing else "1=1"
        rows = con.execute(f"SELECT id, location FROM jobs WHERE {where}").fetchall()
        for r in rows:
            con.execute("UPDATE jobs SET regions = ? WHERE id = ?", (reg.encode(reg.assign(r["location"] or "", compiled)), r["id"]))
        if rows:
            refresh_docs(con)
    return len(rows)


def _validate_setting(key, value):
    if key == "locations":
        for item in value.get("items", []):
            re.compile(item["pattern"])
    if key == "scoring":
        for k in ("seniority", "domain", "exclude"):
            for p in value[k]:
                re.compile(p)
        for b in value["bonus"]:
            re.compile(b["pattern"])
    if key == "salary":
        m, t = value.get("minimum", 0), value.get("tolerance_pct", 25)
        if not isinstance(m, (int, float)) or not 0 <= m <= 5_000_000:
            raise ValueError("Minimum salary must be a number between 0 and 5,000,000.")
        if not isinstance(t, (int, float)) or not 0 <= t <= 90:
            raise ValueError("Tolerance must be between 0 and 90 percent.")
    if key == "server":
        p = value.get("port")
        if p is not None and (type(p) is not int or not 1024 <= p <= 65535):
            raise ValueError("The port must be a number between 1024 and 65535.")
    if key == "schedule":
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value.get("time", "")):
            raise ValueError("Schedule time must be HH:MM (24-hour).")


def seed() -> None:
    """Store default settings that don't exist yet. Installs that already have companies skip the wizard."""
    with tx() as con:
        has_companies = con.execute("SELECT COUNT(*) AS n FROM companies").fetchone()["n"] > 0
        for key, val in defaults.SETTINGS.items():
            if key == "onboarding" and has_companies:
                val = {"completed": True}
            con.execute("INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT (key) DO NOTHING", (key, J(val)))


# --------------------------------------------------------------------------- companies
def list_companies() -> list[dict]:
    with tx() as con:
        return con.execute("""
          SELECT c.*,
                 SUM(CASE WHEN j.suppressed_by IS NULL AND j.status = 'to_review' THEN 1 ELSE 0 END) AS to_review,
                 COUNT(j.id) AS total_jobs
          FROM companies c LEFT JOIN jobs j ON j.company_id = c.id
          GROUP BY c.id ORDER BY c.category, c.name""").fetchall()


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def upsert_company(data: dict, company_id: int | None = None) -> dict:
    fields = ["slug", "name", "category", "ats_type", "config", "board_url", "enabled", "notes"]
    vals = {k: data[k] for k in fields if k in data}
    if "config" in vals:
        vals["config"] = J(vals["config"] or {})
    if not company_id and not vals.get("slug"):
        vals["slug"] = _slugify(vals["name"])
    with tx() as con:
        if company_id:
            sets = ", ".join(f"{k} = ?" for k in vals)
            con.execute(f"UPDATE companies SET {sets}, updated_at = ? WHERE id = ?", (*vals.values(), now(), company_id))
            refresh_docs(con, "j.company_id = ?", (company_id,))
            return con.execute("SELECT * FROM companies WHERE id = ?", (company_id,)).fetchone()
        return con.execute(f"INSERT INTO companies ({', '.join(vals)}) VALUES ({placeholders(len(vals))}) RETURNING *",
                           tuple(vals.values())).fetchone()


def delete_company(company_id: int) -> None:
    with tx() as con:
        con.execute("DELETE FROM companies WHERE id = ?", (company_id,))


def add_companies(con, companies: list[dict]) -> int:
    n = 0
    for c in companies:
        r = con.execute("""INSERT INTO companies (slug, name, category, ats_type, config, board_url)
                           VALUES (?, ?, ?, ?, ?, ?)
                           ON CONFLICT (slug) DO UPDATE SET enabled = ?, updated_at = ? RETURNING id""",
                        (c.get("slug") or _slugify(c["name"]), c["name"], c.get("category", "other"), c["ats_type"],
                         J(c.get("config") or {}), c.get("board_url"), True, now())).fetchone()
        n += bool(r)
    return n


def complete_onboarding(scoring: dict, locations: dict, work_types: dict, companies: list[dict]) -> dict:
    for key, val in (("scoring", scoring), ("locations", locations), ("work_types", work_types)):
        _validate_setting(key, val)
    with tx() as con:
        for key, val in (("scoring", scoring), ("locations", locations), ("work_types", work_types),
                         ("onboarding", {"completed": True})):
            _upsert_setting(con, key, val)
        n = add_companies(con, companies)
    return {"companies_added": n}


# --------------------------------------------------------------------------- jobs
def region_sql(region: str | None) -> tuple[str | None, list]:
    """WHERE clause for a region filter: a region name, "remote" or "other"."""
    if not region:
        return None, []
    if region == reg.REMOTE:
        return "j.work_type = 'remote'", []
    if region == reg.OTHER:
        return "(COALESCE(j.regions, '') = '' AND COALESCE(j.work_type, '') <> 'remote')", []
    # A region lists roles based there (hybrid, on-site or unstated); remote roles appear only under Remote.
    return "(j.regions LIKE ? AND COALESCE(j.work_type, '') <> 'remote')", [f"%|{region}|%"]


def list_jobs(view="inbox", match=None, work_type=None, company_id=None, q=None, new_days=None,
              sort="score", limit=500, region=None) -> dict:
    v = views()
    where, params = [v.get(view, v["inbox"])], []
    rsql, rparams = region_sql(region)
    if rsql:
        where.append(rsql); params += rparams
    if match:
        where.append(f"j.match IN ({placeholders(len(match))})"); params += match
    if work_type:
        where.append(f"j.work_type IN ({placeholders(len(work_type))})"); params += work_type
    if company_id:
        where.append("j.company_id = ?"); params.append(int(company_id))
    if q:
        where.append("(LOWER(j.title) LIKE ? OR LOWER(c.name) LIKE ? OR LOWER(j.location) LIKE ?)")
        params += [f"%{q.lower()}%"] * 3
    if new_days:
        where.append("j.first_seen_at >= ?"); params.append(_ago(days=int(new_days)))
    order = {"score": "j.score DESC, j.first_seen_at DESC", "newest": "j.first_seen_at DESC, j.score DESC",
             "company": "c.name, j.score DESC"}.get(sort, "j.score DESC")
    sql = (f"SELECT j.doc FROM jobs j JOIN companies c ON c.id = j.company_id WHERE {' AND '.join(where)} "
           f"ORDER BY {order} LIMIT ?")
    with tx() as con:
        jobs = [r["doc"] for r in con.execute(sql, (*params, limit))]
    return {"jobs": jobs, "counts": view_counts(region)}


def _ago(**kw) -> str:
    return (datetime.now(timezone.utc) - timedelta(**kw)).isoformat(timespec="seconds")


def view_counts(region: str | None = None) -> dict:
    """Counts per view (and for the region, when one is selected)."""
    below = _below_salary_sql()
    rsql, rparams = region_sql(region)
    parts = [f"SUM(CASE WHEN {cond} THEN 1 ELSE 0 END) AS v_{name}" for name, cond in views().items()]
    parts += [f"SUM(CASE WHEN j.first_seen_at >= ? AND j.suppressed_by IS NULL AND NOT {below} THEN 1 ELSE 0 END) AS new_today",
              f"SUM(CASE WHEN j.match = 'High' AND j.status = 'to_review' AND j.suppressed_by IS NULL AND NOT {below} "
              "THEN 1 ELSE 0 END) AS high_inbox"]
    with tx() as con:
        row = con.execute(f"SELECT {', '.join(parts)} FROM jobs j" + (f" WHERE {rsql}" if rsql else ""),
                          (_ago(days=1), *rparams)).fetchone()
    return {k.removeprefix("v_"): int(v or 0) for k, v in row.items()}


def get_job(job_id: int) -> dict | None:
    with tx() as con:
        r = con.execute("SELECT doc, raw FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return {**r["doc"], "raw": r["raw"]} if r else None


def update_job(job_id: int, status: str | None = None, notes: str | None = None) -> dict:
    with tx() as con:
        job = con.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not job:
            raise LookupError(job_id)
        if notes is not None:
            con.execute("UPDATE jobs SET notes = ? WHERE id = ?", (notes, job_id))
        rules = _set_statuses(con, [{"id": job_id, "status": status}])["rules"] if status else []
        refresh_docs(con, "j.id = ?", (job_id,))
        doc = con.execute("SELECT doc FROM jobs WHERE id = ?", (job_id,)).fetchone()["doc"]
    return {"job": doc, "rule": rules[0] if rules else None, "counts": view_counts()}


def update_jobs(changes: list[dict]) -> dict:
    """Change the status of many roles at once: all of them or, on an error, none. Unknown ids are skipped.
    `undo` in the result is the `changes` list that puts everything back."""
    if not isinstance(changes, list) or not 1 <= len(changes) <= MAX_BULK:
        raise ValueError(f"Send between 1 and {MAX_BULK} changes.")
    for c in changes:
        if not isinstance(c, dict) or type(c.get("id")) is not int or not isinstance(c.get("status"), str):
            raise ValueError("Each change needs an id and a status.")
    with tx() as con:
        out = _set_statuses(con, changes)
    return {"changed": len(out["undo"]), "hidden": out["hidden"], "undo": out["undo"],
            "paused": [r["label"] for r in out["rules"] if r["kind"] == "company"], "counts": view_counts()}


def _set_statuses(con, changes: list[dict]) -> dict:
    """Move roles to new statuses, keeping ignore rules in step. One rule covers all the roles it matches, so
    ignoring ten roles of one firm makes one rule. Returns the new rules, how many other roles they hid, and `undo`."""
    for c in changes:
        if c["status"] not in STATUSES:
            raise ValueError(f"bad status {c['status']}")
    want = {c["id"]: c for c in changes}
    fetch = lambda: {r["id"]: r for r in con.execute(
        f"SELECT * FROM jobs WHERE id IN ({placeholders(len(want))})", tuple(want)).fetchall()}
    before = fetch()
    rules_changed = False
    for jid, job in before.items():                              # leaving an ignore status: undo its rule
        if job["status"] in IGNORE_KIND and want[jid]["status"] != job["status"]:
            for r in con.execute("SELECT id FROM ignore_rules WHERE source_job_id = ? AND active = ?", (jid, True)).fetchall():
                _deactivate_rule(con, r["id"])
                rules_changed = True
    ts, active = now(), {r["id"]: r for r in active_rules(con)}
    moved = []
    current = fetch()                                            # undoing a rule can have moved some of them
    for jid in (i for i in want if i in current):
        job, status = current[jid], want[jid]["status"]
        if job["status"] == status:
            continue
        # A status chosen by hand beats a rule. Only undo hides a role again, if the rule is still there.
        by = want[jid].get("suppressed_by") if status == "to_review" else None
        con.execute("UPDATE jobs SET status = ?, status_changed_at = ?, suppressed_by = ? WHERE id = ?",
                    (status, ts, by if by in active else None, jid))
        con.execute("INSERT INTO status_history(job_id, from_status, to_status, changed_at) VALUES (?, ?, ?, ?)",
                    (jid, job["status"], status, ts))
        moved.append({**job, "status": status})
    rules, hidden = [], 0
    for job in moved:
        kind = IGNORE_KIND.get(job["status"])
        if kind and not any(_covers(r, job) for r in active.values() if r["kind"] == kind):
            rule, n = _create_rule(con, kind, job)
            active[rule["id"]] = rule
            rules.append(rule)
            hidden += n
    if rules or rules_changed:
        refresh_docs(con)
    elif moved:
        refresh_docs(con, f"j.id IN ({placeholders(len(moved))})", tuple(j["id"] for j in moved))
    undo = [{"id": i, "status": j["status"], "suppressed_by": j["suppressed_by"]} for i, j in before.items()
            if j["status"] != want[i]["status"]]
    return {"rules": rules, "hidden": hidden, "undo": undo}


# --------------------------------------------------------------------------- ignore rules
def _create_rule(con, kind: str, job: dict) -> tuple[dict, int]:
    company = con.execute("SELECT * FROM companies WHERE id = ?", (job["company_id"],)).fetchone()
    if kind == "company":
        pattern, label, company_id = None, company["name"], company["id"]
        con.execute("UPDATE companies SET enabled = ?, updated_at = ? WHERE id = ?", (False, now(), company["id"]))
    elif kind == "location":
        loc = (job["location"] or "").strip()
        pattern, label, company_id = loc, loc or "(blank location)", None
    else:
        pattern, label, company_id = job["title_norm"] or normalize_title(job["title"]), job["title"], None
    rule = con.execute("""INSERT INTO ignore_rules(kind, company_id, pattern, label, source_job_id, created_at)
                          VALUES (?, ?, ?, ?, ?, ?) RETURNING *""",
                       (kind, company_id, pattern, label, job["id"], now())).fetchone()
    return rule, _apply_rule(con, rule, exclude_job=job["id"])


def _covers(rule: dict, job: dict) -> bool:
    """Like rule_matches, but two blank locations also count as the same place."""
    if rule["kind"] == "location" and not rule["pattern"]:
        return not (job["location"] or "").strip()
    return rule_matches(rule, job["company_id"], job["location"], job["title_norm"] or normalize_title(job["title"]))


def rule_matches(rule: dict, company_id: int, location: str, title_norm: str) -> bool:
    if rule["kind"] == "company":
        return rule["company_id"] == company_id
    if rule["kind"] == "location":
        return bool(rule["pattern"]) and rule["pattern"].lower() in (location or "").lower()
    return similar(rule["pattern"] or "", title_norm)


def _apply_rule(con, rule: dict, exclude_job: int | None = None) -> int:
    rows = con.execute("""SELECT id, company_id, location, title_norm FROM jobs
                          WHERE status = 'to_review' AND suppressed_by IS NULL AND id <> ?""",
                       (exclude_job or 0,)).fetchall()
    ids = [r["id"] for r in rows if rule_matches(rule, r["company_id"], r["location"], r["title_norm"])]
    if ids:
        con.execute(f"UPDATE jobs SET suppressed_by = ? WHERE id IN ({placeholders(len(ids))})", (rule["id"], *ids))
    return len(ids)


def _deactivate_rule(con, rule_id: int) -> None:
    con.execute("UPDATE ignore_rules SET active = ? WHERE id = ?", (False, rule_id))
    rule = con.execute("SELECT * FROM ignore_rules WHERE id = ?", (rule_id,)).fetchone()
    con.execute("UPDATE jobs SET suppressed_by = NULL WHERE suppressed_by = ?", (rule_id,))
    if not rule:
        return
    # Roles ignored together share one rule, so they come back together, unless another rule still covers them.
    status, others = f"ignore_{rule['kind']}", [r for r in active_rules(con) if r["kind"] == rule["kind"]]
    for job in con.execute("SELECT * FROM jobs WHERE status = ? AND id <> ?", (status, rule["source_job_id"] or 0)).fetchall():
        if _covers(rule, job) and not any(r["source_job_id"] == job["id"] or _covers(r, job) for r in others):
            ts = now()
            con.execute("UPDATE jobs SET status = 'to_review', status_changed_at = ? WHERE id = ?", (ts, job["id"]))
            con.execute("INSERT INTO status_history(job_id, from_status, to_status, changed_at) VALUES (?, ?, 'to_review', ?)",
                        (job["id"], status, ts))
    if rule["kind"] == "company" and not any(r["company_id"] == rule["company_id"] for r in others):
        con.execute("UPDATE companies SET enabled = ? WHERE id = ?", (True, rule["company_id"]))


def list_rules() -> list[dict]:
    with tx() as con:
        return con.execute("""
          SELECT r.*, c.name AS company_name, (SELECT COUNT(*) FROM jobs WHERE suppressed_by = r.id) AS hidden
          FROM ignore_rules r LEFT JOIN companies c ON c.id = r.company_id
          WHERE r.active = ? ORDER BY r.created_at DESC""", (True,)).fetchall()


def delete_rule(rule_id: int) -> None:
    """Undo a learned rule: unhide its jobs and move the source job back to To Review."""
    with tx() as con:
        rule = con.execute("SELECT * FROM ignore_rules WHERE id = ?", (rule_id,)).fetchone()
        if not rule:
            raise LookupError(rule_id)
        _deactivate_rule(con, rule_id)
        if rule["source_job_id"]:
            con.execute("""UPDATE jobs SET status = 'to_review', status_changed_at = ?
                           WHERE id = ? AND status LIKE 'ignore_%'""", (now(), rule["source_job_id"]))
        refresh_docs(con)


def active_rules(con) -> list[dict]:
    return con.execute("SELECT * FROM ignore_rules WHERE active = ?", (True,)).fetchall()


# --------------------------------------------------------------------------- scan runs
def list_runs(limit: int = 30) -> list[dict]:
    with tx() as con:
        return con.execute("SELECT * FROM scan_runs ORDER BY started_at DESC LIMIT ?", (limit,)).fetchall()


def last_successful_run() -> dict | None:
    with tx() as con:
        return con.execute("""SELECT * FROM scan_runs WHERE state IN ('ok', 'partial')
                              ORDER BY started_at DESC LIMIT 1""").fetchone()
