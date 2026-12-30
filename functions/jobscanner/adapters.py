"""One adapter per applicant-tracking system. Each returns a list of Posting.

Adapters only fetch and normalize; scoring and storage happen elsewhere.
Every adapter gets: http (Http), cfg (the company's `config` JSON), keywords, max_pages.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import time
from dataclasses import dataclass, field
from urllib.parse import quote, urljoin

import requests
from bs4 import BeautifulSoup

from . import salary

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")


@dataclass
class Posting:
    external_id: str
    title: str
    url: str
    location: str = ""
    posted_text: str = ""
    raw: dict = field(default_factory=dict)
    salary: dict | None = None          # {"min", "max", "text"} in annual USD, when the source states it


class Http:
    def __init__(self, delay: float = 0.6):
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
        self.delay = delay

    def get(self, url, **kw):
        time.sleep(self.delay)
        r = self.s.get(url, timeout=30, **kw)
        r.raise_for_status()
        return r

    def post(self, url, **kw):
        time.sleep(self.delay)
        r = self.s.post(url, timeout=30, **kw)
        r.raise_for_status()
        return r


def _soup(text: str) -> BeautifulSoup:
    return BeautifulSoup(text, "html.parser")


def _clean(s) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def _kws(cfg: dict, keywords: list[str]) -> list[str]:
    return list(dict.fromkeys(list(keywords) + list(cfg.get("extra_keywords", []))))


# --------------------------------------------------------------------------- ATS adapters
def workday(http: Http, cfg, keywords, max_pages):
    """Workday CXS API. Optional config: search_keywords (replaces your keywords for this company),
    search_prefix (prepended to every search, e.g. a brand on a shared parent-company site) and
    title_regex (keep only titles that match, e.g. "^Oliver Wyman")."""
    host, tenant, site = cfg["host"], cfg["tenant"], cfg["site"]
    api = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
    prefix = (cfg.get("search_prefix") or "").strip()
    keep = re.compile(cfg["title_regex"], re.I) if cfg.get("title_regex") else None
    out = {}
    for kw in cfg.get("search_keywords") or _kws(cfg, keywords):
        for page in range(max_pages):
            body = {"appliedFacets": {}, "limit": 20, "offset": page * 20, "searchText": f"{prefix} {kw}".strip()}
            posts = http.post(api, json=body, headers={"Accept": "application/json"}).json().get("jobPostings") or []
            for p in posts:
                if keep and not keep.search(p.get("title", "")):
                    continue
                path = p.get("externalPath", "")
                out[path] = Posting(path.rsplit("_", 1)[-1], p.get("title", ""), f"https://{host}/{site}{path}",
                                    p.get("locationsText", ""), p.get("postedOn", ""), p)
            if len(posts) < 20:
                break
    return list(out.values())


def greenhouse(http: Http, cfg, keywords, max_pages):
    j = http.get(f"https://boards-api.greenhouse.io/v1/boards/{cfg['slug']}/jobs?content=true").json()
    out = []
    for p in j.get("jobs", []):
        content = p.pop("content", "") or ""          # full description: read for pay, then dropped
        out.append(Posting(str(p["id"]), p["title"], p["absolute_url"], (p.get("location") or {}).get("name", ""),
                           (p.get("updated_at") or "")[:10], p, salary.parse(content)))
    return out


def lever(http: Http, cfg, keywords, max_pages):
    j = http.get(f"https://api.lever.co/v0/postings/{cfg['slug']}?mode=json").json()
    out = []
    for p in j:
        cats = p.get("categories") or {}
        loc = cats.get("location", "")
        if p.get("workplaceType"):
            loc = f"{loc} ({p['workplaceType']})".strip()
        sr = p.get("salaryRange") or {}
        pay = (salary.from_values(sr.get("min"), sr.get("max"), sr.get("interval", ""), sr.get("currency", "USD"))
               if sr else None) or salary.parse(" ".join(str(p.get(k) or "") for k in ("additionalPlain", "descriptionPlain")))
        out.append(Posting(p["id"], p["text"], p["hostedUrl"], loc,
                           dt.datetime.fromtimestamp(p.get("createdAt", 0) / 1000).date().isoformat(), p, pay))
    return out


def ashby(http: Http, cfg, keywords, max_pages):
    j = http.get(f"https://api.ashbyhq.com/posting-api/job-board/{cfg['slug']}?includeCompensation=true").json()
    out = []
    for p in j.get("jobs", []):
        if not p.get("isListed", True):
            continue
        loc = p.get("location", "")
        if p.get("workplaceType"):
            loc = f"{loc} ({p['workplaceType']})".strip()
        elif p.get("isRemote"):
            loc = f"{loc} (Remote)".strip()
        out.append(Posting(p["id"], p["title"], p.get("jobUrl", ""), loc, (p.get("publishedAt") or "")[:10], p,
                           _ashby_pay(p.get("compensation") or {})))
    return out


def _ashby_pay(comp: dict) -> dict | None:
    for c in comp.get("summaryComponents") or []:
        if str(c.get("compensationType", "")).lower() == "salary":
            pay = salary.from_values(c.get("minValue"), c.get("maxValue"), c.get("interval", ""), c.get("currencyCode", "USD"))
            if pay:
                return pay
    return salary.parse(comp.get("compensationTierSummary") or "")


_AV_FIELD = re.compile(r"\b(Location|Posted Date|Remote Type|Req #)(?:\s*:|(?<=#))\s*([^•|]+?)\s*(?=•|\||\bApply\b|$)", re.I)


def _avature_card(text: str) -> dict:
    """Pull 'Location: X • Posted Date: MM/DD/YYYY • Remote Type: Hybrid' style fields from a result card."""
    f = {m.group(1).lower(): m.group(2).strip() for m in _AV_FIELD.finditer(text)}
    if "location" not in f:                      # Deloitte style: "... | City, ST"
        m = re.search(r"\|\s*([^|]+)$", text)
        if m:
            f["location"] = m.group(1).strip()
    return f


def avature(http: Http, cfg, keywords, max_pages):
    """Avature career sites (Deloitte, ManTech): /SearchJobs/<keyword> is server-rendered.
    Some sites ignore the page size and show a few results per page, so page with jobOffset until the
    reported total (or an empty page), up to cfg["max_pages"] pages per keyword."""
    base = cfg["base"].rstrip("/")
    page_cap = int(cfg.get("max_pages", max(max_pages, 10)))
    out = {}
    for kw in cfg.get("search_keywords") or _kws(cfg, keywords):
        offset = 0
        for _ in range(page_cap):
            r = http.get(f"{base}/SearchJobs/{quote(kw)}?listFilterMode=1&jobRecordsPerPage=100&jobOffset={offset}")
            total_m = re.search(r'aria-label="(\d[\d,]*) results"', r.text)
            total = int(total_m.group(1).replace(",", "")) if total_m else None
            found = 0
            for a in _soup(r.text).select('a[href*="/JobDetail/"]'):
                t = _clean(a.get_text())
                if not t:
                    continue
                href = urljoin(base + "/", a["href"]).split("?")[0].split("#")[0]   # drop tracking params
                box = a.find_parent("article") or a.parent
                card = _clean(box.get_text(" ")) if box else ""
                f = _avature_card(card)
                posted = f.get("posted date", "")
                m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})$", posted)
                if m:
                    posted = f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
                jid = href.rstrip("/").rsplit("/", 1)[-1]
                found += 1
                out[jid] = Posting(jid, t, href, f.get("location", ""), posted,
                                   {"title": t, "href": href, "card": card, "remoteType": f.get("remote type", ""),
                                    "req": f.get("req #", "")})
            offset += found
            if not found or (total is not None and offset >= total) or (total is None and found >= 100):
                break
    return list(out.values())


def kpmg(http: Http, cfg, keywords, max_pages):
    """kpmguscareers.com: WordPress page with server-rendered job cards."""
    out = {}
    for kw in _kws(cfg, keywords):
        r = http.get(f"https://www.kpmguscareers.com/job-search/?keyword={quote(kw)}")
        for title_el in _soup(r.text).select(".h4"):
            a, node = title_el.find_parent("a", href=re.compile("jobdetail", re.I)), title_el
            for _ in range(5):
                if a:
                    break
                node = node.parent
                if node is None:
                    break
                a = node.find("a", href=re.compile("jobdetail", re.I))
            m = re.search(r"jobId=(\d+)", a.get("href", "")) if a else None
            if not m:
                continue
            card = a if title_el in a.descendants else node
            loc_el = card.select_one(".text-xs") if card else None
            jid, title = m.group(1), _clean(title_el.get_text())
            out[jid] = Posting(jid, title, f"https://www.kpmguscareers.com/jobdetail/?jobId={jid}",
                               _clean(loc_el.get_text()) if loc_el else "", "",
                               {"title": title, "jobId": jid, "card": _clean(card.get_text(" ")) if card else ""})
    return list(out.values())


def ey(http: Http, cfg, keywords, max_pages):
    """EY (SAP SuccessFactors). US roles only."""
    out = {}
    for kw in _kws(cfg, keywords):
        for page in range(max_pages):
            rows = _soup(http.get(f"https://careers.ey.com/ey/search/?q={quote(kw)}&startrow={page * 25}").text
                         ).select("tr.data-row")
            for tr in rows:
                a = tr.select_one("a.jobTitle-link")
                if not a:
                    continue
                loc_el, date_el = tr.select_one(".jobLocation"), tr.select_one(".jobDate")
                loc = _clean(loc_el.get_text()) if loc_el else ""
                if not re.search(r",\s*US\b", loc):
                    continue
                href = urljoin("https://careers.ey.com", a["href"])
                jid = (re.search(r"/(\d+)/?$", href) or [None, href])[1]
                title = _clean(a.get_text())
                posted = _clean(date_el.get_text()) if date_el else ""
                out[jid] = Posting(jid, title, href, loc, posted,
                                   {"title": title, "href": href, "location": loc, "date": posted})
            if len(rows) < 25:
                break
    return list(out.values())


def ibm(http: Http, cfg, keywords, max_pages):
    out = {}
    for kw in _kws(cfg, keywords):
        body = {
            "appId": "careers", "scopes": ["careers2"], "size": 50, "sort": [{"_score": "desc"}],
            "query": {"bool": {"must": [{"simple_query_string": {"query": kw, "fields": [
                "keywords^1", "body^1", "url^2", "description^2", "h1s_content^2", "title^3", "field_text_01"]}}]}},
            "post_filter": {"bool": {"must": [{"term": {"field_keyword_05": "United States"}}]}},
            "_source": ["_id", "title", "url", "field_keyword_08", "field_keyword_17", "field_keyword_18",
                        "field_keyword_19", "dcdate"],
        }
        for h in http.post("https://www-api.ibm.com/search/api/v2", json=body).json().get("hits", {}).get("hits", []):
            s = h["_source"]
            jid = (re.search(r"jobId=(\d+)", s.get("url", "")) or [None, s.get("url")])[1]
            loc = s.get("field_keyword_19", "")
            if s.get("field_keyword_17"):          # Remote / Hybrid / On-site
                loc = f"{loc} ({s['field_keyword_17']})"
            out[jid] = Posting(jid, s.get("title", ""), s.get("url", ""), loc, s.get("dcdate", ""), s)
    return list(out.values())


def mckinsey(http: Http, cfg, keywords, max_pages):
    api = "https://gateway.mckinsey.com/apigw-x0cceuow60/v1/api/jobs/search"
    hdr = {"Origin": "https://www.mckinsey.com", "Referer": "https://www.mckinsey.com/careers/search-jobs",
           "Accept": "application/json"}
    out = {}
    for kw in _kws(cfg, keywords):
        for d in http.get(f"{api}?pageSize=100&start=1&lang=en&q={quote(kw)}", headers=hdr).json().get("docs") or []:
            if "United States" not in (d.get("countries") or []):
                continue
            d = {k: v for k, v in d.items() if k not in ("whoYouWillWorkWith", "whatYouWillDo", "yourBackground")}
            out[d["jobID"]] = Posting(d["jobID"], d.get("title", ""),
                                      f"https://www.mckinsey.com/careers/search-jobs/jobs/{d.get('friendlyURL', '')}",
                                      ", ".join(d.get("cities") or []), "", d)
    return list(out.values())


def bcg(http: Http, cfg, keywords, max_pages):
    """BCG (Phenom): job data is embedded as phApp.ddo JSON in the search page."""
    out = {}
    for kw in _kws(cfg, keywords):
        for page in range(max_pages):
            r = http.get(f"https://careers.bcg.com/global/en/search-results?keywords={quote(kw)}&from={page * 10}&s=1")
            m = re.search(r"phApp\.ddo\s*=\s*(\{.*?\});\s*phApp", r.text, re.S)
            if not m:
                break
            jobs = (json.loads(m.group(1)).get("eagerLoadRefineSearch") or {}).get("data", {}).get("jobs", [])
            for j in jobs:
                locs = " / ".join(j.get("multi_location") or [j.get("location", "")])
                if "United States" not in (j.get("country", "") + locs):
                    continue
                j = {k: v for k, v in j.items() if k not in ("ml_job_parser", "descriptionTeaser")}
                out[j["jobId"]] = Posting(str(j["jobId"]), j.get("title", ""),
                                          f"https://careers.bcg.com/global/en/job/{j['jobId']}",
                                          locs, (j.get("postedDate") or "")[:10], j)
            if len(jobs) < 10:
                break
    return list(out.values())


def bain(http: Http, cfg, keywords, max_pages):
    """Bain JSON API (site sits behind Cloudflare; may return 403 to scripts)."""
    out = {}
    for page in range(12):
        res = http.get(f"https://www.bain.com/en/api/jobsearch/keyword/get?start={page}&results=50"
                       "&filters=&searchValue=", headers={"Accept": "application/json"}).json().get("results") or []
        for r in res:
            loc = ", ".join(x.strip() for x in (r.get("Location") or []))
            r = {k: v for k, v in r.items() if k != "JobDescription"}
            out[r["JobId"]] = Posting(str(r["JobId"]), r.get("JobTitle", ""),
                                      f"https://www.bain.com/careers/find-a-role/position/?jobid={r['JobId']}",
                                      loc, "", r)
        if len(res) < 50:
            break
    us = r"Boston|New York|Washington|Chicago|Atlanta|Austin|Dallas|Houston|Los Angeles|San Francisco|Seattle|Denver|Remote"
    return [p for p in out.values() if re.search(us, p.location)]


def icims(http: Http, cfg, keywords, max_pages):
    base = f"https://{cfg['subdomain']}.icims.com"
    out = {}
    for kw in _kws(cfg, keywords):
        for page in range(max_pages):
            r = http.get(f"{base}/jobs/search?ss=1&searchKeyword={quote(kw)}&in_iframe=1&pr={page}")
            found = 0
            for a in _soup(r.text).select('a[href*="/jobs/"]'):
                m = re.search(r"/jobs/(\d+)/([^/?]+)/job", a.get("href", ""))
                if not m or m.group(1) in out:
                    continue
                h = a.find(["h2", "h3"])
                title = _clean(h.get_text()) if h else _clean(a.get_text())
                if not title or title.lower() == "job title":
                    title = m.group(2).replace("-", " ").title()
                out[m.group(1)] = Posting(m.group(1), title, f"{base}/jobs/{m.group(1)}/{m.group(2)}/job", "", "",
                                          {"title": title, "slug": m.group(2)})
                found += 1
            if not found:
                break
    return list(out.values())


def smartrecruiters(http: Http, cfg, keywords, max_pages):
    """SmartRecruiters public postings API (paged, 100 per page)."""
    cid, out = cfg["company"], []
    for page in range(max(max_pages, 1) * 3):
        j = http.get(f"https://api.smartrecruiters.com/v1/companies/{quote(cid)}/postings?limit=100&offset={page * 100}").json()
        for p in j.get("content") or []:
            loc = (p.get("location") or {})
            text = loc.get("fullLocation") or ", ".join(x for x in (loc.get("city"), loc.get("region"), loc.get("country")) if x)
            if loc.get("remote"):
                text += " (Remote)"
            elif loc.get("hybrid"):
                text += " (Hybrid)"
            p = {k: v for k, v in p.items() if k != "customField"}
            out.append(Posting(str(p["id"]), p.get("name", ""), f"https://jobs.smartrecruiters.com/{cid}/{p['id']}",
                               text, (p.get("releasedDate") or "")[:10], p))
        if len(j.get("content") or []) < 100:
            break
    return out


def oracle(http: Http, cfg, keywords, max_pages):
    """Oracle Recruiting Cloud (JPMorgan Chase): the public JSON API the site's own search page calls.
    Optional config: location_id (Oracle's id for a country, state or city; keeps only roles listed there),
    search_keywords (replaces your keywords for this company) and max_pages."""
    host, site = cfg["host"], cfg["site"]
    lang, size = cfg.get("lang", "en"), 200                    # the API returns at most 200 per request
    api = f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
    where = f",selectedLocationsFacet={cfg['location_id']}" if cfg.get("location_id") else ""
    out = {}
    for kw in cfg.get("search_keywords") or _kws(cfg, keywords):
        term = quote('"' + kw.replace('"', "") + '"', safe="")   # encoded: , and ; separate finder arguments
        for page in range(int(cfg.get("max_pages", max_pages))):
            r = http.get(f"{api}?onlyData=true&expand=requisitionList.secondaryLocations&finder=findReqs;"
                         f"siteNumber={site},limit={size},offset={page * size},sortBy=RELEVANCY{where},keyword={term}",
                         headers={"Accept": "application/json"}).json()
            res = (r.get("items") or [{}])[0]
            jobs = res.get("requisitionList") or []
            for p in jobs:
                jid = str(p["Id"])
                locs = [p.get("PrimaryLocation")] + [x.get("Name") for x in p.get("secondaryLocations") or []]
                loc = " / ".join(dict.fromkeys(x for x in locs if x))
                if p.get("WorkplaceType"):
                    loc = f"{loc} ({p['WorkplaceType']})".strip()
                raw = {k: v for k, v in p.items() if v not in (None, "", []) and k not in ("secondaryLocations", "workLocation")}
                out[jid] = Posting(jid, _clean(p.get("Title")),
                                   f"https://{host}/hcmUI/CandidateExperience/{lang}/sites/{site}/job/{jid}",
                                   loc, (p.get("PostedDate") or "")[:10], raw)
            if len(jobs) < size or (page + 1) * size >= (res.get("TotalJobsCount") or 0):
                break
    return list(out.values())


ADAPTERS = {
    "smartrecruiters": smartrecruiters,
    "workday": workday, "greenhouse": greenhouse, "lever": lever, "ashby": ashby, "avature": avature,
    "kpmg": kpmg, "ey": ey, "ibm": ibm, "mckinsey": mckinsey, "bcg": bcg, "bain": bain, "icims": icims,
    "oracle": oracle,
}
# "manual" companies are listed in the UI but not scanned.
ATS_TYPES = sorted(ADAPTERS) + ["manual"]
