from conftest import fixture

from jobscanner.discovery import career_links, discover, find_signatures, slug_guesses


def test_signatures():
    html = ('<iframe src="https://boards.greenhouse.io/embed/job_board?for=oddball"></iframe>'
            '<a href="https://pwc.wd3.myworkdayjobs.com/en-US/US_Experienced_Careers/job/x">x</a>'
            '<a href="https://jobs.smartrecruiters.com/Visa1">v</a><a href="https://apply.workable.com/foo/">w</a>'
            '<a href="https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001/jobs?keyword=x">o</a>')
    found = {(c.ats_type, tuple(sorted(c.config.items()))) for c in find_signatures(html)}
    assert ("greenhouse", (("slug", "oddball"),)) in found
    assert ("workday", (("host", "pwc.wd3.myworkdayjobs.com"), ("site", "US_Experienced_Careers"), ("tenant", "pwc"))) in found
    assert ("smartrecruiters", (("company", "Visa1"),)) in found
    assert ("oracle", (("host", "jpmc.fa.oraclecloud.com"), ("site", "CX_1001"))) in found
    assert any(t == "manual" for t, _ in found)


def test_career_links_prefer_same_site():
    links = career_links(fixture("careers_page.html"), "https://www.acme.com/")
    assert links[0] == "https://www.acme.com/careers"


def test_slug_guesses():
    assert slug_guesses("Oddball, Inc.")[0] == "oddball"
    assert "acme-labs" in slug_guesses("Acme Labs LLC")


def test_discover_follows_careers_link_and_verifies(fake_http):
    http = fake_http({
        "acme.com/careers": fixture("careers_inner.html"),
        "boards-api.greenhouse.io/v1/boards/acmeco": fixture("greenhouse.json"),
        "acme.com": fixture("careers_page.html"),
    })
    r = discover(url="acme.com", http=http)
    top = r["candidates"][0]
    assert top["ats_type"] == "greenhouse" and top["config"] == {"slug": "acmeco"} and top["postings"] == 3


def test_discover_by_name_probes_apis(fake_http):
    http = fake_http({"api.lever.co/v0/postings/acme": fixture("lever.json")})
    r = discover(name="Acme", http=http)
    assert r["candidates"][0]["ats_type"] == "lever"


def test_discover_nothing_found(fake_http):
    r = discover(name="Nonexistent Co", http=fake_http({}))
    assert r["candidates"] == [] and r["notes"]
