import re

from jobscanner import digest

JOBS = [
    {"company": "Acme", "title": "Director, Platform <Engineering>", "url": "https://x.example/2?a=1&b=2",
     "location": "Washington, DC", "work_type": "hybrid", "salary": {"min": 210000, "max": 260000, "text": ""},
     "match": "Medium", "score": 6},
    {"company": "Globex", "title": "VP of Engineering", "url": "https://x.example/1", "location": "Remote",
     "work_type": "remote", "salary": None, "match": "High", "score": 9},
]


def test_render_cards_no_tables():
    subject, text, body = digest.render(JOBS, {"Bain": "HTTPError: 403"}, "http://localhost:8787")
    assert subject == "JobScanner: 2 new roles (1 high match)"
    assert "<table" not in body.lower() and "<td" not in body.lower()
    assert body.count("View posting") == 2
    assert body.index("VP of Engineering") < body.index("Director, Platform")       # High first
    assert "&lt;Engineering&gt;" in body and "a=1&amp;b=2" in body                 # escaped
    assert "$210K–$260K" in body and "Hybrid" in body and "Open JobScanner" in body
    assert "1 source failed" in body and "Bain" in body
    assert 'rel="noreferrer"' in body and "max-width:600px" in body
    assert "[High] Globex: VP of Engineering" in text and "Sources that failed" in text


def test_render_errors_only():
    subject, _, body = digest.render([], {"Bain": "403"})
    assert subject == "JobScanner: some sources failed" and "No new roles" in body and "Open JobScanner" not in body
    assert not re.search(r"View posting", body)


def test_send_needs_smtp(monkeypatch):
    for k in ("SMTP_HOST", "DIGEST_TO"):
        monkeypatch.delenv(k, raising=False)
    assert digest.send(JOBS, {}) is False


def test_send_builds_message(monkeypatch):
    sent = {}

    class FakeSMTP:
        def __init__(self, *a, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self): pass
        def login(self, u, p): sent["login"] = u
        def send_message(self, msg): sent["msg"] = msg

    monkeypatch.setattr(digest.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_USER", "me@example.com")
    monkeypatch.setenv("DIGEST_TO", "me@example.com")
    assert digest.send(JOBS, {}) is True
    msg = sent["msg"]
    assert msg["Subject"].startswith("JobScanner: 2 new roles")
    assert msg.get_body(("html",)).get_content().count("View posting") == 2


def test_sample_reads_inbox(db):
    from test_repo import onboard, scan
    from jobscanner.adapters import Posting
    onboard()
    scan("acme", [Posting("1", "VP of Engineering", "u1", "DC", salary={"min": 1, "max": 300000, "text": ""})])
    s = digest.sample()
    assert s[0]["title"] == "VP of Engineering" and s[0]["company"] == "Acme" and s[0]["salary"]["max"] == 300000
