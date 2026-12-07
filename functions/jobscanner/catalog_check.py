"""Verify every entry in the shared company catalog can still be read (run weekly in CI)."""
from __future__ import annotations

from datetime import datetime, timezone

from .adapters import ADAPTERS, Http
from .presets import load_catalog

# These readers list every open role, so an empty list just means the company isn't hiring right now.
# The others search by keyword, where zero results for "director" at a large firm means the reader broke.
FULL_LIST = {"greenhouse", "lever", "ashby", "smartrecruiters"}


def check(only: str | None = None, http: Http | None = None) -> dict:
    http = http or Http(delay=0.5)
    results = []
    for group in load_catalog():
        for c in group["companies"]:
            if only and only.lower() not in c["name"].lower():
                continue
            r = {"group": group["group"], "name": c["name"], "slug": c["slug"], "ats_type": c["ats_type"],
                 "board_url": c.get("board_url"), "postings": None, "ok": True, "error": "", "warning": ""}
            if c["ats_type"] != "manual":
                try:
                    r["postings"] = len(ADAPTERS[c["ats_type"]](http, c.get("config") or {}, ["director"], 1))
                    if r["postings"] == 0 and c["ats_type"] in FULL_LIST:
                        r["warning"] = "board is reachable but has no open roles"
                    elif r["postings"] == 0:
                        r["ok"], r["error"] = False, "reader returned no postings"
                except Exception as e:
                    r["ok"], r["error"] = False, f"{type(e).__name__}: {str(e)[:200]}"
            results.append(r)
    return {"checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "results": results}
