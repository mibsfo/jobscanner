"""The email digest sent after a scan: one card per role, no tables, inline styles (email clients drop <style>).

render() builds the message; send() delivers it over SMTP using the settings in the data folder's .env.
"""
from __future__ import annotations

import html
import os
import smtplib
from email.message import EmailMessage

from . import salary as pay

ORDER = {"High": 0, "Medium": 1, "Low": 2}
MATCH = {  # ink, background, dot: same palette as the website
    "High": ("#146c2e", "#e2f5e7", "#28a745"),
    "Medium": ("#8a5a00", "#fff2d1", "#e8a200"),
    "Low": ("#5f5f66", "#ececf0", "#a1a1a6"),
}
WORK = {"remote": "Remote", "hybrid": "Hybrid", "onsite": "On-site"}
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
E = html.escape


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _pill(match: str) -> str:
    ink, bg, dot = MATCH.get(match, MATCH["Low"])
    return (f'<span style="display:inline-block;padding:3px 10px 3px 8px;border-radius:999px;background:{bg};color:{ink};'
            f'font-size:12px;font-weight:600;line-height:18px;white-space:nowrap">'
            f'<span style="display:inline-block;width:7px;height:7px;border-radius:50%;background:{dot};'
            f'margin-right:6px;vertical-align:1px"></span>{E(match)} match</span>')


def _card(j: dict) -> str:
    meta = [m for m in (j.get("location"), WORK.get(j.get("work_type") or ""), pay.label(j.get("salary"))) if m]
    meta_html = ' <span style="color:#c7c7cc">&middot;</span> '.join(E(m) for m in meta)
    url = E(j["url"])
    return f'''
<div style="background:#ffffff;border:1px solid #e5e5ea;border-radius:14px;padding:16px 18px;margin:0 0 12px">
  <div style="margin:0 0 8px;overflow:hidden">
    <span style="float:right;margin-left:8px">{_pill(j["match"])}</span>
    <span style="font-size:13px;font-weight:600;color:#5f5f66;line-height:24px">{E(j["company"])}</span>
  </div>
  <a href="{url}" rel="noreferrer" style="display:block;font-size:17px;font-weight:600;line-height:23px;color:#1d1d1f;text-decoration:none;margin:0 0 6px">{E(j["title"])}</a>
  {f'<div style="font-size:14px;line-height:20px;color:#5f5f66;margin:0 0 14px">{meta_html}</div>' if meta_html else ''}
  <a href="{url}" rel="noreferrer" style="display:inline-block;padding:8px 14px;border-radius:9px;background:#0068d6;color:#ffffff;font-size:14px;font-weight:600;text-decoration:none">View posting &rarr;</a>
</div>'''


SEVERAL, REMOTE, OTHER = "Several regions", "Remote", "Other locations"


def group_by_region(jobs: list[dict], region_order: list[str] | None = None) -> list[tuple[str, list[dict]]]:
    """Sections in settings order: each region, then roles in several regions, remote roles, everything else."""
    buckets: dict[str, list[dict]] = {}
    for j in jobs:
        regs = j.get("regions") or []
        key = REMOTE if j.get("work_type") == "remote" else regs[0] if len(regs) == 1 else SEVERAL if regs else OTHER
        buckets.setdefault(key, []).append(j)
    order = list(region_order or []) + [k for k in buckets if k not in (region_order or []) and k not in (SEVERAL, REMOTE, OTHER)]
    order += [SEVERAL, REMOTE, OTHER]
    return [(k, buckets[k]) for k in order if k in buckets]


def _section(title: str, jobs: list[dict], show_title: bool) -> str:
    head = (f'<div style="font-size:13px;font-weight:700;letter-spacing:.3px;text-transform:uppercase;color:#5f5f66;'
            f'margin:18px 6px 10px">{E(title)} <span style="font-weight:600;color:#86868b">&middot; {len(jobs)}</span></div>'
            if show_title else "")
    return head + "".join(_card(j) for j in jobs)


def render(new_jobs: list[dict], errors: dict, app_url: str | None = None,
           region_order: list[str] | None = None) -> tuple[str, str, str]:
    """Return (subject, plain_text, html) for the digest, with roles split into region sections."""
    jobs = sorted(new_jobs, key=lambda j: (ORDER.get(j["match"], 3), -j.get("score", 0)))
    sections = group_by_region(jobs, region_order)
    titled = len(sections) > 1 or bool(region_order)
    counts = {m: sum(1 for j in jobs if j["match"] == m) for m in ORDER}
    summary = ", ".join(f"{n} {m.lower()}" for m, n in counts.items() if n)
    subject = f"JobScanner: {_plural(len(jobs), 'new role')}" if jobs else "JobScanner: some sources failed"
    if counts["High"]:
        subject += f" ({counts['High']} high match{'es' if counts['High'] != 1 else ''})"

    text = [subject]
    for title, group in sections:
        if titled:
            text += ["", f"== {title} ({len(group)}) =="]
        for j in group:
            extra = " | ".join(x for x in (j.get("location"), pay.label(j.get("salary"))) if x)
            text.append(f"[{j['match']}] {j['company']}: {j['title']}" + (f" ({extra})" if extra else "") + f"\n  {j['url']}")
    if errors:
        text += ["", "Sources that failed:"] + [f"- {k}: {v}" for k, v in errors.items()]
    if app_url:
        text += ["", f"Open JobScanner: {app_url}"]

    preheader = (f"{summary}. Top: {jobs[0]['title']} at {jobs[0]['company']}" if jobs else "Some sources failed")
    button = (f'<a href="{E(app_url)}" style="display:inline-block;margin-top:14px;padding:9px 16px;border-radius:10px;'
              f'background:#1d1d1f;color:#ffffff;font-size:14px;font-weight:600;text-decoration:none">Open JobScanner</a>'
              if app_url else "")
    failed = ""
    if errors:
        items = "".join(f'<div style="padding:8px 0;border-top:1px solid #f0f0f2"><strong style="color:#1d1d1f">{E(k)}</strong>'
                        f'<br><span style="color:#86868b;font-size:13px;word-break:break-word">{E(str(v))[:300]}</span></div>'
                        for k, v in errors.items())
        failed = (f'<div style="background:#ffffff;border:1px solid #f3c7c3;border-radius:14px;padding:14px 18px;margin:8px 0 12px">'
                  f'<div style="font-size:15px;font-weight:600;color:#c4281c;margin:0 0 4px">{_plural(len(errors), "source")} failed</div>'
                  f'<div style="font-size:14px;line-height:20px;color:#5f5f66">{items}</div></div>')
    body = f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light only"><meta name="supported-color-schemes" content="light only">
<title>{E(subject)}</title></head>
<body style="margin:0;padding:0;background:#f5f5f7;-webkit-text-size-adjust:100%">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:transparent">{E(preheader)}</div>
<div style="background:#f5f5f7;padding:24px 12px;font-family:{FONT}">
  <div style="max-width:600px;margin:0 auto">
    <div style="padding:4px 6px 18px">
      <div style="font-size:13px;font-weight:600;color:#0068d6;letter-spacing:.2px;margin:0 0 6px">JobScanner</div>
      <div style="font-size:26px;font-weight:700;line-height:32px;color:#1d1d1f;letter-spacing:-.4px">{E(_plural(len(jobs), "new role")) if jobs else "No new roles"}</div>
      {f'<div style="font-size:15px;line-height:22px;color:#5f5f66;margin-top:4px">{E(summary.capitalize())}</div>' if summary else ''}
      {button}
    </div>
    {"".join(_section(t, g, titled) for t, g in sections)}
    {failed}
    <div style="font-size:12px;line-height:18px;color:#86868b;text-align:center;padding:12px 6px 0">
      Sent by JobScanner after today's scan. Roles you've hidden aren't included.
    </div>
  </div>
</div>
</body></html>'''
    return subject, "\n".join(text), body


def send(new_jobs: list[dict], errors: dict, to: str | None = None) -> bool:
    """Send the digest if SMTP is configured. Returns True when an email went out."""
    env = {k: os.environ.get(k) for k in ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASS", "DIGEST_TO",
                                          "DIGEST_FROM", "JOBSCANNER_URL")}
    to = to or env["DIGEST_TO"]
    if not (env["SMTP_HOST"] and to):
        return False
    subject, text, body = render(new_jobs, errors, env["JOBSCANNER_URL"], _region_order())
    msg = EmailMessage()
    msg["Subject"], msg["To"], msg["From"] = subject, to, env["DIGEST_FROM"] or env["SMTP_USER"]
    msg.set_content(text)
    msg.add_alternative(body, subtype="html")
    with smtplib.SMTP(env["SMTP_HOST"], int(env["SMTP_PORT"] or 587), timeout=30) as s:
        s.starttls()
        if env["SMTP_USER"]:
            s.login(env["SMTP_USER"], env["SMTP_PASS"] or "")
        s.send_message(msg)
    return True


def _region_order() -> list[str]:
    try:
        from . import regions, repo
        return regions.names(repo.get_settings()["locations"])
    except Exception:
        return []


def sample(limit: int = 8) -> list[dict]:
    """Recent To Review roles from the database, shaped like a scan's new roles (for previews)."""
    from . import repo
    jobs = repo.list_jobs("inbox", sort="score")["jobs"][:limit]
    return [{"company": j["company"]["name"], "title": j["title"], "url": j["url"], "location": j.get("location"),
             "work_type": j.get("workType"), "salary": j.get("salary"), "match": j["match"], "score": j["score"],
             "regions": j.get("regions") or []}
            for j in jobs]
