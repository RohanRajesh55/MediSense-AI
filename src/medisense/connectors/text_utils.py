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


# Curated lay-symptom <-> clinical MedDRA/SNOMED & US/UK spelling crosswalk.
SYMPTOM_SYNONYMS: dict[str, tuple[str, ...]] = {
    "shortness of breath": ("dyspnea", "dyspnoea", "breathlessness"),
    "difficulty breathing": ("dyspnea", "dyspnoea", "respiratory distress"),
    "heartburn": ("dyspepsia", "acid reflux", "gastroesophageal reflux"),
    "stomach pain": ("abdominal pain", "epigastric pain", "gastric pain"),
    "diarrhea": ("diarrhoea",),
    "diarrhoea": ("diarrhea",),
    "swelling": ("oedema", "edema", "angioedema"),
    "nosebleed": ("epistaxis",),
    "muscle pain": ("myalgia",),
    "muscle ache": ("myalgia",),
    "joint pain": ("arthralgia",),
    "itching": ("pruritus",),
    "rash": ("erythema", "urticaria", "maculopapular"),
    "hives": ("urticaria",),
    "dizziness": ("vertigo", "lightheadedness"),
    "vomiting": ("emesis",),
    "emesis": ("vomiting",),
    "dyspepsia": ("heartburn", "indigestion"),
    "epistaxis": ("nosebleed",),
    "myalgia": ("muscle pain",),
    "arthralgia": ("joint pain",),
    "pruritus": ("itching",),
    "urticaria": ("hives", "rash"),
    "syncope": ("fainting",),
    "dyspnea": ("shortness of breath", "difficulty breathing"),
    "dyspnoea": ("shortness of breath", "difficulty breathing"),
    "fatigue": ("asthenia", "malaise"),
    "hair loss": ("alopecia",),
    "high blood pressure": ("hypertension",),
    "low blood pressure": ("hypotension",),
    "fainting": ("syncope",),
    "bleeding": ("haemorrhage", "hemorrhage"),
    "constipation": ("obstipation",),
    "headache": ("cephalalgia",),
}


def symptom_synonym_candidates(clean_symptom: str) -> tuple[str, ...]:
    """Return clinical MedDRA/SNOMED synonym phrases for a normalized symptom."""
    return SYMPTOM_SYNONYMS.get(clean_symptom, ())


def classify_pubmed_evidence(pub_types: list[str]) -> tuple[str, bool]:
    """Map NCBI publication types to an evidence hierarchy tier and retraction flag."""
    lower = [str(p).strip().lower() for p in pub_types if p]
    retracted = any(
        "retracted publication" in p or "retraction of publication" in p for p in lower
    )
    if any("meta-analysis" in p or "systematic review" in p for p in lower):
        return "Meta-Analysis / Systematic Review", retracted
    if any("randomized controlled trial" in p for p in lower):
        return "Randomized Controlled Trial", retracted
    if any("clinical trial" in p for p in lower):
        return "Clinical Trial", retracted
    if any("observational study" in p or "cohort" in p or "multicenter study" in p for p in lower):
        return "Observational / Cohort Study", retracted
    if any("case reports" in p for p in lower):
        return "Case Report", retracted
    if any("review" in p for p in lower):
        return "Review", retracted
    return "Journal Article", retracted


_CLASS_TERM_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("nonsteroidal anti-inflammatory", ("nsaid", "nsaids", "nonsteroidal anti-inflammatory")),
    ("selective serotonin reuptake inhibitor", ("ssri", "ssris", "serotonergic")),
    ("serotonin and norepinephrine reuptake inhibitor", ("snri", "snris", "serotonergic")),
    ("monoamine oxidase inhibitor", ("maoi", "maois", "monoamine oxidase inhibitor")),
    ("vitamin k antagonist", ("anticoagulant", "anticoagulants", "vitamin k antagonist")),
    ("factor xa inhibitor", ("anticoagulant", "anticoagulants", "factor xa inhibitor")),
    ("direct thrombin inhibitor", ("anticoagulant", "anticoagulants")),
    ("platelet aggregation inhibitor", ("antiplatelet", "antiplatelets")),
    ("angiotensin converting enzyme inhibitor", ("ace inhibitor", "ace inhibitors")),
    ("angiotensin receptor blocker", ("arb", "arbs", "angiotensin receptor blocker")),
    ("beta-adrenergic blocker", ("beta blocker", "beta blockers", "beta-blocker")),
    ("hmg-coa reductase inhibitor", ("statin", "statins", "hmg-coa reductase inhibitor")),
    ("proton pump inhibitor", ("proton pump inhibitor", "proton pump inhibitors", "ppi")),
)


def expand_class_terms(drug_classes: Sequence[str]) -> list[str]:
    """Expand FDA EPC/MOA class strings into concise DDI label-matching terms."""
    out: list[str] = []
    for cls_name in drug_classes:
        norm = " ".join(str(cls_name).lower().split())
        if not norm:
            continue
        if len(norm) >= 4 and norm not in out:
            out.append(norm)
        for prefix, aliases in _CLASS_TERM_ALIASES:
            if prefix in norm:
                for alias in aliases:
                    if alias not in out:
                        out.append(alias)
    return out
