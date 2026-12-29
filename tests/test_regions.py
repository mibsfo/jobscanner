from jobscanner import digest, presets, regions, repo
from jobscanner.adapters import ADAPTERS, Posting

from conftest import FakeResponse
from test_repo import COMPANIES, scan

LOCS = {"items": [
    {**presets.location_item("Washington, DC", ["Washington, DC", "McLean", "Reston"]), "region": "DC area"},
    {**presets.location_item("Maryland", ["Bethesda"]), "region": "DC area"},
    presets.location_item("Seattle–Tacoma", ["Seattle", "Tacoma", "Bellevue"]),
], "require_match": False}


def setup_regions():
    repo.complete_onboarding(presets.build_scoring(["exec-tech", "eng-mgmt"], [], presets.DEFAULT_EXCLUDE), LOCS,
                             repo.get_settings()["work_types"], COMPANIES)


def test_assign_and_names():
    c = regions.compile_items(LOCS)
    assert regions.names(LOCS) == ["DC area", "Seattle–Tacoma"]
    assert regions.assign("Reston, VA", c) == ["DC area"]
    assert regions.assign("Bethesda, MD", c) == ["DC area"]
    assert regions.assign("Seattle, WA; McLean, VA", c) == ["DC area", "Seattle–Tacoma"]
    assert regions.assign("Austin, TX", c) == [] and regions.encode([]) == ""
    assert regions.decode(regions.encode(["DC area", "Seattle–Tacoma"])) == ["DC area", "Seattle–Tacoma"]


def test_filter_by_region(db):
    setup_regions()
    scan("acme", [Posting("1", "VP of Engineering", "u1", "McLean, VA"),
                  Posting("2", "Director of Engineering", "u2", "Seattle, WA"),
                  Posting("3", "Head of Engineering", "u3", "Remote"),
                  Posting("4", "Director, Platform Engineering", "u4", "Austin, TX")])
    t = lambda r: {j["title"] for j in repo.list_jobs("inbox", region=r)["jobs"]}
    assert t("DC area") == {"VP of Engineering"}
    assert t("Seattle–Tacoma") == {"Director of Engineering"}
    assert t("remote") == {"Head of Engineering"}
    assert t("other") == {"Director, Platform Engineering"}
    assert len(t(None)) == 4
    scan("globex", [Posting("7", "VP of Engineering, Cloud", "u7", "Seattle, WA (Remote)")])
    assert "VP of Engineering, Cloud" not in t("Seattle–Tacoma") and "VP of Engineering, Cloud" in t("remote")
    assert repo.list_jobs("inbox", region="Seattle–Tacoma")["counts"]["inbox"] == 1
    assert repo.list_jobs("inbox", region="DC area")["jobs"][0]["regions"] == ["DC area"]


def test_changing_locations_reassigns_regions(db):
    setup_regions()
    scan("acme", [Posting("4", "Director, Platform Engineering", "u4", "Austin, TX")])
    assert repo.list_jobs("inbox", region="other")["jobs"]
    locs = {**LOCS, "items": LOCS["items"] + [{**presets.location_item("Austin", ["Austin"]), "region": "Texas"}]}
    repo.put_setting("locations", locs)
    assert [j["title"] for j in repo.list_jobs("inbox", region="Texas")["jobs"]] == ["Director, Platform Engineering"]


def test_backfill_missing_regions(db):
    setup_regions()
    scan("acme", [Posting("2", "Director of Engineering", "u2", "Seattle, WA")])
    from jobscanner.db import tx
    with tx() as con:
        con.execute("UPDATE jobs SET regions = NULL")
    assert repo.assign_regions(only_missing=True) == 1
    assert repo.list_jobs("inbox", region="Seattle–Tacoma")["jobs"]


def test_digest_sections():
    jobs = [
        {"company": "A", "title": "VP Eng", "url": "https://x/1", "location": "McLean, VA", "match": "High", "score": 9, "regions": ["DC area"]},
        {"company": "B", "title": "Dir Eng", "url": "https://x/2", "location": "Seattle", "match": "Medium", "score": 6, "regions": ["Seattle–Tacoma"]},
        {"company": "C", "title": "CTO", "url": "https://x/3", "location": "Seattle; Washington, DC", "match": "High", "score": 9,
         "regions": ["DC area", "Seattle–Tacoma"]},
        {"company": "D", "title": "Head", "url": "https://x/4", "location": "Remote", "work_type": "remote", "match": "Low", "score": 4, "regions": []},
        {"company": "E", "title": "Dir", "url": "https://x/5", "location": "Austin", "match": "Low", "score": 4, "regions": []},
    ]
    order = ["Seattle–Tacoma", "DC area"]
    secs = digest.group_by_region(jobs, order)
    assert [t for t, _ in secs] == ["Seattle–Tacoma", "DC area", "Several regions", "Remote", "Other locations"]
    _, text, body = digest.render(jobs, {}, None, order)
    assert body.index("Seattle–Tacoma") < body.index("DC area") < body.index("Several regions")
    assert "== Remote (1) ==" in text and "<table" not in body


def test_workday_brand_filter(fake_http):
    posts = {"total": 3, "jobPostings": [
        {"title": "Oliver Wyman - Partner, Digital", "externalPath": "/job/NY/x_R1", "locationsText": "New York"},
        {"title": "Mercer - Principal", "externalPath": "/job/NY/y_R2", "locationsText": "New York"},
        {"title": "Oliver Wyman : Director", "externalPath": "/job/SEA/z_R3", "locationsText": "Seattle"}]}
    seen = []

    class Http:
        def post(self, url, json=None, headers=None):
            seen.append(json["searchText"])
            return FakeResponse(posts)

    cfg = {"host": "mmc.wd1.myworkdayjobs.com", "tenant": "mmc", "site": "MMC", "search_prefix": "Oliver Wyman",
           "title_regex": "Oliver Wyman", "search_keywords": ["partner"]}
    jobs = ADAPTERS["workday"](Http(), cfg, ["ignored"], 1)
    assert seen == ["Oliver Wyman partner"]
    assert sorted(j.external_id for j in jobs) == ["R1", "R3"]
