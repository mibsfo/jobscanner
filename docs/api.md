# API

All JSON. Locally at `http://localhost:8787/api`; deployed under the same path via Hosting rewrites.

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/api/jobs?view=&match=&work_type=&company=&q=&sort=` | `view`: inbox, reviewed, applied, ignored, all. `match`/`work_type` are comma lists. `sort`: score, newest, company. Returns `{jobs, counts}` |
| GET | `/api/jobs/:id` | Job doc plus `raw`. Docs include `salary: {min, max, text}` (annual USD) or `null` |
| PATCH | `/api/jobs/:id` | `{status?, notes?}`. Status one of `to_review, reviewed, applied, ignore_similar, ignore_location, ignore_company`. Returns `{job, rule, counts}` |
| GET | `/api/counts` | Counts per view, `new_today`, `high_inbox` |
| GET/POST | `/api/companies` | List (with `ats_types`) / create |
| PATCH/DELETE | `/api/companies/:id` | Update (e.g. `{enabled:false}`) / delete with its roles |
| GET | `/api/settings` | `{scoring, locations, work_types, salary, schedule, onboarding}`. `salary` is `{minimum, tolerance_pct}` |
| PUT | `/api/settings/:key` | Replace one settings block (regexes are validated) |
| GET | `/api/rules` | Active ignore rules with hidden counts |
| DELETE | `/api/rules/:id` | Remove a rule and restore its roles |
| GET | `/api/presets` | Wizard choices: role presets, skip terms, place suggestions, company catalog |
| POST | `/api/discover` | `{name?, url?}`. Finds and verifies job boards. Returns `{candidates:[{ats_type, config, board_url, postings, sample_titles}], notes}` |
| POST | `/api/onboarding` | Wizard result `{locations, require_location, work_types, roles, keywords, exclude, companies}`; saves settings and companies |
| GET | `/api/runs` | Recent scans, `scanning`, `can_scan` |
| POST | `/api/scan` | Start a scan in the background (local only) |
| GET | `/api/schedule` | `{settings, status, backend, command, cloud}`: the schedule setting and the installed system job |
| GET | `/api/health` | `{ok, cloud, version}` |

No authentication yet (local only). See deploy.md before exposing it.
