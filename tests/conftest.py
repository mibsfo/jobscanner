import json
import os
from pathlib import Path

import pytest

FIX = Path(__file__).parent / "fixtures"


class FakeResponse:
    def __init__(self, body, url=""):
        self._body, self.url = body, url
        self.text = body if isinstance(body, str) else json.dumps(body)

    def json(self):
        return self._body if not isinstance(self._body, str) else json.loads(self._body)


class FakeHttp:
    """Answers requests from a {url-substring: body} map; unknown URLs raise like a 404."""

    def __init__(self, routes: dict):
        self.routes, self.calls = routes, []

    def _answer(self, url):
        self.calls.append(url)
        for key, body in self.routes.items():
            if key in url:
                return FakeResponse(body, url)
        raise RuntimeError(f"404 for {url}")

    def get(self, url, **kw):
        return self._answer(url)

    def post(self, url, **kw):
        return self._answer(url)


def fixture(name):
    p = FIX / name
    return json.loads(p.read_text()) if p.suffix == ".json" else p.read_text()


@pytest.fixture
def fake_http():
    return FakeHttp


@pytest.fixture
def db(tmp_path, monkeypatch):
    """A fresh database: SQLite by default, Postgres when TEST_DATABASE_URL is set (CI)."""
    from jobscanner import db as dbmod
    from jobscanner import repo
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'test.db'}"
    dbmod.set_url(url)
    if url.startswith("postgres"):
        con = dbmod.connect()
        con.raw.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        con.commit()
        con.close()
    dbmod.migrate()
    repo.seed()
    yield url
    dbmod.set_url(None)
