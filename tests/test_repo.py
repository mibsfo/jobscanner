import re

import pytest

from jobscanner import presets, repo
from jobscanner.adapters import Posting
from jobscanner.db import tx
from jobscanner.scanner import recently_scanned, store
from jobscanner.scoring import Scorer

COMPANIES = [
    {"slug": "acme", "name": "Acme", "category": "other", "ats_type": "greenhouse", "config": {"slug": "acme"}},
    {"slug": "globex", "name": "Globex", "category": "other", "ats_type": "lever", "config": {"slug": "globex"}},
]


def onboard():
    return repo.complete_onboarding(
        presets.build_scoring(["exec-tech", "eng-mgmt"], [], presets.DEFAULT_EXCLUDE),
        {"items": [presets.location_item("DC", ["Washington"])], "require_match": False},
        repo.get_settings()["work_types"], COMPANIES)


def scan(company_slug, postings):
    company = next(c for c in repo.list_companies() if c["slug"] == company_slug)
    sc = Scorer(repo.get_settings())
    with tx() as con:
        rules = repo.active_rules(con)
    kept = [(p, sc.score(p.title, p.location)) for p in postings]
    return store(company, [k for k in kept if k[1].keep], rules)


def ids(view="inbox"):
    return {j["title"] for j in repo.list_jobs(view)["jobs"]}


def test_fresh_install_needs_wizard(db):
    s = repo.get_settings()
    assert s["onboarding"]["completed"] is False and s["schedule"]["time"] == "07:47"


def test_onboarding_and_store(db):
    assert onboard()["companies_added"] == 2
    assert repo.get_settings()["onboarding"]["completed"] is True
    new = scan("acme", [Posting("1", "VP of Engineering", "u1", "Washington, DC"),
                        Posting("2", "Director of Engineering", "u2", "Remote"),
                        Posting("3", "Senior Tax Director", "u3", "Remote")])
    assert {n["title"] for n in new} == {"VP of Engineering", "Director of Engineering"}
    jobs = repo.list_jobs("inbox")["jobs"]
    assert jobs[0]["match"] in ("High", "Medium") and jobs[0]["company"]["name"] == "Acme"
    # second scan: same roles are not new; a missing one goes inactive
    assert scan("acme", [Posting("1", "VP of Engineering", "u1", "Washington, DC")]) == []
    inactive = [j for j in repo.list_jobs("all")["jobs"] if not j["active"]]
    assert [j["title"] for j in inactive] == ["Director of Engineering"]


def test_filters_and_counts(db):
    onboard()
    scan("acme", [Posting("1", "VP of Engineering", "u1", "Washington, DC"),
                  Posting("2", "Director, Platform Engineering", "u2", "Austin, TX")])
    assert ids() == {"VP of Engineering", "Director, Platform Engineering"}
    assert {j["title"] for j in repo.list_jobs("inbox", q="austin")["jobs"]} == {"Director, Platform Engineering"}
    assert repo.view_counts()["inbox"] == 2


def test_ignore_company_and_undo(db):
    onboard()
    scan("acme", [Posting("1", "VP of Engineering", "u1", "DC"), Posting("2", "Director of Engineering", "u2", "DC")])
    scan("globex", [Posting("9", "Head of Engineering", "u9", "Remote")])
    acme_job = next(j for j in repo.list_jobs("inbox")["jobs"] if j["title"] == "VP of Engineering")
    out = repo.update_job(acme_job["id"], "ignore_company")
    assert out["rule"]["kind"] == "company" and ids() == {"Head of Engineering"}
    assert not next(c for c in repo.list_companies() if c["slug"] == "acme")["enabled"]
    repo.update_job(acme_job["id"], "to_review")                      # undo by changing status
    assert len(ids()) == 3 and next(c for c in repo.list_companies() if c["slug"] == "acme")["enabled"]


def test_ignore_similar_applies_to_future_scans(db):
    onboard()
    scan("acme", [Posting("1", "Director of Engineering, Platform", "u1", "DC")])
    job = repo.list_jobs("inbox")["jobs"][0]
    repo.update_job(job["id"], "ignore_similar")
    new = scan("globex", [Posting("9", "Platform Engineering Director", "u9", "Remote")])
    assert new == [] and ids() == set()
    assert repo.list_rules()[0]["hidden"] == 1
    repo.delete_rule(repo.list_rules()[0]["id"])                          # undo via Settings
    assert len(ids()) == 2


def test_ignore_location_spares_reviewed_and_applied(db):
    onboard()
    scan("acme", [Posting("1", "VP of Engineering", "u1", "Austin, TX"), Posting("2", "Director of Engineering", "u2", "Austin, TX"),
                  Posting("3", "Head of Engineering", "u3", "Austin, TX")])
    jobs = {j["title"]: j for j in repo.list_jobs("inbox")["jobs"]}
    repo.update_job(jobs["Head of Engineering"]["id"], "applied")
    repo.update_job(jobs["VP of Engineering"]["id"], "ignore_location")
    assert ids() == set() and ids("applied") == {"Head of Engineering"}
    assert repo.view_counts()["ignored"] == 2


def test_settings_validation(db):
    with pytest.raises((ValueError, re.error)):
        repo.put_setting("locations", {"items": [{"label": "x", "pattern": "(", "bonus": 1}]})
    with pytest.raises(ValueError):
        repo.put_setting("schedule", {"time": "25:00", "builtin": False, "min_hours_between": 20})
    with pytest.raises(KeyError):
        repo.put_setting("nope", {})


def test_recent_scan_guard(db):
    assert not recently_scanned(20)
    from jobscanner.db import J, now
    with tx() as con:
        con.execute("INSERT INTO scan_runs(trigger, started_at, state, totals) VALUES (?, ?, ?, ?)", ("cron", now(), "ok", J({})))
    assert recently_scanned(20)


def _bulk_setup():
    onboard()
    scan("acme", [Posting("1", "VP of Engineering", "u1", "Austin, TX"), Posting("2", "Director of Engineering", "u2", "Boston, MA"),
                  Posting("3", "Head of Platform Engineering", "u3", "Boston, MA")])
    scan("globex", [Posting("9", "Chief Technology Officer", "u9", "Austin, TX"), Posting("8", "VP Software", "u8", "Remote")])
    return {j["title"]: j["id"] for j in repo.list_jobs("inbox")["jobs"]}


def _bulk(ids_, status):
    return repo.update_jobs([{"id": i, "status": status} for i in ids_])


def _snapshot():
    with tx() as con:
        return con.execute("SELECT id, status, suppressed_by FROM jobs ORDER BY id").fetchall()


def _enabled(slug):
    return next(c for c in repo.list_companies() if c["slug"] == slug)["enabled"]


def test_bulk_status_and_undo(db):
    j = _bulk_setup()
    before = _snapshot()
    out = _bulk([j["VP of Engineering"], j["VP Software"], 9999], "reviewed")
    assert out["changed"] == 2 and out["hidden"] == 0 and out["paused"] == [] and out["counts"]["reviewed"] == 2
    assert ids("reviewed") == {"VP of Engineering", "VP Software"}
    assert _bulk([j["VP Software"]], "reviewed")["changed"] == 0
    repo.update_jobs(out["undo"])
    assert _snapshot() == before and len(ids()) == 5


def test_bulk_ignore_company_makes_one_rule_per_firm(db):
    j = _bulk_setup()
    repo.update_job(j["Head of Platform Engineering"], "applied")
    before = _snapshot()
    out = _bulk([j["VP of Engineering"], j["Director of Engineering"], j["Chief Technology Officer"]], "ignore_company")
    assert sorted(out["paused"]) == ["Acme", "Globex"] and out["hidden"] == 1 and len(repo.list_rules()) == 2
    assert ids() == set() and ids("applied") == {"Head of Platform Engineering"} and not _enabled("acme")
    repo.update_jobs(out["undo"])
    assert _snapshot() == before and repo.list_rules() == [] and _enabled("acme") and _enabled("globex")


def test_removing_a_shared_rule_restores_every_role(db):
    j = _bulk_setup()
    _bulk([j["Director of Engineering"], j["Head of Platform Engineering"]], "ignore_location")
    assert len(repo.list_rules()) == 1 and len(ids()) == 3
    repo.delete_rule(repo.list_rules()[0]["id"])
    assert len(ids()) == 5


def test_bulk_from_ignored_shows_hidden_roles_again_and_undo_hides_them(db):
    j = _bulk_setup()
    repo.update_job(j["VP of Engineering"], "ignore_company")
    before = _snapshot()
    out = _bulk([j["Director of Engineering"], j["Head of Platform Engineering"]], "applied")
    assert len(ids("applied")) == 2 and ids("ignored") == {"VP of Engineering"}
    repo.update_jobs(out["undo"])
    assert _snapshot() == before and len(ids("ignored")) == 3


def test_bulk_is_all_or_nothing(db):
    j = _bulk_setup()
    before = _snapshot()
    for bad in ([], None, [{"id": "1", "status": "applied"}], [{"id": 1}], [{"id": 1, "status": "applied"}] * 1001,
                [{"id": j["VP Software"], "status": "applied"}, {"id": j["VP of Engineering"], "status": "nope"}]):
        with pytest.raises(ValueError):
            repo.update_jobs(bad)
    assert _snapshot() == before
