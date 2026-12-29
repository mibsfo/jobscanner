"""Starter choices offered by the first-run wizard. Everything here can be edited later in Settings."""

# --------------------------------------------------------------------------- role presets
# Each preset contributes search keywords, title terms and bonus rules. The wizard merges the ones picked.
ROLE_PRESETS = [
    {
        "id": "exec-tech",
        "label": "Technology executive",
        "description": "CTO, CIO, VP or Head of Engineering, Field CTO, Chief Architect",
        "keywords": ["chief technology", "CTO", "field CTO", "vice president engineering", "head of engineering",
                     "chief architect", "CIO"],
        "seniority": [r"chief", r"\bCTO\b", r"\bCIO\b", r"vice president", r"\bVP\b", r"head of", r"\bSVP\b", r"\bEVP\b"],
        "domain": [r"technolog", r"engineer", r"software", r"platform", r"architect", r"\bCTO\b", r"\bCIO\b", r"digital"],
        "bonus": [{"pattern": r"\bCTO\b|chief technology|field cto", "points": 4, "label": "CTO"},
                  {"pattern": r"vice president|\bVP\b|head of|\bSVP\b", "points": 3, "label": "Executive"}],
    },
    {
        "id": "eng-mgmt",
        "label": "Engineering management",
        "description": "Director or Senior Manager of Engineering, Engineering Manager",
        "keywords": ["director of engineering", "engineering manager", "senior engineering manager"],
        "seniority": [r"director", r"manager", r"\blead\b"],
        "domain": [r"engineer", r"software", r"platform", r"infrastructure", r"devops"],
        "bonus": [{"pattern": r"director", "points": 2, "label": "Director"}],
    },
    {
        "id": "senior-ic",
        "label": "Senior individual contributor",
        "description": "Staff, Principal or Distinguished Engineer, Architect",
        "keywords": ["staff engineer", "principal engineer", "distinguished engineer", "solutions architect"],
        "seniority": [r"\bstaff\b", r"principal", r"distinguished", r"\bfellow\b", r"architect"],
        "domain": [r"engineer", r"software", r"architect", r"platform", r"developer"],
        "bonus": [{"pattern": r"principal|distinguished|\bfellow\b", "points": 2, "label": "Principal+"}],
    },
    {
        "id": "product",
        "label": "Product leadership",
        "description": "CPO, VP or Director of Product, Group Product Manager",
        "keywords": ["chief product officer", "vice president product", "director of product", "head of product",
                     "group product manager"],
        "seniority": [r"chief", r"vice president", r"\bVP\b", r"head of", r"director", r"group", r"principal"],
        "domain": [r"product"],
        "bonus": [{"pattern": r"chief product|\bCPO\b|vice president|\bVP\b|head of", "points": 3, "label": "Executive"}],
    },
    {
        "id": "data-ai",
        "label": "Data and AI",
        "description": "Head of AI or Data, Chief Data Officer, ML Engineering lead",
        "keywords": ["head of AI", "chief data officer", "director data science", "machine learning", "AI engineering"],
        "seniority": [r"chief", r"head of", r"director", r"\blead\b", r"principal", r"vice president", r"\bVP\b"],
        "domain": [r"\bAI\b", r"artificial intelligence", r"machine learning", r"\bML\b", r"data", r"gen ?ai", r"agentic"],
        "bonus": [{"pattern": r"\bAI\b|agentic|gen ?ai|artificial intelligence|machine learning", "points": 1, "label": "AI"}],
    },
    {
        "id": "consulting",
        "label": "Consulting and client-facing tech",
        "description": "Partner, Managing Director, Principal, Forward Deployed, Technology Strategy",
        "keywords": ["managing director", "partner", "principal", "forward deployed", "technology strategy",
                     "AI transformation", "director"],
        "seniority": [r"managing director", r"\bpartner\b", r"\bprincipal\b", r"director", r"\blead\b", r"leader",
                      r"forward deployed", r"executive", r"distinguished"],
        "domain": [r"technolog", r"tech\b", r"engineer", r"digital", r"\bAI\b", r"transformation", r"modernization",
                   r"cloud", r"data", r"architect", r"product", r"innovation"],
        "bonus": [{"pattern": r"managing director|\bpartner\b|distinguished", "points": 3, "label": "Partner-level"},
                  {"pattern": r"forward deployed", "points": 3, "label": "Forward deployed"},
                  {"pattern": r"delivery leader|client technical leader", "points": 2, "label": "Partner-track"},
                  {"pattern": r"technology strategy|transformation|modernization", "points": 1, "label": "Transformation"}],
    },
    {
        "id": "public-sector",
        "label": "Public sector focus",
        "description": "Boosts federal, civilian, defense and government roles",
        "keywords": ["federal", "public sector"],
        "seniority": [],
        "domain": [r"federal", r"public sector", r"government", r"civilian"],
        "bonus": [{"pattern": r"federal|public sector|government|civilian|defense", "points": 1, "label": "Public sector"}],
    },
]

# Title terms that usually mean "not this kind of tech leadership role". Pre-checked in the wizard.
DEFAULT_EXCLUDE = [
    r"\btax\b", r"audit", r"accounting", r"actuar", r"payroll", r"recruit", r"talent acq", r"paralegal", r"legal",
    r"intern\b", r"analyst", r"sales director", r"account executive", r"finance", r"procurement", r"facilities",
]

# --------------------------------------------------------------------------- location examples
# Shown as one-click suggestions in the wizard. Users can type any place; the wizard builds the pattern.
LOCATION_PRESETS = [
    {"label": "Washington, DC metro",
     "places": ["Washington", "DC", "D.C.", "District of Columbia", "McLean", "Arlington", "Rosslyn", "Tysons",
                "Reston", "Herndon", "Alexandria", "Falls Church", "Chantilly", "Fairfax", "Bethesda", "Rockville",
                "Silver Spring", "Columbia, MD", "Baltimore", "Annapolis"]},
    {"label": "New York City", "places": ["New York", "NYC", "Manhattan", "Brooklyn", "Jersey City"]},
    {"label": "San Francisco Bay Area",
     "places": ["San Francisco", "Oakland", "San Jose", "Palo Alto", "Mountain View", "Sunnyvale", "Menlo Park", "Silicon Valley"]},
    {"label": "Boston", "places": ["Boston", "Cambridge, MA", "Somerville"]},
    {"label": "Seattle–Tacoma",
     "places": ["Seattle", "Tacoma", "Bellevue", "Redmond", "Kirkland", "Bothell", "Renton", "Everett", "Issaquah",
                "Lynnwood", "Kent, WA", "Federal Way", "Tukwila", "SeaTac", "Puyallup", "Olympia"]},
    {"label": "Chicago", "places": ["Chicago"]},
    {"label": "Austin", "places": ["Austin"]},
    {"label": "Los Angeles", "places": ["Los Angeles", "Santa Monica", "Culver City", "Irvine"]},
    {"label": "Las Vegas", "places": ["Las Vegas", "Henderson"]},
    {"label": "Atlanta", "places": ["Atlanta", "Alpharetta"]},
]

# --------------------------------------------------------------------------- company catalog
# Lives in catalog/companies.json so it can grow by pull request and be checked weekly in CI.
def load_catalog() -> list[dict]:
    import json
    from .config import CATALOG_FILE
    return json.loads(CATALOG_FILE.read_text())["groups"]


COMPANY_CATALOG = load_catalog()


def build_scoring(role_ids: list[str], extra_keywords: list[str], exclude: list[str]) -> dict:
    """Merge the chosen role presets into a scoring settings block."""
    from .defaults import SCORING
    picked = [p for p in ROLE_PRESETS if p["id"] in role_ids] or [ROLE_PRESETS[0]]
    uniq = lambda xs: list(dict.fromkeys(x for x in xs if x))
    bonus, seen = [], set()
    for p in picked:
        for b in p["bonus"]:
            if b["pattern"] not in seen:
                seen.add(b["pattern"]); bonus.append(b)
    return {
        **SCORING,
        "keywords": uniq([k for p in picked for k in p["keywords"]] + extra_keywords),
        # user-typed keywords also count as title terms, so a title containing one always qualifies
        "seniority": uniq([s for p in picked for s in p["seniority"]] + [_rx(k) for k in extra_keywords]),
        "domain": uniq([d for p in picked for d in p["domain"]] + [_rx(k) for k in extra_keywords]),
        "exclude": uniq(exclude),
        "bonus": bonus,
        "roles": [p["id"] for p in picked],
    }


def _rx(text: str) -> str:
    import re
    return re.escape(text.strip()).replace(r"\ ", r"\s+")


def location_item(label: str, places: list[str], bonus: int = 2) -> dict:
    """Turn a list of place names into a locations-of-interest entry."""
    import re
    parts = []
    for p in places:
        p = p.strip()
        if not p:
            continue
        esc = re.escape(p).replace(r"\ ", " ")
        parts.append(rf"\b{esc}\b" if len(p) <= 3 else esc)   # short tokens like DC need word boundaries
    return {"label": label.strip() or ", ".join(places[:2]), "pattern": "|".join(parts), "bonus": bonus,
            "places": places}
