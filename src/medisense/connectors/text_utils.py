"""Small text helpers shared by connectors and the service orchestration layer."""

from __future__ import annotations

import html
import re
from collections.abc import Callable, Iterable, Sequence
from typing import TypeVar

T = TypeVar("T")

_INGREDIENT_SPLIT = re.compile(r"\s*(?:,|/|;|\+)\s*")

# Minimum normalized edit-distance similarity for accepting an RxNorm approximateTerm
# candidate. RxNav scores are unnormalized (e.g. "banana bread" outscores a typo of
# "ibuprofen"), so we compare the candidate *name* against what the user typed instead.
MIN_APPROX_SIMILARITY = 0.75


def split_ingredients(name: str | None) -> list[str]:
    """Split a multi-ingredient name ("acetaminophen, hydrocodone") into unique parts."""
    if not name:
        return []
    parts = [p.strip() for p in _INGREDIENT_SPLIT.split(name) if p and p.strip()]
    return list(dict.fromkeys(parts))


def _levenshtein(a: str, b: str) -> int:
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def name_similarity(query: str, candidate: str) -> float:
    """Similarity in [0, 1] between a typed drug name and an RxNorm candidate name.

    The candidate is also compared on its first N tokens (N = tokens typed) so that
    "amoxicilin 500" can match "amoxicillin 500 MG Oral Capsule".
    """
    q = " ".join(query.lower().split())
    c = " ".join(candidate.lower().split())
    if not q or not c:
        return 0.0
    best = 0.0
    for target in (c, " ".join(c.split()[: len(q.split())])):
        longest = max(len(q), len(target))
        best = max(best, 1 - _levenshtein(q, target) / longest)
    return best


def pick_approximate_candidate(query: str, candidates: Iterable[dict]) -> str | None:
    """Return the rxcui of the first named candidate similar enough to *query*."""
    for cand in candidates:
        name = cand.get("name")
        rxcui = cand.get("rxcui")
        if name and rxcui and name_similarity(query, str(name)) >= MIN_APPROX_SIMILARITY:
            return str(rxcui)
    return None


def interleave_unique(
    groups: Sequence[Sequence[T]], key: Callable[[T], str], limit: int
) -> list[T]:
    """Round-robin merge so every query contributes, de-duplicated by *key*."""
    out: list[T] = []
    seen: set[str] = set()
    depth = max((len(g) for g in groups), default=0)
    for i in range(depth):
        for group in groups:
            if i < len(group):
                item = group[i]
                k = key(item)
                if k not in seen:
                    seen.add(k)
                    out.append(item)
                    if len(out) >= limit:
                        return out
    return out


# Label sections scanned for co-entered medication names (full text, before clipping).
LABEL_SECTIONS = ("drug_interactions", "contraindications")

_TAG_RE = re.compile(r"<[a-zA-Z/!?][^>]*>")
_WS_RE = re.compile(r"[\s\u00a0]+")


def clean_label_text(values: list[str] | str | None) -> str:
    """Join, strip HTML/entities and collapse whitespace in a raw OpenFDA label section."""
    if not values:
        return ""
    joined = values if isinstance(values, str) else " ".join(str(v) for v in values if v)
    return _WS_RE.sub(" ", html.unescape(_TAG_RE.sub(" ", joined))).strip()
