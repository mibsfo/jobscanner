"""REST endpoints that act on the installation itself: updates, background server, restart, uninstall.

The site has no login, so these are stricter than the rest of the API:
  * a custom header is required, which other websites can't send without permission (blocks cross-site requests);
  * the address must be a local name or an IP (blocks DNS rebinding); add others with JOBSCANNER_ALLOWED_HOSTS;
  * changing the background server and uninstalling only work from the computer JobScanner runs on.
"""
from __future__ import annotations

import ipaddress
import os
import socket
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from flask import Flask, jsonify, request

from . import config, repo, runtime, scheduler, service, uninstall, updates


class Refused(Exception):
    def __init__(self, message: str, code: int = 403):
        super().__init__(message)
        self.code = code


def _ip(s: str | None):
    try:
        ip = ipaddress.ip_address((s or "").split("%")[0])
    except ValueError:
        return None
    return getattr(ip, "ipv4_mapped", None) or ip


def same_computer() -> bool:
    if request.headers.get("X-Forwarded-For") or request.headers.get("Forwarded"):
        return False                                  # behind a proxy we can't tell who is asking
    peer = _ip(request.remote_addr)
    if not peer:
        return False
    if peer.is_loopback:
        return True
    sock = request.environ.get("werkzeug.socket")     # opened by name or LAN address on the same machine:
    try:                                              # both ends of the connection have the same address
        return bool(sock) and _ip(sock.getsockname()[0]) == peer
    except OSError:
        return False


def _local_name(host: str) -> bool:
    name = (urlsplit(f"//{host}").hostname or "").lower().rstrip(".")
    allowed = {h.strip().lower() for h in os.environ.get("JOBSCANNER_ALLOWED_HOSTS", "").split(",") if h.strip()}
    return bool(_ip(name)) or "." not in name or name.endswith((".local", ".localhost")) \
        or name == socket.gethostname().lower() or name in allowed


def guard(this_computer: bool = False) -> None:
    if request.headers.get("X-JobScanner") != "1" or not _local_name(request.host):
        raise Refused("This request wasn't sent by the JobScanner site.")
    if this_computer and not same_computer():
        raise Refused("Open JobScanner on the computer it runs on to do this.")


def server_port() -> int:
    """Port of the background server, or the one it would get."""
    return (repo.get_settings()["server"].get("port") or (service.installed() and service.installed_port())
            or runtime.SERVING.get("port") or config.API_PORT)


def register(app: Flask, scan_lock) -> None:
    @app.errorhandler(Refused)
    def _refused(e):
        return jsonify(error=str(e)), e.code

    def no_scan():
        runs = repo.list_runs(1)
        if runs and runs[0]["state"] == "running":    # a scheduled scan runs in its own process
            started = datetime.fromisoformat(str(runs[0]["started_at"]).replace("Z", "+00:00"))
            if started.tzinfo is None:
                started = started.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) - started < timedelta(hours=1):
                raise Refused("A scan is running. Try again when it finishes.", 409)
        if scan_lock.locked():
            raise Refused("A scan is running. Try again when it finishes.", 409)

    def not_updating():
        if updates.JOB["state"] in ("running", "restarting"):
            raise Refused("An update is being installed.", 409)

    @app.get("/api/system")
    def system():
        kind, remove_cmd = uninstall.install_kind()
        return jsonify(update=updates.info(), job=updates.JOB, disk_version=runtime.disk_version(),
                       install={"kind": kind, "remove_command": remove_cmd, "update_command": updates.manual_command(),
                                "data": str(config.HOME), "postgres": not config.is_sqlite()},
                       service={"supported": service.supported(), "installed": service.installed(),
                                "running": runtime.is_service(), "port": server_port()},
                       crawler={"installed": scheduler.installed(), "backend": scheduler.backend(),
                                "time": (scheduler.installed() and scheduler.installed_time())
                                or repo.get_settings()["schedule"]["time"]},
                       same_computer=same_computer())

    @app.post("/api/update/check")
    def update_check():
        guard()
        return jsonify(updates.check())

    @app.post("/api/update")
    def update():
        guard()
        no_scan()
        i = updates.info()
        if not i["available"]:
            raise Refused("There is no newer version to install.", 409)
        if not updates.start(i["latest"], runtime.restart):
            raise Refused("An update is already being installed.", 409)
        return jsonify(updates.JOB), 202

    @app.post("/api/restart")
    def restart():
        guard()
        no_scan()
        not_updating()
        runtime.restart()
        return jsonify(ok=True), 202

    @app.post("/api/service")
    def set_service():
        guard(this_computer=True)
        no_scan()
        not_updating()
        b = request.get_json(force=True) or {}
        on, was_service = b.get("enabled") is True, runtime.is_service()
        if not on:
            try:
                msg = "\n".join(service.remove()) or "The background server isn't installed."
            except RuntimeError as e:
                raise Refused(str(e), 500) from e
            return jsonify(message=msg, stops=was_service)

        port, host = b.get("port") or server_port(), runtime.SERVING.get("host") or "127.0.0.1"
        ours = port == runtime.SERVING.get("port") or (service.installed() and port == server_port())
        old = repo.get_settings()["server"]
        repo._validate_setting("server", {"port": port})
        if not ours and not runtime._port_free(host, port):
            raise Refused(f"Port {port} is already used by another program. Pick another one.", 409)
        repo.put_setting("server", {"port": port})
        try:
            if was_service:
                service.rewrite(host, port)
                runtime.restart()                     # comes back on the new port
            else:
                service.install(host, port)           # then hand over to the background server
                runtime.stop(message="JobScanner now runs in the background. You can close this window.")
        except (RuntimeError, OSError) as e:
            repo.put_setting("server", old)
            raise Refused(str(e), 500) from e
        return jsonify(port=port, stops=False)

    @app.post("/api/crawler")
    def set_crawler():
        guard(this_computer=True)
        no_scan()                                     # reinstalling would stop a scheduled scan half way
        b = request.get_json(force=True) or {}
        try:
            if b.get("enabled") is True:
                sched = repo.get_settings()["schedule"]
                sched["time"] = b.get("time") or sched["time"]
                repo.put_setting("schedule", sched)   # validates the time
                msg = scheduler.install(sched["time"])
            else:
                msg = "\n".join(scheduler.remove_all()) or "The daily crawler isn't installed."
        except RuntimeError as e:
            raise Refused(str(e), 500) from e
        return jsonify(message=msg, installed=scheduler.installed(), time=repo.get_settings()["schedule"]["time"])

    @app.post("/api/uninstall")
    def do_uninstall():
        guard(this_computer=True)
        no_scan()
        not_updating()
        b = request.get_json(force=True) or {}
        if b.get("confirm") != "uninstall":
            raise Refused("Type uninstall to confirm.", 400)
        delete = b.get("delete_data") is True
        reason = uninstall.safe_to_delete(config.HOME) if delete else None
        if reason:
            raise Refused(f"Not deleting {config.HOME}: {reason}.", 400)
        lines: list[str] = []
        service_stops_us = runtime.is_service() and service.installed()
        uninstall.run(delete_data=delete, yes=True, out=lines.append)
        if not service_stops_us:
            runtime.stop(delay=1.5, message="JobScanner was uninstalled from the website and has stopped.")
        kind, cmd = uninstall.install_kind()
        inside = kind == "git" and config.HOME.exists() and config.REPO_ROOT.resolve() in config.HOME.resolve().parents
        return jsonify(report="\n".join(lines), remove_command=cmd,
                       warning=f"Your data is inside that folder, so this deletes it too. To keep it, move {config.HOME} somewhere else first."
                       if inside else "")
