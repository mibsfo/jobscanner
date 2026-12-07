"""Import history from the original single-file SQLite scanner (data/seen.db).

    jobscanner import-v0 /path/to/seen.db

Companies are matched by name, so add them first (setup wizard or Settings).
"""
from __future__ import annotations

import re
import sqlite3

from . import repo
from .db import J, migrate, tx
from .scoring import Scorer, match_label, normalize_title


def import_sqlite(path: str) -> int:
    migrate()
    repo.seed()
    scorer = Scorer(repo.get_settings())
    src = sqlite3.connect(path)
    src.row_factory = sqlite3.Row
    n, skipped = 0, {}
    with tx() as con:
        by_name = {c["name"].lower(): c for c in con.execute("SELECT * FROM companies").fetchall()}
        for r in src.execute("SELECT * FROM jobs"):
            company = by_name.get(re.sub(r"\s*\(.*\)$", "", r["company"]).strip().lower())
            if not company:
                skipped[r["company"]] = skipped.get(r["company"], 0) + 1
                continue
            ext = r["key"].split("|", 1)[1]
            key = f"{company['slug']}|{ext}"
            if con.execute("SELECT 1 FROM jobs WHERE source_key = ?", (key,)).fetchone():
                continue
            res = scorer.score(r["title"], r["location"] or "")
            score = res.score or int(r["score"] or 0)
            con.execute("""INSERT INTO jobs (source_key, company_id, external_id, title, title_norm, url, location,
                             work_type, score, match, reasons, first_seen_at, last_seen_at, raw)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (key, company["id"], ext, r["title"], normalize_title(r["title"]), r["url"], r["location"] or "",
                         res.work_type, score, match_label(score, scorer.thresholds), J(res.reasons),
                         f"{r['first_seen']}T00:00:00+00:00", f"{r['last_seen']}T00:00:00+00:00", J({"legacy": dict(r)})))
            n += 1
        repo.refresh_docs(con)
    print(f"imported {n} jobs")
    for name, k in skipped.items():
        print(f"  skipped {k} from {name} (add the company first)")
    return n
