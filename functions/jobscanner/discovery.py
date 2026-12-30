"""Find a company's job board and work out how to read it.

Given a company name and/or a URL (home page or careers page):
  1. URL given: fetch it, follow likely "careers / jobs" links (up to a few pages), and look for the
     fingerprints of known applicant tracking systems in links, iframes and scripts.
  2. Name given: probe the public APIs of Greenhouse, Lever, Ashby and SmartRecruiters with slug guesses.
  3. Verify each candidate by calling its adapter and counting postings.

Returns candidates ranked best first. Boards on systems we can't read automatically come back as
type "manual" so the user can still keep a link to them.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from urllib.parse import urljoin, urlparse

from .adapters import ADAPTERS, Http

CAREER_WORDS = re.compile(r"career|jobs?\b|join[- ]?us|join our team|work[- ]with[- ]us|opportunit|hiring|openings|vacanc", re.I)

# (ats_type, regex, builder(match) -> (config, board_url))
SIGNATURES = [
    ("greenhouse", re.compile(r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board(?:/js)?\?for=)?([A-Za-z0-9_-]+)", re.I),
     lambda m: ({"slug": m.group(1)}, f"https://job-boards.greenhouse.io/{m.group(1)}")),
    ("greenhouse", re.compile(r"boards-api\.greenhouse\.io/v1/boards/([A-Za-z0-9_-]+)", re.I),
     lambda m: ({"slug": m.group(1)}, f"https://job-boards.greenhouse.io/{m.group(1)}")),
    ("lever", re.compile(r"jobs\.(?:eu\.)?lever\.co/([A-Za-z0-9._-]+)", re.I),
     lambda m: ({"slug": m.group(1)}, f"https://jobs.lever.co/{m.group(1)}")),
    ("ashby", re.compile(r"jobs\.ashbyhq\.com/([A-Za-z0-9._%-]+)", re.I),
     lambda m: ({"slug": m.group(1)}, f"https://jobs.ashbyhq.com/{m.group(1)}")),
    ("workday", re.compile(r"([a-z0-9-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([A-Za-z0-9_-]+)", re.I),
     lambda m: ({"host": f"{m.group(1)}.{m.group(2)}.myworkdayjobs.com", "tenant": m.group(1), "site": m.group(3)},
                f"https://{m.group(1)}.{m.group(2)}.myworkdayjobs.com/{m.group(3)}")),
    ("smartrecruiters", re.compile(r"(?:jobs|careers)\.smartrecruiters\.com/([A-Za-z0-9_-]+)", re.I),
     lambda m: ({"company": m.group(1)}, f"https://jobs.smartrecruiters.com/{m.group(1)}")),
    ("smartrecruiters", re.compile(r"api\.smartrecruiters\.com/v1/companies/([A-Za-z0-9_-]+)", re.I),
     lambda m: ({"company": m.group(1)}, f"https://jobs.smartrecruiters.com/{m.group(1)}")),
    ("icims", re.compile(r"https?://([a-z0-9-]+)\.icims\.com", re.I),
     lambda m: ({"subdomain": m.group(1)}, f"https://{m.group(1)}.icims.com/jobs/search")),
    ("avature", re.compile(r"(https?://[a-z0-9.-]+)(/[A-Za-z_/-]*?careers[A-Za-z_]*)/SearchJobs", re.I),
     lambda m: ({"base": m.group(1) + m.group(2)}, f"{m.group(1)}{m.group(2)}/SearchJobs")),
    ("oracle", re.compile(r"https?://([a-z0-9.-]+\.oraclecloud\.com)/hcmUI/CandidateExperience/([A-Za-z-]+)/sites/([A-Za-z0-9_-]+)", re.I),
     lambda m: ({"host": m.group(1), "site": m.group(3), **({"lang": m.group(2)} if m.group(2) != "en" else {})},
                f"https://{m.group(1)}/hcmUI/CandidateExperience/{m.group(2)}/sites/{m.group(3)}/jobs")),
    # Known systems without an adapter yet: keep as a manual link.
    ("manual", re.compile(r"https?://apply\.workable\.com/[A-Za-z0-9_-]+", re.I), lambda m: ({}, m.group(0))),
    ("manual", re.compile(r"https?://jobs\.jobvite\.com/[A-Za-z0-9_-]+", re.I), lambda m: ({}, m.group(0))),
    ("manual", re.compile(r"https?://[a-z0-9-]+\.bamboohr\.com/(?:careers|jobs)", re.I), lambda m: ({}, m.group(0))),
    ("manual", re.compile(r"https?://[a-z0-9.-]+\.taleo\.net/[^\s\"'<>]+", re.I), lambda m: ({}, m.group(0))),
    ("manual", re.compile(r"https?://[a-z0-9.-]+\.ultipro\.com/[^\s\"'<>]+", re.I), lambda m: ({}, m.group(0))),
    ("manual", re.compile(r"https?://recruiting\.paylocity\.com/[^\s\"'<>]+", re.I), lambda m: ({}, m.group(0))),
]
BAD_SLUGS = {"embed", "js", "v1", "jobs", "job_board", "api", "assets", "static", "www", "careers", "search"}


@dataclass
class Candidate:
    ats_type: str
    config: dict
    board_url: str
    found_on: str = ""
    postings: int | None = None
    sample_titles: list[str] = field(default_factory=list)
    error: str = ""

    @property
    def key(self):
        return (self.ats_type, tuple(sorted(self.config.items())) or self.board_url)


def find_signatures(html: str, page_url: str = "") -> list[Candidate]:
    out: dict = {}
    for ats, rx, build in SIGNATURES:
        for m in rx.finditer(html):
            if ats not in ("manual", "workday", "avature", "icims") and m.group(1).lower() in BAD_SLUGS:
                continue
            if ats == "icims" and m.group(1).lower() in ("www", "cdn", "static"):
                continue
            cfg, board = build(m)
            c = Candidate(ats, cfg, board, page_url)
            out.setdefault(c.key, c)
    return list(out.values())


def career_links(html: str, base_url: str, limit: int = 6) -> list[str]:
    links = []
    for m in re.finditer(r"<a\b[^>]*href=[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", html, re.I | re.S):
        href, text = m.group(1), re.sub(r"<[^>]+>", " ", m.group(2))
        if CAREER_WORDS.search(href) or CAREER_WORDS.search(text):
            url = urljoin(base_url, href)
            if url.startswith("http") and url not in links:
                links.append(url)
    # prefer links on the same site or on a known ATS host
    host = urlparse(base_url).netloc.split(":")[0].removeprefix("www.")
    links.sort(key=lambda u: (host not in urlparse(u).netloc, len(u)))
    return links[:limit]


def slug_guesses(name: str) -> list[str]:
    base = re.sub(r"\b(inc|llc|corp|corporation|co|company|ltd|group|the)\b\.?", "", name.lower())
    words = re.findall(r"[a-z0-9]+", base)
    if not words:
        return []
    guesses = ["".join(words), "-".join(words), words[0], "".join(words) + "hq", "".join(words) + "inc"]
    return list(dict.fromkeys(g for g in guesses if len(g) > 1))


def _verify(http: Http, c: Candidate) -> Candidate:
    if c.ats_type == "manual":
        return c
    try:
        postings = ADAPTERS[c.ats_type](http, c.config, ["director"], 1)
        c.postings = len(postings)
        c.sample_titles = [p.title for p in postings[:5]]
    except Exception as e:
        c.error = f"{type(e).__name__}: {str(e)[:120]}"
    return c


def discover(name: str = "", url: str = "", http: Http | None = None, max_pages: int = 5) -> dict:
    http = http or Http(delay=0.2)
    candidates: dict = {}
    visited, log = [], []

    if url:
        if not re.match(r"https?://", url):
            url = "https://" + url
        queue = [url]
        while queue and len(visited) < max_pages:
            page = queue.pop(0)
            if page in visited:
                continue
            visited.append(page)
            try:
                r = http.get(page)
            except Exception as e:
                log.append(f"Could not open {page}: {type(e).__name__}")
                continue
            html = r.text + " " + r.url          # final URL after redirects also counts
            for c in find_signatures(html, page):
                candidates.setdefault(c.key, c)
            if not candidates:
                queue += [u for u in career_links(r.text, r.url) if u not in visited]

    if name and not any(c.ats_type != "manual" for c in candidates.values()):
        for slug in slug_guesses(name):
            for ats, cfg, board in (
                ("greenhouse", {"slug": slug}, f"https://job-boards.greenhouse.io/{slug}"),
                ("lever", {"slug": slug}, f"https://jobs.lever.co/{slug}"),
                ("ashby", {"slug": slug}, f"https://jobs.ashbyhq.com/{slug}"),
                ("smartrecruiters", {"company": slug}, f"https://jobs.smartrecruiters.com/{slug}"),
            ):
                c = _verify(http, Candidate(ats, cfg, board, "slug guess"))
                if c.postings:          # only keep guesses that really have jobs
                    candidates.setdefault(c.key, c)

    results = [_verify(http, c) if c.postings is None else c for c in candidates.values()]
    results.sort(key=lambda c: (c.ats_type == "manual", bool(c.error), -(c.postings or 0)))
    if not results:
        log.append("No job board found. Try the company's careers page URL, or add it by hand in Settings.")
    return {"name": name, "url": url, "visited": visited, "candidates": [asdict(c) for c in results], "notes": log}
