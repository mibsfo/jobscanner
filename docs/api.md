# API

All JSON. Locally at `http://localhost:8787/api`; deployed under the same path via Hosting rewrites.

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/api/jobs?view=&match=&work_type=&company=&q=&sort=` | `view`: inbox, reviewed, applied, ignored, all. `match`/`work_type` are comma lists. `sort`: score, newest, company. Returns `{jobs, counts}` |
| GET | `/api/jobs/:id` | Job doc plus `raw`. Docs include `salary: {min, max, text}` (annual USD) or `null` |
| PATCH | `/api/jobs/:id` | `{status?, notes?}`. Status one of `to_review, reviewed, applied, ignore_similar, ignore_location, ignore_company`. Returns `{job, rule, counts}` |
| POST | `/api/jobs/bulk` | `{changes: [{id, status}]}`, up to 1,000, all or nothing. Unknown ids are skipped. Returns `{changed, hidden, paused, undo, counts}`; send `undo` back as `changes` to reverse it |
| GET | `/api/counts` | Counts per view, `new_today`, `high_inbox` |
| GET/POST | `/api/companies` | List (with `ats_types`) / create |
| PATCH/DELETE | `/api/companies/:id` | Update (e.g. `{enabled:false}`) / delete with its roles |
| GET | `/api/settings` | `{scoring, locations, work_types, salary, schedule, updates, server, onboarding}`. `salary` is `{minimum, tolerance_pct}` |
| PUT | `/api/settings/:key` | Replace one settings block (regexes are validated) |
| GET | `/api/rules` | Active ignore rules with hidden counts |
| DELETE | `/api/rules/:id` | Remove a rule and restore its roles |
| GET | `/api/presets` | Wizard choices: role presets, skip terms, place suggestions, company catalog |
| POST | `/api/discover` | `{name?, url?}`. Finds and verifies job boards. Returns `{candidates:[{ats_type, config, board_url, postings, sample_titles}], notes}` |
| POST | `/api/onboarding` | Wizard result `{locations, require_location, work_types, roles, keywords, exclude, companies}`; saves settings and companies |
| GET | `/api/runs` | Recent scans, `scanning`, `can_scan` |
| POST | `/api/scan` | Start a scan in the background (local only) |
| GET | `/api/scan` | Progress of a scan started from the site: `{running, progress: {total, current, results, started_at, finished_at, new, error}, now}` |
| GET | `/api/schedule` | `{settings, status, installed, installed_time, backend, command, cloud}`: the schedule setting and the installed system job |
| GET | `/api/health` | `{ok, cloud, version, service}` |
| GET | `/api/system` | Version, known update, update progress, install type, background server (local only, like the rest below) |
| POST | `/api/update/check` | Ask GitHub for the latest release now |
| POST | `/api/update` | Install the release found by the last check, then restart |
| POST | `/api/restart` | Restart the server |
| POST | `/api/service` | `{enabled, port?}`: set up, move to another port, or remove the background server. Same computer only |
| POST | `/api/crawler` | `{enabled, time?}`: set up or remove the daily scan's system job. Same computer only |
| POST | `/api/uninstall` | `{confirm: "uninstall", delete_data}`. Same computer only |

The POST endpoints from `/api/update/check` down need the header `X-JobScanner: 1` and a local host name or IP address
(add others with `JOBSCANNER_ALLOWED_HOSTS`), so other websites can't trigger them.

No authentication yet (local only). See deploy.md before exposing it.
