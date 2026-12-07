from jobscanner import defaults, presets
from jobscanner.scoring import Scorer, detect_work_type, match_label, normalize_title, similar


def settings(**over):
    s = {"scoring": presets.build_scoring(["exec-tech", "consulting"], ["forward deployed engineer"], presets.DEFAULT_EXCLUDE),
         "locations": {"items": [presets.location_item("DC", ["Washington", "DC", "McLean"])], "require_match": False},
         "work_types": defaults.WORK_TYPES}
    s.update(over)
    return s


def test_work_type_detection():
    assert detect_work_type("Remote, US") == "remote"
    assert detect_work_type("McLean, VA (Hybrid)") == "hybrid"
    assert detect_work_type("On-site in Austin") == "onsite"
    assert detect_work_type("Austin, TX") == "unknown"


def test_title_similarity():
    a, b = normalize_title("Director, AI Engineering"), normalize_title("AI Engineering Director")
    assert a == b and similar(a, b)
    assert not similar(normalize_title("Director of Finance"), normalize_title("Chief Technology Officer"))


def test_scorer_keeps_and_drops():
    sc = Scorer(settings())
    cto = sc.score("Chief Technology Officer", "Washington, DC")
    assert cto.keep and cto.match == "High" and "DC" in cto.reasons
    assert not sc.score("Senior Tax Director", "Remote").keep           # excluded word
    assert not sc.score("Barista", "Washington").keep                    # no level or field
    assert sc.score("Forward Deployed Engineer", "Remote").keep          # custom keyword counts


def test_location_word_boundaries():
    item = presets.location_item("DC", ["DC", "Washington"])
    import re
    rx = re.compile(item["pattern"], re.I)
    assert rx.search("Washington, DC") and not rx.search("Dcode HQ, Boston")


def test_require_location_and_work_types():
    s = settings(locations={"items": [presets.location_item("DC", ["Washington"])], "require_match": True})
    sc = Scorer(s)
    assert not sc.score("VP of Engineering", "Austin, TX").keep
    assert sc.score("VP of Engineering", "Remote").keep
    wt = {k: dict(v) for k, v in defaults.WORK_TYPES.items()}
    wt["remote"]["enabled"] = False
    assert not Scorer(settings(work_types=wt)).score("VP of Engineering", "Remote").keep


def test_match_labels():
    th = {"high": 7, "medium": 5}
    assert [match_label(x, th) for x in (8, 5, 4)] == ["High", "Medium", "Low"]
