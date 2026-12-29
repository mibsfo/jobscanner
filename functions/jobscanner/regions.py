"""Regions: named groups of locations of interest, used to filter roles and to split the email digest.

Each locations-of-interest item may carry a "region" name; items without one form a region of their own
(their label). A role belongs to every region whose items match its location. Remote roles and roles
matching no region are filtered with the pseudo-regions "remote" and "other".
"""
from __future__ import annotations

import re

REMOTE, OTHER = "remote", "other"


def compile_items(locations: dict) -> list[tuple[str, re.Pattern]]:
    out = []
    for it in (locations or {}).get("items", []):
        try:
            out.append(((it.get("region") or it.get("label") or "").strip(), re.compile(it["pattern"], re.I)))
        except (re.error, KeyError):
            continue
    return [(n, p) for n, p in out if n]


def names(locations: dict) -> list[str]:
    """Region names in settings order, without duplicates."""
    return list(dict.fromkeys(n for n, _ in compile_items(locations)))


def assign(location: str, compiled) -> list[str]:
    return list(dict.fromkeys(n for n, p in compiled if location and p.search(location)))


def encode(regs: list[str]) -> str:
    return "|" + "|".join(regs) + "|" if regs else ""


def decode(s: str | None) -> list[str]:
    return [x for x in (s or "").split("|") if x]
