from pathlib import Path

import pytest

from jobscanner import config, scheduler, uninstall


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "data" / "jobscanner"
    (h / "logs").mkdir(parents=True)
    (h / "jobscanner.db").write_text("x")
    monkeypatch.setattr(config, "HOME", h)
    monkeypatch.setattr(config, "DATABASE_URL", f"sqlite:///{h / 'jobscanner.db'}")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr(scheduler, "remove_all", lambda: ["Removed the launchd agent"])
    return h


def run(**kw):
    lines = []
    code = uninstall.run(out=lines.append, **kw)
    return code, "\n".join(lines)


def test_keeps_data_by_default(home):
    code, text = run()
    assert code == 0 and home.exists() and "Removed the launchd agent" in text and "Kept" in text


def test_delete_needs_confirmation(home):
    code, text = run(delete_data=True, inp=lambda _: "no")
    assert home.exists() and "Kept your data" in text
    run(delete_data=True, inp=lambda _: "delete")
    assert not home.exists()


def test_delete_with_yes(home):
    run(delete_data=True, yes=True)
    assert not home.exists()


def test_refuses_unrecognized_folder(home, tmp_path, monkeypatch):
    other = tmp_path / "x" / "y" / "z"
    other.mkdir(parents=True)
    monkeypatch.setattr(config, "HOME", other)
    code, text = run(delete_data=True, yes=True)
    assert code == 1 and other.exists() and "doesn't look like" in text
    assert uninstall.safe_to_delete(Path.home()) is not None


def test_postgres_is_never_dropped(home, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://jobscanner:pw@localhost:5432/jobscanner")
    code, text = run()
    assert "dropdb jobscanner" in text and "pw" not in text
