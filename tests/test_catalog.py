import json

from jobscanner import config
from jobscanner.adapters import ADAPTERS

REQUIRED = {"greenhouse": {"slug"}, "lever": {"slug"}, "ashby": {"slug"}, "smartrecruiters": {"company"},
            "workday": {"host", "tenant", "site"}, "icims": {"subdomain"}, "avature": {"base"},
            "oracle": {"host", "site"}}


def test_catalog_is_valid():
    data = json.loads(config.CATALOG_FILE.read_text())
    slugs = set()
    for g in data["groups"]:
        assert g["group"] and g["companies"]
        for c in g["companies"]:
            assert c["slug"] not in slugs, f"duplicate slug {c['slug']}"
            slugs.add(c["slug"])
            assert c["ats_type"] in ADAPTERS or c["ats_type"] == "manual", c
            assert REQUIRED.get(c["ats_type"], set()) <= set(c["config"]), c
            assert c["board_url"].startswith("https://"), c


def test_catalog_check_empty_board_is_a_warning(monkeypatch):
    from jobscanner import adapters, catalog_check
    monkeypatch.setitem(adapters.ADAPTERS, "greenhouse", lambda *a: [])
    monkeypatch.setitem(adapters.ADAPTERS, "workday", lambda *a: [])
    rep = {r["slug"]: r for r in catalog_check.check(http=object())["results"]}
    gh = next(r for r in rep.values() if r["ats_type"] == "greenhouse")
    wd = next(r for r in rep.values() if r["ats_type"] == "workday")
    assert gh["ok"] and gh["warning"] and not wd["ok"]
    assert rep["bain"]["ats_type"] == "manual" and rep["bain"]["ok"]
