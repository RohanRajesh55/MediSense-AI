"""Keyword cross-check of co-entered medications against each other's FDA label text.

This is an educational pointer, not an interaction checker: absence of a keyword match never
guarantees absence of an interaction (labels often name drug classes, not individual drugs).
"""

from __future__ import annotations

import re

from medisense.connectors.text_utils import (
    LABEL_SECTIONS,
    cyp_role_patterns,
    expand_class_terms,
    extract_cyp_roles,
    split_ingredients,
)
from medisense.schemas import CoMedicationMention, FDADrugSafetyReport

MAX_EXCERPT_CHARS = 1200
MIN_TERM_LEN = 3

_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")


def _word_pattern(term: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", re.IGNORECASE)


def _excerpt_around(text: str, pattern: re.Pattern[str]) -> str:
    for sentence in _SENTENCE_RE.split(text):
        if pattern.search(sentence):
            sentence = sentence.strip()
            if len(sentence) <= MAX_EXCERPT_CHARS:
                return sentence
            cut = sentence[: MAX_EXCERPT_CHARS - 1].rsplit(" ", 1)[0]
            return f"{cut}…"
    return ""


def _drug_terms(report: FDADrugSafetyReport) -> list[str]:
    terms = [
        *split_ingredients(report.normalized.ingredient_name),
        report.query,
        *report.brand_names,
    ]
    out: list[str] = []
    for t in terms:
        norm = " ".join(str(t).lower().split())
        if len(norm) >= MIN_TERM_LEN and norm not in out:
            out.append(norm)
    return out


def _display_name(report: FDADrugSafetyReport) -> str:
    return report.normalized.ingredient_name or report.query


def find_co_medication_mentions(
    reports: list[FDADrugSafetyReport],
    sections: list[dict[str, str]] | None = None,
) -> list[list[CoMedicationMention]]:
    """For each report, list other entered medications named in its full label sections.

    ``sections`` defaults to each report's private full-text label sections.
    """
    texts = sections if sections is not None else [r._label_sections for r in reports]
    terms = [_drug_terms(r) for r in reports]
    class_terms = [expand_class_terms(r.drug_classes, r.atc_codes) for r in reports]
    cyp_roles = [extract_cyp_roles(terms[idx], r.drug_classes) for idx, r in enumerate(reports)]
    results: list[list[CoMedicationMention]] = []
    for i, report in enumerate(reports):
        own = set(terms[i])
        own_classes = set(class_terms[i])
        own_cyp = set(cyp_roles[i])
        found: list[CoMedicationMention] = []
        for j, other in enumerate(reports):
            if i == j:
                continue
            for section in LABEL_SECTIONS:
                text = (texts[i] or {}).get(section, "")
                if not text:
                    continue
                hit: tuple[str, str, str] | None = None
                for term in terms[j]:
                    if term in own:
                        continue  # shared ingredient (e.g. two acetaminophen products)
                    pattern = _word_pattern(term)
                    if pattern.search(text):
                        hit = (term, _excerpt_around(text, pattern), "direct")
                        break
                if hit is None:
                    for cterm in class_terms[j]:
                        if cterm in own_classes:
                            continue  # skip same pharmacologic class duplicates
                        pattern = _word_pattern(cterm)
                        if pattern.search(text):
                            hit = (cterm, _excerpt_around(text, pattern), "class")
                            break
                if hit is None:
                    for enzyme, role in cyp_roles[j]:
                        if (enzyme, role) in own_cyp:
                            continue  # skip same enzyme role to avoid self-description triggers
                        for pattern in cyp_role_patterns(enzyme, role):
                            if pattern.search(text):
                                hit = (
                                    f"{enzyme} {role}",
                                    _excerpt_around(text, pattern),
                                    "enzyme",
                                )
                                break
                        if hit is not None:
                            break
                if hit:
                    found.append(
                        CoMedicationMention(
                            label_drug=_display_name(report),
                            mentioned_drug=_display_name(other),
                            matched_term=hit[0],
                            section=section,  # type: ignore[arg-type]
                            excerpt=hit[1],
                            match_type=hit[2],  # type: ignore[arg-type]
                        )
                    )
        results.append(found)
    return results
