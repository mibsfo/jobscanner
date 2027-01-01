"""Title/location scoring, work-type detection and title similarity."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

_STOP = {"and", "of", "the", "for", "to", "a", "an", "in", "&", "-", "|", "with", "on", "at", "us"}


def detect_work_type(*texts: str) -> str:
    t = " ".join(x for x in texts if x).lower()
    if re.search(r"\bhybrid\b", t):
        return "hybrid"
    if re.search(r"\bremote\b|\bvirtual\b|work from home|telework|anywhere in the u", t):
        return "remote"
    if re.search(r"on[- ]?site|in[- ]office|onsite", t):
        return "onsite"
    return "unknown"


def normalize_title(title: str) -> str:
    """Lowercase word set used by 'Ignore similar' (order and punctuation dropped)."""
    words = re.findall(r"[a-z0-9+#]+", (title or "").lower())
    return " ".join(sorted({w for w in words if w not in _STOP}))


def similar(a_norm: str, b_norm: str, threshold: float = 0.82) -> bool:
    if not a_norm or not b_norm:
        return False
    a, b = set(a_norm.split()), set(b_norm.split())
    jacc = len(a & b) / max(1, len(a | b))
    if jacc >= threshold:
        return True
    m, need = SequenceMatcher(None, a_norm, b_norm), threshold + 0.08
    return m.real_quick_ratio() >= need and m.quick_ratio() >= need and m.ratio() >= need    # cheap upper bounds first


def match_label(score: int, thresholds: dict) -> str:
    if score >= thresholds.get("high", 7):
        return "High"
    if score >= thresholds.get("medium", 5):
        return "Medium"
    return "Low"


@dataclass
class Result:
    keep: bool
    score: int = 0
    match: str = "Low"
    work_type: str = "unknown"
    reasons: list[str] = field(default_factory=list)
    drop_reason: str = ""


class Scorer:
    def __init__(self, settings: dict):
        s = settings["scoring"]
        rx = lambda xs: re.compile("|".join(f"(?:{x})" for x in xs), re.I) if xs else re.compile(r"(?!)")
        self.sen, self.dom, self.exc = rx(s["seniority"]), rx(s["domain"]), rx(s["exclude"])
        self.bonus = [(re.compile(b["pattern"], re.I), int(b["points"]), b.get("label", "")) for b in s["bonus"]]
        self.min_score = int(s["min_score"])
        self.thresholds = s["thresholds"]
        locs = settings["locations"]
        self.locs = [(re.compile(l["pattern"], re.I), int(l.get("bonus", 0)), l["label"]) for l in locs["items"]]
        self.require_loc = bool(locs.get("require_match"))
        self.work_types = settings["work_types"]

    def score(self, title: str, location: str, extra_text: str = "") -> Result:
        wt = detect_work_type(location, title, extra_text)
        if not (self.sen.search(title) and self.dom.search(title)):
            return Result(False, work_type=wt, drop_reason="title")
        if self.exc.search(title):
            return Result(False, work_type=wt, drop_reason="excluded")
        wt_cfg = self.work_types.get(wt, {"enabled": True, "bonus": 0})
        if not wt_cfg.get("enabled", True):
            return Result(False, work_type=wt, drop_reason="work_type")
        pts, why = 2, []
        for r, n, label in self.bonus:
            if r.search(title):
                pts += n
                why.append(label)
        loc_hit = next(((n, label) for r, n, label in self.locs if location and r.search(location)), None)
        if loc_hit:
            pts += loc_hit[0]
            why.append(loc_hit[1])
        elif self.require_loc and wt != "remote":
            return Result(False, work_type=wt, drop_reason="location")
        if wt_cfg.get("bonus"):
            pts += int(wt_cfg["bonus"])
            why.append(wt.capitalize())
        keep = pts >= self.min_score
        return Result(keep, pts, match_label(pts, self.thresholds), wt, why, "" if keep else "score")
