from conftest import fixture

from jobscanner import adapters


def run(name, cfg, routes, fake_http):
    return adapters.ADAPTERS[name](fake_http(routes), cfg, ["director"], 1)


def test_greenhouse(fake_http):
    jobs = run("greenhouse", {"slug": "acmeco"}, {"boards-api.greenhouse.io": fixture("greenhouse.json")}, fake_http)
    assert [j.external_id for j in jobs] == ["101", "102", "103"] and jobs[0].location == "Washington, DC"


def test_lever_and_ashby(fake_http):
    lv = run("lever", {"slug": "acme"}, {"api.lever.co": fixture("lever.json")}, fake_http)
    assert lv[0].title == "Head of Product" and "hybrid" in lv[0].location
    ab = run("ashby", {"slug": "acme"}, {"api.ashbyhq.com": fixture("ashby.json")}, fake_http)
    assert [j.title for j in ab] == ["Principal Engineer"] and "Remote" in ab[0].location


def test_smartrecruiters(fake_http):
    jobs = run("smartrecruiters", {"company": "Acme"}, {"api.smartrecruiters.com": fixture("smartrecruiters.json")}, fake_http)
    assert jobs[0].url == "https://jobs.smartrecruiters.com/Acme/744000164793960"
    assert "Hybrid" in jobs[0].location and "customField" not in jobs[0].raw


def test_workday(fake_http):
    jobs = run("workday", {"host": "bah.wd1.myworkdayjobs.com", "tenant": "bah", "site": "BAH_Jobs"},
               {"/wday/cxs/bah/BAH_Jobs/jobs": fixture("workday.json")}, fake_http)
    assert jobs[0].url == "https://bah.wd1.myworkdayjobs.com/BAH_Jobs/job/Washington-DC/AI-Deployment-Lead_R0246677"
    assert jobs[0].external_id == "R0246677"


def test_html_readers(fake_http):
    kp = run("kpmg", {}, {"kpmguscareers.com": fixture("kpmg.html")}, fake_http)
    assert {j.external_id for j in kp} == {"139730", "138059"}
    ic = run("icims", {"subdomain": "careers-steampunk"}, {"icims.com": fixture("icims.html")}, fake_http)
    assert ic[0].title == "Director of Software Modernization"
    bc = run("bcg", {}, {"careers.bcg.com": fixture("bcg.html")}, fake_http)
    assert [j.external_id for j in bc] == ["55947"]                        # non-US dropped
    av = run("avature", {"base": "https://apply.deloitte.com/en_US/careers"}, {"SearchJobs": fixture("avature.html")}, fake_http)
    assert av[0].external_id == "360725" and av[0].location == "Multiple Locations"


def test_avature_mantech_paging_and_fields(fake_http):
    from jobscanner.adapters import ADAPTERS
    http = fake_http({"jobOffset=0": fixture("avature_mantech_p1.html"), "jobOffset=6": fixture("avature_mantech_p2.html")})
    cfg = {"base": "https://careers.mantech.com/en_US/careers", "search_keywords": ["director"], "max_pages": 20}
    jobs = {j.external_id: j for j in ADAPTERS["avature"](http, cfg, ["ignored", "also ignored"], 3)}
    assert len(http.calls) == 2 and all("/SearchJobs/director?" in u for u in http.calls)   # own keywords, 2 pages
    assert len(jobs) == 8
    j = jobs["67370"]
    assert j.title == "Executive Director, Solution Integration"
    assert j.url == "https://careers.mantech.com/en_US/careers/JobDetail/Executive-Director-Solution-Integration/67370"
    assert (j.location, j.posted_text, j.raw["remoteType"], j.raw["req"]) == ("VA-Herndon", "2026-12-02", "Hybrid", "R72329")
    assert jobs["66001"].url.startswith("https://careers.mantech.com/en_US/careers/JobDetail/")
    assert jobs["1"].posted_text == "2026-01-02" and jobs["4"].raw["remoteType"] == "Hybrid"
