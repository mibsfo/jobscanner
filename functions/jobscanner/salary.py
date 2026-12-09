"""Salary extraction and the minimum-salary filter.

Only US-dollar amounts are read. Hourly rates are annualized (x 2080). A posting with no salary is never
filtered out; one is hidden when the top of its posted range is more than `tolerance_pct` below the minimum.
"""
from __future__ import annotations

import html
import re

HOURS_PER_YEAR = 2080
_AMOUNT = r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?\s?[kK]\b|\d+(?:\.\d+)?)"
_CUR = r"(?:\$|USD\s?\$?)"
_RANGE = re.compile(rf"{_CUR}\s?{_AMOUNT}(?:\s*(?:-|–|—|to|and)\s*{_CUR}?\s?{_AMOUNT})?", re.I)
_HOURLY = re.compile(r"^\s*(?:USD\s*)?(?:/\s?(?:hr|hour)\b|per\s+hour|an\s+hour|hourly)", re.I)
_TAG = re.compile(r"<[^>]+>")


def _num(s: str) -> float:
    s = s.replace(",", "").strip()
    return float(s[:-1].strip()) * 1000 if s[-1:] in "kK" else float(s)


def parse(text: str) -> dict | None:
    """Find salary figures in free text. Returns {"min", "max", "text"} in annual USD, or None."""
    if not text:
        return None
    text = _TAG.sub(" ", html.unescape(text))
    lows, highs, snippets = [], [], []
    for m in _RANGE.finditer(text):
        a = _num(m.group(1))
        b = _num(m.group(2)) if m.group(2) else None
        if _HOURLY.match(text[m.end():m.end() + 14]):
            a, b = a * HOURS_PER_YEAR, (b * HOURS_PER_YEAR if b else None)
        vals = [v for v in (a, b) if v is not None and 20_000 <= v <= 2_000_000]
        if not vals:
            continue
        lows.append(min(vals))
        highs.append(max(vals))
        snippets.append(" ".join(m.group(0).split()))
    if not lows:
        return None
    return {"min": int(min(lows)), "max": int(max(highs)), "text": "; ".join(dict.fromkeys(snippets))[:120]}


def from_values(lo, hi, interval: str = "", currency: str = "USD") -> dict | None:
    """Structured salary (e.g. Lever salaryRange, Ashby compensation)."""
    if (currency or "USD").upper() != "USD" or (lo is None and hi is None):
        return None
    mult = HOURS_PER_YEAR if re.search(r"hour", interval or "", re.I) else 1
    if re.search(r"month", interval or "", re.I):
        mult = 12
    lo = float(lo) * mult if lo is not None else None
    hi = float(hi) * mult if hi is not None else None
    vals = [v for v in (lo, hi) if v]
    if not vals:
        return None
    return {"min": int(min(vals)), "max": int(max(vals)), "text": label({"min": min(vals), "max": max(vals)})}


def from_raw(raw) -> dict | None:
    """Fallback: look for salary text anywhere in a posting's raw data."""
    parts: list[str] = []

    def walk(x):
        if isinstance(x, str):
            if "$" in x or "USD" in x:
                parts.append(x)
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(raw)
    return parse(" \n ".join(parts)) if parts else None


def label(s: dict | None) -> str:
    if not s:
        return ""
    k = lambda v: f"${round(v / 1000):,}K"
    return k(s["min"]) if s["min"] == s["max"] else f"{k(s['min'])}–{k(s['max'])}"


def floor(settings: dict) -> int | None:
    """Lowest acceptable top-of-range salary, or None when the filter is off."""
    s = settings.get("salary") or {}
    minimum = int(s.get("minimum") or 0)
    if minimum <= 0:
        return None
    return int(minimum * (1 - float(s.get("tolerance_pct", 25)) / 100))


def below(sal: dict | None, floor_value: int | None) -> bool:
    if not sal or floor_value is None:
        return False
    return max(sal.get("max") or 0, sal.get("min") or 0) < floor_value
