# Adding companies

## The easy way

Settings, Companies, **Add company**, then **Detect job board** with a company name or careers page URL.
The setup wizard's **Find a company** does the same. If nothing is found, paste the URL of the page that
lists the jobs (not the home page), or fill the fields by hand.

## Supported job systems

| Type | Config | Where to find it |
| --- | --- | --- |
| `greenhouse` | `{"slug": "acme"}` | `job-boards.greenhouse.io/<slug>` or a `boards.greenhouse.io/embed/job_board?for=<slug>` embed |
| `lever` | `{"slug": "acme"}` | `jobs.lever.co/<slug>` |
| `ashby` | `{"slug": "acme"}` | `jobs.ashbyhq.com/<slug>` |
| `smartrecruiters` | `{"company": "Acme"}` | `jobs.smartrecruiters.com/<company>` |
| `workday` | `{"host": "acme.wd1.myworkdayjobs.com", "tenant": "acme", "site": "External"}` | `https://<host>/<site>` |
| `icims` | `{"subdomain": "careers-acme"}` | `<subdomain>.icims.com` |
| `avature` | `{"base": "https://careers.acme.com/en_US/careers"}` | the part before `/SearchJobs` |
| `oracle` | `{"host": "acme.fa.oraclecloud.com", "site": "CX_1001"}` | `https://<host>/hcmUI/CandidateExperience/en/sites/<site>` |
| `kpmg`, `ey`, `ibm`, `mckinsey`, `bcg`, `bain` | `{}` | one company each |
| `manual` | `{}` | listed with a board link, never scanned |

Any config can add `"extra_keywords": ["..."]` to search extra terms at that company only.
Test a company with `jobscanner scan --check --only "Acme"`.

## Writing a reader for a new system

1. Add a function to `functions/jobscanner/adapters.py`:
   `def mysystem(http, cfg, keywords, max_pages) -> list[Posting]`. Use `http.get` / `http.post`
   (they add a delay and a browser user agent). Keep `raw` small: drop long descriptions.
2. Register it in `ADAPTERS`.
3. Add its fingerprint regex to `SIGNATURES` in `discovery.py` so detection finds it.
4. Prefer public JSON endpoints the site's own pages call over HTML scraping; they change less often.

## Adding a company to the shared catalog

The setup wizard offers the companies in `functions/jobscanner/catalog/companies.json`. To add one for
everybody, open a pull request with an entry in the right group:

```json
{"slug": "acme", "name": "Acme", "category": "tech", "ats_type": "greenhouse",
 "config": {"slug": "acme"}, "board_url": "https://job-boards.greenhouse.io/acme"}
```

Then check it reads:

```bash
jobscanner catalog-check --only Acme
pytest tests/test_catalog.py
```

CI validates the file on every pull request. Every Monday the **Catalog check** workflow runs each entry
against its live job board and opens (or comments on) an issue labeled `catalog-check` listing the entries
that failed, so broken readers get noticed quickly.

## Per-company search options

Readers that search by keyword (Workday, Avature, iCIMS, Oracle and the custom readers) use your scoring keywords.
For a big board where that means many requests, set your own in the company's config:

```json
{"base": "https://careers.mantech.com/en_US/careers", "search_keywords": ["director", "vice president", "chief"], "max_pages": 20}
```

`search_keywords` replaces the global list for that company (Avature, Workday and Oracle); `max_pages` caps pages per keyword (Avature and Oracle).

Oracle sites can also be limited to one country, state or city with `"location_id"`. Its
ids are listed under `locationsFacet` in the reply from
`https://<host>/hcmRestApi/resources/latest/recruitingCEJobRequisitions?onlyData=true&expand=requisitionList&finder=findReqs;siteNumber=<site>,facetsList=LOCATIONS,limit=1`.
For example, `"location_id": "300000000289738"` keeps JPMorgan Chase to United States roles.

When a brand shares its parent company's Workday site, narrow the search and the results:

```json
{"host": "mmc.wd1.myworkdayjobs.com", "tenant": "mmc", "site": "MMC", "search_prefix": "Oliver Wyman", "title_regex": "Oliver Wyman"}
```
