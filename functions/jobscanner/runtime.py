"""The running web server: how it was started, and how to restart or stop it from inside a request."""
from __future__ import annotations

import os
import sys
import threading
import time

from . import config, scheduler

SERVICE_ENV = "JOBSCANNER_SERVICE"           # set to 1 by the launchd agent / systemd unit
SERVING: dict = {}                           # filled by `jobscanner serve`: host, port, argv


def is_service() -> bool:
    return os.environ.get(SERVICE_ENV) == "1"


def serve(app, host: str, port: int) -> None:
    """Run the site until stopped. We own the socket (rather than app.run) so it closes on restart."""
    import logging

    from werkzeug.serving import make_server
    SERVING.update(host=host, port=port, argv=sys.argv[1:])
    if is_service():
        logging.getLogger("werkzeug").setLevel(logging.WARNING)      # don't grow server.log with every request
    deadline = time.monotonic() + (30 if is_service() else 0)
    while not _port_free(host, port):        # the server we're replacing may still be shutting down
        if time.monotonic() >= deadline:
            raise SystemExit(f"Port {port} is already in use. Is JobScanner already running? (jobscanner service status)")
        time.sleep(0.5)
    srv = make_server(host, port, app, threaded=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


def _port_free(host: str, port: int) -> bool:
    import socket
    fam = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(fam, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, port))
            return True
        except OSError:
            return False


def _later(fn, delay: float) -> None:
    """Run fn shortly, so the current response reaches the browser first."""
    t = threading.Timer(delay, fn)
    t.daemon = True
    t.start()


def restart(delay: float = 1.0) -> None:
    def go():
        sys.stdout.flush()
        if is_service():
            os._exit(0)                      # launchd (KeepAlive) or systemd (Restart=always) starts the new code
        cmd = [*scheduler.base_command(), *(SERVING.get("argv") or ["serve"])]
        print("Restarting JobScanner...", flush=True)
        os.execv(cmd[0], cmd)                # same terminal, same process id, new code
    _later(go, delay)


def stop(delay: float = 1.0, message: str = "") -> None:
    def go():
        if message:
            print(message, flush=True)
        os._exit(0)
    _later(go, delay)


def disk_version() -> str:
    """Version of the code on disk, which is newer than the running one after an update without a restart."""
    import re
    try:
        m = re.search(r'__version__\s*=\s*"([^"]+)"', (config.PACKAGE_DIR / "__init__.py").read_text())
    except OSError:
        m = None
    return m.group(1) if m else ""
