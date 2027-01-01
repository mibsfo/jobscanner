import pytest

from jobscanner import discovery
from jobscanner.api import create_app


@pytest.fixture
def client(db):
    return create_app().test_client()


def test_health_and_static(client):
    assert client.get("/api/health").json["ok"]
    assert b"JobScanner" in client.get("/").data
    assert client.get("/js/wizard.js").status_code == 200


def test_wizard_flow(client, monkeypatch):
    assert client.get("/api/settings").json["onboarding"]["completed"] is False
    p = client.get("/api/presets").json
    assert p["roles"] and p["companies"] and p["locations"]
    monkeypatch.setattr(discovery, "discover", lambda **kw: {"candidates": [{"ats_type": "lever", "config": {"slug": "x"}}], "notes": []})
    assert client.post("/api/discover", json={"name": "X"}).json["candidates"][0]["ats_type"] == "lever"
    assert client.post("/api/discover", json={}).status_code == 400
    body = {"locations": [{"label": "DC", "places": ["Washington", "DC"]}], "work_types": {"onsite": False},
            "roles": ["exec-tech"], "keywords": ["platform lead"], "exclude": ["tax"],
            "companies": [p["companies"][0]["companies"][0]]}
    assert client.post("/api/onboarding", json=body).json["companies_added"] == 1
    s = client.get("/api/settings").json
    assert s["onboarding"]["completed"] and s["work_types"]["onsite"]["enabled"] is False
    assert "platform lead" in s["scoring"]["keywords"]
    assert len(client.get("/api/companies").json["companies"]) == 1


def test_jobs_endpoints(client):
    r = client.get("/api/jobs?view=inbox&match=High,Medium&work_type=remote&q=x").json
    assert r["jobs"] == [] and "inbox" in r["counts"]
    assert client.patch("/api/jobs/999", json={"status": "applied"}).status_code == 404
    assert client.post("/api/jobs/bulk", json={"changes": [{"id": 999, "status": "applied"}]}).json["changed"] == 0
    assert client.post("/api/jobs/bulk", json=[]).status_code == 400
    assert client.put("/api/settings/schedule", json={"time": "06:15", "builtin": True, "min_hours_between": 12}).status_code == 200
    assert client.get("/api/schedule").json["settings"]["time"] == "06:15"


def test_no_referrer_everywhere(client):
    assert client.get("/api/health").headers["Referrer-Policy"] == "no-referrer"
    page = client.get("/")
    assert page.headers["Referrer-Policy"] == "no-referrer"
    assert b'<meta name="referrer" content="no-referrer">' in page.data
    from jobscanner import config
    for f in (config.WEB_DIR / "js").glob("*.js"):
        for line in f.read_text().splitlines():
            if 'target="_blank"' in line:
                assert 'rel="noopener noreferrer"' in line and 'referrerpolicy="no-referrer"' in line, (f.name, line)


def test_favicons_served(client):
    page = client.get("/").data
    for path, kind in (("/favicon.svg", "image/svg+xml"), ("/favicon.ico", "image/"), ("/apple-touch-icon.png", "image/png")):
        assert path.encode() in page or path == "/favicon-32.png"
        r = client.get(path)
        assert r.status_code == 200 and r.mimetype.startswith(kind), path
