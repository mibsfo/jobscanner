"""HTTP API (Flask). Served locally by `jobscanner serve`, and in the cloud by functions/main.py."""
from __future__ import annotations

import datetime as dt
import decimal
import re
import threading

from flask import Flask, jsonify, request, send_from_directory
from flask.json.provider import DefaultJSONProvider

from . import config, repo
from .adapters import ATS_TYPES
from .db import now


class _JSON(DefaultJSONProvider):
    def default(self, o):
        if isinstance(o, (dt.datetime, dt.date)):
            return o.isoformat()
        if isinstance(o, decimal.Decimal):
            return float(o)
        return super().default(o)


_scan_lock = threading.Lock()
_scan_state = {"running": False, "last": None, "progress": None}


def _track_scan():
    """Progress of a manual scan, for the live window on the site."""
    p = {"total": 0, "current": "", "results": [], "started_at": now(), "finished_at": None, "new": None, "error": ""}
    _scan_state["progress"] = p

    def update(total=None, current=None, result=None):
        if total is not None:
            p["total"] = total
        if current is not None:
            p["current"] = current
        if result is not None:
            p["results"] = [*p["results"], result]
            p["current"] = ""
    return p, update


def create_app(serve_web: bool = True) -> Flask:
    app = Flask(__name__, static_folder=None)
    app.json = _JSON(app)
    try:
        repo.assign_regions(only_missing=True)      # fill regions for roles stored before regions existed
    except Exception as e:                          # never block startup on this
        app.logger.warning("region backfill skipped: %s", e)

    @app.after_request
    def _no_referrer(resp):
        # Never tell job sites we sent the visitor: some (e.g. BCG's CloudFront) block a localhost referrer.
        resp.headers["Referrer-Policy"] = "no-referrer"
        return resp

    def arglist(name):
        v = request.args.get(name)
        return [x for x in v.split(",") if x] if v else None

    @app.errorhandler(LookupError)
    def _404(e):
        return jsonify(error="not found"), 404

    @app.errorhandler(ValueError)
    @app.errorhandler(KeyError)
    def _400(e):
        return jsonify(error=str(e)), 400

    # ---- jobs
    @app.get("/api/jobs")
    def jobs():
        return jsonify(repo.list_jobs(
            view=request.args.get("view", "inbox"), match=arglist("match"), work_type=arglist("work_type"),
            company_id=request.args.get("company"), q=request.args.get("q") or None,
            new_days=request.args.get("new_days"), sort=request.args.get("sort", "score"),
            region=request.args.get("region") or None))

    @app.get("/api/jobs/<int:job_id>")
    def job(job_id):
        j = repo.get_job(job_id)
        if not j:
            raise LookupError(job_id)
        return jsonify(j)

    @app.patch("/api/jobs/<int:job_id>")
    def patch_job(job_id):
        body = request.get_json(force=True) or {}
        return jsonify(repo.update_job(job_id, status=body.get("status"), notes=body.get("notes")))

    @app.post("/api/jobs/bulk")
    def patch_jobs():
        body = request.get_json(force=True)
        return jsonify(repo.update_jobs(body.get("changes") if isinstance(body, dict) else None))

    @app.get("/api/counts")
    def counts():
        return jsonify(repo.view_counts())

    # ---- companies
    @app.get("/api/companies")
    def companies():
        return jsonify(companies=repo.list_companies(), ats_types=ATS_TYPES)

    @app.post("/api/companies")
    def add_company():
        return jsonify(repo.upsert_company(request.get_json(force=True))), 201

    @app.patch("/api/companies/<int:cid>")
    def edit_company(cid):
        return jsonify(repo.upsert_company(request.get_json(force=True), cid))

    @app.delete("/api/companies/<int:cid>")
    def del_company(cid):
        repo.delete_company(cid)
        return "", 204

    # ---- settings + rules
    @app.get("/api/settings")
    def settings():
        return jsonify(repo.get_settings())

    @app.put("/api/settings/<key>")
    def put_settings(key):
        repo.put_setting(key, request.get_json(force=True))
        return jsonify(repo.get_settings())

    @app.get("/api/rules")
    def rules():
        return jsonify(repo.list_rules())

    @app.delete("/api/rules/<int:rid>")
    def del_rule(rid):
        repo.delete_rule(rid)
        return jsonify(counts=repo.view_counts())

    # ---- first-run wizard
    @app.get("/api/presets")
    def presets_():
        from . import presets
        return jsonify(roles=[{k: r[k] for k in ("id", "label", "description", "keywords")} for r in presets.ROLE_PRESETS],
                       exclude=presets.DEFAULT_EXCLUDE, locations=presets.LOCATION_PRESETS,
                       companies=presets.COMPANY_CATALOG, ats_types=ATS_TYPES)

    @app.post("/api/discover")
    def discover_():
        from .discovery import discover
        body = request.get_json(force=True) or {}
        name, url = (body.get("name") or "").strip(), (body.get("url") or "").strip()
        if not name and not url:
            raise ValueError("Enter a company name or a careers page URL.")
        if not url and re.match(r"^(https?://)?[\w-]+(\.[\w-]+)+(/.*)?$", name):
            name, url = "", name            # a URL typed into the name box
        return jsonify(discover(name=name, url=url))

    @app.post("/api/onboarding")
    def onboarding():
        from . import presets
        b = request.get_json(force=True) or {}
        scoring = presets.build_scoring(b.get("roles", []), b.get("keywords", []), b.get("exclude", []))
        locations = {"items": [presets.location_item(l["label"], l["places"], int(l.get("bonus", 2)))
                               for l in b.get("locations", []) if l.get("places")],
                     "require_match": bool(b.get("require_location"))}
        wt = repo.get_settings()["work_types"]
        for k, on in (b.get("work_types") or {}).items():
            if k in wt:
                wt[k]["enabled"] = bool(on)
        return jsonify(repo.complete_onboarding(scoring, locations, wt, b.get("companies", [])))

    # ---- scans
    @app.get("/api/runs")
    def runs():
        return jsonify(runs=repo.list_runs(), scanning=_scan_state["running"], can_scan=not config.IS_CLOUD)

    @app.post("/api/scan")
    def scan():
        if config.IS_CLOUD:
            return jsonify(error="Scans run from your computer's scheduled job, not from the cloud."), 400
        if not _scan_lock.acquire(blocking=False):
            return jsonify(error="A scan is already running."), 409

        from .updates import JOB
        if JOB["state"] in ("running", "restarting"):
            _scan_lock.release()
            return jsonify(error="An update is being installed. Try again when it finishes."), 409
        p, update = _track_scan()
        _scan_state["running"] = True

        def work():
            from .scanner import run_scan
            try:
                _scan_state["last"] = run_scan("manual", log=lambda *_: None, progress=update)
                p["new"] = _scan_state["last"].get("new", 0)
            except Exception as e:
                p["error"] = f"{type(e).__name__}: {str(e)[:200]}"
                app.logger.exception("scan failed")
            finally:
                p["current"], p["finished_at"] = "", now()
                _scan_state["running"] = False
                _scan_lock.release()

        threading.Thread(target=work, daemon=True).start()
        return jsonify(started=True), 202

    @app.get("/api/scan")
    def scan_progress():
        return jsonify(running=_scan_state["running"], progress=_scan_state["progress"], now=now())

    @app.get("/api/schedule")
    def schedule_info():
        from . import scheduler
        return jsonify(settings=repo.get_settings()["schedule"], status=scheduler.status(),
                       installed=scheduler.installed(), installed_time=scheduler.installed_time(),
                       backend=scheduler.backend(), command=" ".join(scheduler.command()), cloud=config.IS_CLOUD)

    @app.get("/api/health")
    def health():
        from . import __version__, runtime
        return jsonify(ok=True, cloud=config.IS_CLOUD, version=__version__, service=runtime.is_service())

    if not config.IS_CLOUD:
        from .system_api import register
        register(app, _scan_lock)

    # ---- static site (local only; Firebase Hosting serves web/ in the cloud)
    if serve_web:
        @app.get("/")
        @app.get("/<path:path>")
        def web(path="index.html"):
            target = config.WEB_DIR / path
            if not target.is_file():
                path = "index.html"
            return send_from_directory(config.WEB_DIR, path)

    return app
