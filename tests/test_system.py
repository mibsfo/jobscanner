import plistlib
import subprocess
from types import SimpleNamespace

import pytest

from jobscanner import __version__, api, config, runtime, scheduler, service, uninstall, updates

HDR = {"X-JobScanner": "1"}


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "x" / "data"
    (h / "logs").mkdir(parents=True)
    monkeypatch.setattr(config, "HOME", h)
    monkeypatch.setattr(config, "LOG_DIR", h / "logs")
    monkeypatch.setattr(updates, "JOB", {"state": "idle", "step": "", "error": "", "version": ""})
    return h


@pytest.fixture
def calls(monkeypatch):
    """Nothing here may really restart, stop or uninstall anything."""
    seen = []
    monkeypatch.setattr(runtime, "restart", lambda *a, **k: seen.append("restart"))
    monkeypatch.setattr(runtime, "stop", lambda *a, **k: seen.append("stop"))
    monkeypatch.setattr(service, "install", lambda host, port=None: seen.append(("install", host, port)) or "ok")
    monkeypatch.setattr(service, "remove", lambda: seen.append("remove") or [])
    monkeypatch.setattr(scheduler, "remove_all", lambda: ["Removed the launchd agent"])
    return seen


@pytest.fixture
def client(db, home, calls):
    return api.create_app().test_client()


def release(monkeypatch, tag="v99.0.0", status=200, tags=()):
    def get(url, **kw):
        body = {"tag_name": tag, "body": "- New", "html_url": "https://github.com/x"} if "/releases/" in url else [{"name": t} for t in tags]
        code = status if "/releases/" in url else 200
        return SimpleNamespace(status_code=code, json=lambda: body, raise_for_status=lambda: None)
    monkeypatch.setattr(updates.requests, "get", get)


# ---- updates
def test_versions():
    assert updates.newer("0.10.0", "0.9.9") and not updates.newer("0.5.0", "0.5.0")
    assert not updates.newer("1.0.0-rc1", "0.5.0") and not updates.newer("", "0.5.0")


def test_check_remembers_and_survives_failure(home, monkeypatch):
    release(monkeypatch)
    assert updates.check()["available"] and updates.info()["latest"] == "99.0.0"
    release(monkeypatch, status=404, tags=["v0.9.0", "v0.10.0", "junk"])
    assert updates.check()["latest"] == "0.10.0"

    def boom(*a, **k):
        raise updates.requests.ConnectionError("no network")
    monkeypatch.setattr(updates.requests, "get", boom)
    i = updates.check()
    assert i["latest"] == "0.10.0" and "GitHub" in i["error"]


def test_after_scan_can_be_turned_off(home, monkeypatch):
    release(monkeypatch)
    out = []
    updates.after_scan({"updates": {"auto_check": False}}, out.append)
    assert not out and updates.info()["checked_at"] is None
    updates.after_scan({}, out.append)
    assert "99.0.0" in out[0]


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                           "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def checkout(tmp_path, home, monkeypatch):
    up, co = tmp_path / "up", tmp_path / "co"
    up.mkdir()
    git(up, "init", "-q", "-b", "main")
    (up / "f").write_text("old")
    git(up, "add", "f")
    git(up, "commit", "-qm", "old")
    git(tmp_path, "clone", "-q", str(up), str(co))
    (up / "f").write_text("new")
    git(up, "commit", "-qam", "new")
    git(up, "tag", "v99.0.0")
    monkeypatch.setattr(config, "REPO_ROOT", co)
    monkeypatch.setattr(updates, "GIT_URL", str(up))
    monkeypatch.setattr(updates, "install_kind", lambda: ("git", ""))
    monkeypatch.setattr(updates, "_setup", lambda: None)
    monkeypatch.setattr(updates, "_verify", lambda v: None)
    return co


def test_git_update(checkout):
    updates.apply("99.0.0")
    assert (checkout / "f").read_text() == "new"
    updates.apply("99.0.0")                               # already pulled: fine


def test_git_update_refuses_local_work(checkout):
    (checkout / "f").write_text("mine")
    with pytest.raises(updates.UpdateError, match="uncommitted"):
        updates.apply("99.0.0")
    git(checkout, "commit", "-qam", "mine")
    with pytest.raises(updates.UpdateError, match="own commits"):
        updates.apply("99.0.0")
    assert (checkout / "f").read_text() == "mine"


def test_git_update_rolls_back(checkout, monkeypatch):
    def bad(v):
        raise updates.UpdateError("won't start.")
    monkeypatch.setattr(updates, "_verify", bad)
    with pytest.raises(updates.UpdateError, match="previous version is back"):
        updates.apply("99.0.0")
    assert (checkout / "f").read_text() == "old"


def test_apply_rejects_odd_versions(home):
    for v in ("v1.0.0", "1.0", "--upload-pack=x", "0.0.1"):
        with pytest.raises(updates.UpdateError):
            updates.apply(v)


# ---- API
def test_system_and_update_endpoints(client, calls, monkeypatch):
    s = client.get("/api/system").json
    assert s["update"]["current"] == s["disk_version"] == __version__ and s["same_computer"]
    assert client.post("/api/update", headers=HDR).status_code == 409             # nothing to install
    release(monkeypatch)
    assert client.post("/api/update/check", headers=HDR).json["available"]
    monkeypatch.setattr(updates, "start", lambda v, done: calls.append(v) or True)
    assert client.post("/api/update", headers=HDR).status_code == 202 and calls == ["99.0.0"]


def test_guards(client, calls):
    assert client.post("/api/restart").status_code == 403                         # another website: no header
    assert client.post("/api/restart", headers={**HDR, "Host": "evil.example.com"}).status_code == 403
    lan = {"REMOTE_ADDR": "192.168.1.20"}
    for path, body in (("/api/service", {"enabled": True}), ("/api/uninstall", {"confirm": "uninstall"})):
        assert client.post(path, json=body, headers=HDR, environ_overrides=lan).status_code == 403
    assert client.post("/api/service", json={"enabled": True}, headers={**HDR, "X-Forwarded-For": "1.2.3.4"}).status_code == 403
    assert calls == []
    assert client.post("/api/restart", headers={**HDR, "Host": "my-mac.local:8787"}, environ_overrides=lan).status_code == 202


def test_same_machine_by_lan_address(client):
    sock = SimpleNamespace(getsockname=lambda: ("192.168.1.5", 8787))
    env = {"REMOTE_ADDR": "192.168.1.5", "werkzeug.socket": sock}
    assert client.get("/api/system", environ_overrides=env).json["same_computer"]
    assert not client.get("/api/system", environ_overrides={**env, "REMOTE_ADDR": "192.168.1.6"}).json["same_computer"]


def test_uninstall_endpoint(client, calls, home, monkeypatch):
    assert client.post("/api/uninstall", json={"confirm": "yes"}, headers=HDR).status_code == 400
    r = client.post("/api/uninstall", json={"confirm": "uninstall"}, headers=HDR).json
    assert home.exists() and "Removed the launchd agent" in r["report"] and r["remove_command"] and calls == ["remove", "stop"]
    monkeypatch.setattr(config, "REPO_ROOT", home.parent)              # data inside a git checkout: say so
    monkeypatch.setattr(uninstall, "install_kind", lambda: ("git", "rm -rf x"))
    assert "deletes it too" in client.post("/api/uninstall", json={"confirm": "uninstall"}, headers=HDR).json["warning"]
    client.post("/api/uninstall", json={"confirm": "uninstall", "delete_data": True}, headers=HDR)
    assert not home.exists()


def test_service_handover(client, calls, monkeypatch):
    monkeypatch.setattr(runtime, "SERVING", {"host": "0.0.0.0", "port": 8790})
    client.post("/api/service", json={"enabled": True}, headers=HDR)
    assert calls == [("install", "0.0.0.0", 8790), "stop"]


def test_scan_progress(client, monkeypatch):
    from jobscanner import repo
    from jobscanner.adapters import ADAPTERS

    def broken(*a):
        raise RuntimeError("down")
    monkeypatch.setitem(ADAPTERS, "lever", lambda *a: [])
    monkeypatch.setitem(ADAPTERS, "ashby", broken)
    repo.upsert_company({"name": "Alpha", "category": "big", "ats_type": "lever", "config": {}, "enabled": True})
    repo.upsert_company({"name": "Beta", "category": "big", "ats_type": "ashby", "config": {}, "enabled": True})
    monkeypatch.setattr(updates, "after_scan", lambda *a: None)
    monkeypatch.setattr("jobscanner.scanner.notify", lambda *a: None)
    monkeypatch.setattr(api.threading, "Thread", lambda target, daemon: SimpleNamespace(start=target))
    assert client.post("/api/scan").status_code == 202
    s = client.get("/api/scan").json
    p = s["progress"]
    assert not s["running"] and p["total"] == 2 and p["new"] == 0 and p["finished_at"]
    assert [(r["company"], bool(r["error"])) for r in p["results"]] == [("Alpha", False), ("Beta", True)]


# ---- background server
def test_service_files(home, monkeypatch):
    monkeypatch.setenv("JOBSCANNER_CMD", "/opt/my js/jobscanner")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@localhost/x")
    raw = service.plist("0.0.0.0", 8787)
    p = plistlib.loads(raw)
    assert p["ProgramArguments"] == ["/opt/my js/jobscanner", "serve", "--host", "0.0.0.0", "--port", "8787"]
    assert p["KeepAlive"] and p["RunAtLoad"] and p["EnvironmentVariables"]["JOBSCANNER_SERVICE"] == "1"
    u = service.unit("127.0.0.1", 8787)
    assert "Restart=always" in u and "'/opt/my js/jobscanner' serve" in u
    assert b"postgresql" not in raw and "postgresql" not in u          # settings stay in .env


def test_ownership(home, tmp_path):
    p, u = tmp_path / "a.plist", tmp_path / "a.service"
    p.write_bytes(service.plist("127.0.0.1", 1))
    u.write_text(service.unit("127.0.0.1", 1))
    assert scheduler.owned(p) and scheduler.owned(u)
    p.write_bytes(plistlib.dumps({"EnvironmentVariables": {"JOBSCANNER_HOME": "/other"}}))
    u.write_text("[Service]\nEnvironment=JOBSCANNER_HOME=/other\n")
    assert not scheduler.owned(p) and not scheduler.owned(u)
    assert not scheduler._our_cron("47 7 * * * JOBSCANNER_HOME=/other jobscanner scan")
    assert scheduler._our_cron("47 7 * * * /x/jobscanner scan")


def test_install_kind_has_manual_command():
    assert uninstall.install_kind()[0] in ("git", "pip", "pipx") and updates.manual_command()
