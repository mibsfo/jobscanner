import pytest

from jobscanner import repo, salary
from jobscanner.adapters import ADAPTERS, Posting

from conftest import fixture
from test_repo import onboard, scan


@pytest.mark.parametrize("text,lo,hi", [
    ("Pay range: $150,000 - $200,000 per year", 150000, 200000),
    ("Salary $180K–$240K plus bonus", 180000, 240000),
    ("USD 120,000 to 160,000", 120000, 160000),
    ("$95/hr", 197600, 197600),
    ("$70 - $90 per hour", 145600, 187200),
    ("NY: $200,000-$250,000; CO: $170,000-$210,000", 170000, 250000),
    ("<p>The range is $210,000 &ndash; $260,000.</p>", 210000, 260000),
])
def test_parse(text, lo, hi):
    s = salary.parse(text)
    assert (s["min"], s["max"]) == (lo, hi)


@pytest.mark.parametrize("text", ["", "Join 15,000 colleagues", "401(k) match up to $5,000", "Competitive pay"])
def test_parse_ignores_non_salary(text):
    assert salary.parse(text) is None


def test_floor_and_below():
    assert salary.floor({"salary": {"minimum": 0}}) is None
    fl = salary.floor({"salary": {"minimum": 200000, "tolerance_pct": 25}})
    assert fl == 150000
    assert salary.below({"min": 120000, "max": 149000}, fl)
    assert not salary.below({"min": 120000, "max": 150000}, fl)       # top of range counts
    assert not salary.below(None, fl)                                   # pay not stated: keep


def test_readers_extract_pay(fake_http):
    http = fake_http({"boards-api.greenhouse.io": fixture("greenhouse.json"), "api.lever.co": fixture("lever.json"),
                      "api.ashbyhq.com": fixture("ashby.json")})
    gh = ADAPTERS["greenhouse"](http, {"slug": "acmeco"}, ["director"], 1)
    assert (gh[0].salary["min"], gh[0].salary["max"]) == (210000, 260000) and "content" not in gh[0].raw
    assert gh[1].salary is None
    lv = ADAPTERS["lever"](http, {"slug": "acme"}, ["x"], 1)
    assert lv[0].salary["max"] == 230000
    ab = ADAPTERS["ashby"](http, {"slug": "acme"}, ["x"], 1)
    assert (ab[0].salary["min"], ab[0].salary["max"]) == (190000, 240000)


def test_salary_filter_hides_and_restores(db):
    onboard()
    jobs = [Posting("1", "VP of Engineering", "u1", "DC", salary={"min": 120000, "max": 140000, "text": "$120K-$140K"}),
            Posting("2", "Director of Engineering", "u2", "DC", salary={"min": 160000, "max": 190000, "text": ""}),
            Posting("3", "Head of Engineering", "u3", "DC")]
    repo.put_setting("salary", {"minimum": 200000, "tolerance_pct": 25})
    scan("acme", jobs)
    titles = lambda v="inbox": {j["title"] for j in repo.list_jobs(v)["jobs"]}
    assert titles() == {"Director of Engineering", "Head of Engineering"}
    assert "VP of Engineering" in titles("ignored") and repo.view_counts()["ignored"] == 1
    assert repo.view_counts()["new_today"] == 2
    vp = next(j for j in repo.list_jobs("ignored")["jobs"] if j["title"] == "VP of Engineering")
    assert vp["salary"]["max"] == 140000
    repo.update_job(vp["id"], "reviewed")                              # reviewed roles are never hidden
    assert "VP of Engineering" in titles("reviewed")
    repo.update_job(vp["id"], "to_review")
    repo.put_setting("salary", {"minimum": 0, "tolerance_pct": 25})    # off: everything back
    assert len(titles()) == 3


def test_new_role_alerts_skip_low_pay(db):
    from jobscanner.scanner import store
    from jobscanner.scoring import Scorer
    onboard()
    c = next(x for x in repo.list_companies() if x["slug"] == "acme")
    sc = Scorer(repo.get_settings())
    posts = [Posting("1", "VP of Engineering", "u1", "DC", salary={"min": 100000, "max": 120000, "text": ""}),
             Posting("2", "Director of Engineering", "u2", "DC")]
    new = store(c, [(p, sc.score(p.title, p.location)) for p in posts], [], salary_floor=150000)
    assert [n["title"] for n in new] == ["Director of Engineering"]


def test_salary_setting_validation(db):
    with pytest.raises(ValueError):
        repo.put_setting("salary", {"minimum": -1, "tolerance_pct": 25})
    with pytest.raises(ValueError):
        repo.put_setting("salary", {"minimum": 200000, "tolerance_pct": 95})
