"""OpenFDA Drug Labeling and FAERS Adverse Event API connector."""

import asyncio
import html
import re

from medisense.connectors.base import CachedAPIClient
from medisense.connectors.text_utils import (
    LABEL_SECTIONS,
    clean_label_text,
    split_ingredients,
    symptom_synonym_candidates,
)
from medisense.safety.faers_signals import compute_disproportionality
from medisense.schemas import (
    AdverseReactionSignal,
    FDADrugSafetyReport,
    FDARecallNotice,
    FDAShortageNotice,
    NormalizedDrug,
    OrganImpairmentGuidance,
    SpecialPopulations,
    ToolTraceEntry,
)

OPENFDA_BASE = "https://api.fda.gov/drug"

_HTML_TAG_RE = re.compile(r"<[a-zA-Z/!?][^>]*>")
_WHITESPACE_RE = re.compile(r"[\s\u00a0]+")
_SYMPTOM_WHITESPACE_RE = re.compile(r"[\s_]+")
_SPACE_BEFORE_PUNCT_RE = re.compile(r"\s+([,;:\)\].])")
_SPACE_AFTER_OPEN_PAREN_RE = re.compile(r"\(\s+")

_PARENT_HEADING_RE = re.compile(
    r"^8(?:\.0)?\s+USE\s+IN\s+SPECIFIC\s+POPULATIONS\s*:?\s*",
    re.IGNORECASE,
)
_NUMBERED_HEADING_RE = re.compile(
    r"^(?:"
    r"(?:\d+(?:\.\d+)*\.?\s+)(?:Pregnancy|Lactation|Nursing\s+Mothers|Pediatric\s+Use|Geriatric\s+Use|Use\s+in\s+Specific\s+Populations)\b\s*:?\s*"
    r"|[1-9]\d?(?:\.\d+)+\.?(?:\s+(?=[A-Z])|\s*$)"
    r")",
    re.IGNORECASE,
)
_COLON_HEADING_RE = re.compile(
    r"^(?:Pregnancy|Lactation|Nursing\s+Mothers|Pediatric\s+Use|Geriatric\s+Use|Use\s+in\s+Specific\s+Populations)\s*:\s*",
    re.IGNORECASE,
)
_CAPS_HEADING_RE = re.compile(
    r"^(?:PREGNANCY|LACTATION|NURSING\s+MOTHERS|PEDIATRIC\s+USE|GERIATRIC\s+USE|USE\s+IN\s+SPECIFIC\s+POPULATIONS)(?:\s+|$)"
)
_TITLE_HEADING_RE = re.compile(
    r"^(?:Nursing\s+Mothers|Pediatric\s+Use|Geriatric\s+Use|Use\s+in\s+Specific\s+Populations)(?=\s+[A-Z0-9]|$)\s*"
)
_SUBHEADING_COLON_RE = re.compile(
    r"^(?:Risk\s+Summary|Clinical\s+Considerations|Animal\s+Data|Human\s+Data|Data|Summary)\s*:\s*",
    re.IGNORECASE,
)
_SUBHEADING_GLUED_RE = re.compile(
    r"^(?:Risk\s+Summary|RISK\s+SUMMARY|Clinical\s+Considerations|CLINICAL\s+CONSIDERATIONS"
    r"|Animal\s+Data|ANIMAL\s+DATA|Human\s+Data|HUMAN\s+DATA|Data|DATA|Summary|SUMMARY)"
    r"(?=\s+[A-Z0-9]|$)\s*"
)

_ABBREVIATIONS = frozenset(
    {
        "dr.",
        "mr.",
        "mrs.",
        "ms.",
        "prof.",
        "sr.",
        "jr.",
        "e.g.",
        "i.e.",
        "vs.",
        "etc.",
        "al.",
        "fig.",
        "no.",
        "vol.",
        "approx.",
        "est.",
        "incl.",
        "ref.",
        "sec.",
        "ch.",
        "pt.",
        "pts.",
        "wt.",
        "u.s.",
        "u.k.",
        "u.s.a.",
        "a.m.",
        "p.m.",
    }
)
_MULTI_DOT_ABBREV_RE = re.compile(r"^(?:[A-Za-z]\.){2,}$")
_SENTENCE_BOUNDARY_RE = re.compile(r'([.!?][)"\'\]]*)\s+')
_BULLET_SPLIT_RE = re.compile(r"\s*[•●▪]\s+")
_LEADING_BULLET_RE = re.compile(r"^[•●▪]\s*")
_HAS_LETTER_RE = re.compile(r"[A-Za-z]")
_MIN_BULLET_LEN = 10


def _strip_leading_heading(text: str) -> str:
    prev: str | None = None
    while prev != text:
        prev = text
        for pattern in (
            _PARENT_HEADING_RE,
            _NUMBERED_HEADING_RE,
            _COLON_HEADING_RE,
            _CAPS_HEADING_RE,
            _TITLE_HEADING_RE,
            _SUBHEADING_COLON_RE,
            _SUBHEADING_GLUED_RE,
        ):
            text = pattern.sub("", text, count=1).lstrip()
    return text


def _is_non_breaking_dot(text: str, dot_end: int) -> bool:
    """Return True when the period ending at dot_end belongs to an abbreviation."""
    before = text[:dot_end]
    last_space = max(before.rfind(" "), before.rfind("\t"), before.rfind("\n"))
    token = before[last_space + 1 :].lstrip("([\"'")
    if token.endswith(".") and len(token) > 1 and token[-2] in ")]\"'":
        inner = token[:-1].rstrip(")]\"'")
        if inner.endswith("."):
            token = inner
    if not token.endswith("."):
        return False
    return token.lower() in _ABBREVIATIONS or bool(_MULTI_DOT_ABBREV_RE.match(token))


def _split_sentences(text: str) -> list[str]:
    segments = [
        _LEADING_BULLET_RE.sub("", seg).strip()
        for seg in _BULLET_SPLIT_RE.split(text)
        if seg.strip()
    ]
    sentences: list[str] = []
    for segment in segments:
        start = 0
        for match in _SENTENCE_BOUNDARY_RE.finditer(segment):
            punct = match.group(1)
            punct_end = match.start() + len(punct)
            if punct.startswith(".") and _is_non_breaking_dot(segment, match.start() + 1):
                continue
            chunk = segment[start:punct_end].strip()
            if chunk:
                sentences.append(chunk)
            start = match.end()
        tail = segment[start:].strip()
        if tail:
            sentences.append(tail)
    return sentences


def _truncate_word_boundary(text: str, max_len: int) -> str:
    if len(text) <= max_len:
        return text
    if max_len <= 1:
        return text[:max_len]
    prefix = text[: max_len - 1]
    cut = prefix.rfind(" ")
    if cut > 0:
        return f"{prefix[:cut].rstrip()}…"
    return f"{prefix}…"


def _is_meaningful_bullet(item: str) -> bool:
    if not _HAS_LETTER_RE.search(item):
        return False
    return len(item) >= _MIN_BULLET_LEN or (len(item) >= 5 and item.endswith("."))


def _to_bullets(
    raw: str | list[str] | None,
    max_items: int = 12,
    max_len: int = 280,
) -> list[str]:
    """Clean OpenFDA label narrative into concise, deduplicated bullet items."""
    if raw is None or max_items <= 0:
        return []
    if isinstance(raw, list):
        joined = " ".join(str(v) for v in raw if v is not None)
    else:
        joined = str(raw)
    if not joined or not joined.strip():
        return []

    cleaned = _HTML_TAG_RE.sub(" ", joined)
    cleaned = html.unescape(cleaned)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()
    cleaned = _SPACE_BEFORE_PUNCT_RE.sub(r"\1", cleaned)
    cleaned = _SPACE_AFTER_OPEN_PAREN_RE.sub("(", cleaned)
    cleaned = _strip_leading_heading(cleaned)
    if not cleaned:
        return []

    bullets: list[str] = []
    seen: set[str] = set()
    for sentence in _split_sentences(cleaned):
        item = sentence.strip()
        if not _is_meaningful_bullet(item):
            continue
        key = item.lower()
        if key in seen:
            continue
        seen.add(key)
        bullets.append(_truncate_word_boundary(item, max_len))

    if len(bullets) > max_items:
        omitted = len(bullets) - max_items
        noun = "item" if omitted == 1 else "items"
        return [*bullets[:max_items], f"+{omitted} more {noun} on the full FDA label."]
    return bullets


_FULL_LABEL_MAX_CHARS = 16000


_RENAL_RE = re.compile(
    r"\b(?:renal|kidney|egfr|creatinine\s+clearance|crcl|dialysis|hemodialysis|nephrotox)\b",
    re.IGNORECASE,
)
_HEPATIC_RE = re.compile(
    r"\b(?:hepatic|liver|cirrhosis|transaminase|ast|alt|bilirubin|child-pugh|hepatotox)\b",
    re.IGNORECASE,
)


def _extract_organ_impairment(label_record: dict) -> OrganImpairmentGuidance:
    """Extract concise renal and hepatic dosing/safety sentences from FDA SPL text."""
    sources = [
        label_record.get("renal_impairment"),
        label_record.get("hepatic_impairment"),
        label_record.get("use_in_specific_populations"),
        label_record.get("dosage_and_administration"),
        label_record.get("warnings_and_cautions") or label_record.get("warnings"),
        label_record.get("contraindications"),
    ]
    joined = clean_label_text([clean_label_text(s) for s in sources if s])
    if not joined:
        return OrganImpairmentGuidance()

    renal: list[str] = []
    hepatic: list[str] = []
    seen_r: set[str] = set()
    seen_h: set[str] = set()
    for sentence in _split_sentences(joined):
        s = sentence.strip()
        if len(s) < 20:
            continue
        clipped = _truncate_word_boundary(s, 360)
        key = clipped.lower()
        if _RENAL_RE.search(s) and key not in seen_r and len(renal) < 4:
            seen_r.add(key)
            renal.append(clipped)
        if _HEPATIC_RE.search(s) and key not in seen_h and len(hepatic) < 4:
            seen_h.add(key)
            hepatic.append(clipped)
    return OrganImpairmentGuidance(renal=renal, hepatic=hepatic)


def _extract_full_sections(label_record: dict) -> dict[str, str]:
    """Build full clean FDA narrative sections (word-boundary capped for payload safety)."""
    fallback_preg = clean_label_text(label_record.get("pregnancy_or_breast_feeding"))
    pairs = (
        ("boxed_warning", clean_label_text(label_record.get("boxed_warning"))),
        (
            "warnings",
            clean_label_text(
                label_record.get("warnings_and_cautions") or label_record.get("warnings")
            ),
        ),
        ("adverse_reactions", clean_label_text(label_record.get("adverse_reactions"))),
        ("drug_interactions", clean_label_text(label_record.get("drug_interactions"))),
        ("contraindications", clean_label_text(label_record.get("contraindications"))),
        ("pregnancy", clean_label_text(label_record.get("pregnancy")) or fallback_preg),
        (
            "lactation",
            clean_label_text(label_record.get("lactation"))
            or clean_label_text(label_record.get("nursing_mothers"))
            or fallback_preg,
        ),
        ("pediatric", clean_label_text(label_record.get("pediatric_use"))),
        ("geriatric", clean_label_text(label_record.get("geriatric_use"))),
    )
    out: dict[str, str] = {}
    for key, text in pairs:
        if text:
            out[key] = _truncate_word_boundary(text, _FULL_LABEL_MAX_CHARS)
    return out


def _excerpt(values: list[str] | None, max_chars: int = 650) -> str | None:
    """Clean and truncate FDA label narrative arrays safely."""
    if not values:
        return None
    joined = re.sub(r"\s+", " ", " ".join(str(v) for v in values)).strip()
    if not joined:
        return None
    if len(joined) <= max_chars:
        return joined
    clipped = joined[:max_chars].rsplit(" ", 1)[0]
    return f"{clipped}..."


def _normalize_symptom_text(value: str) -> str:
    return _SYMPTOM_WHITESPACE_RE.sub(" ", value).strip().lower()


def _contains_word_phrase(text: str, phrase: str) -> bool:
    pattern = rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])"
    return re.search(pattern, text) is not None


def _match_symptoms_against_text(
    symptoms: list[str],
    narrative_parts: list[str | None],
    faers_terms: list[AdverseReactionSignal],
) -> list[str]:
    """Identify reported symptoms mentioned in FDA label text or top FAERS reactions."""
    if not symptoms:
        return []
    combined_label = _normalize_symptom_text(" ".join(p for p in narrative_parts if p))
    faers_names = [_normalize_symptom_text(sig.term) for sig in faers_terms]
    matched: list[str] = []

    for sym in symptoms:
        clean = _normalize_symptom_text(sym)
        if not clean:
            continue
        in_label = _contains_word_phrase(combined_label, clean)
        in_faers = any(
            _contains_word_phrase(f, clean) or _contains_word_phrase(clean, f)
            for f in faers_names
            if f
        )
        matched_syn: str | None = None
        if not in_label and not in_faers:
            for syn in symptom_synonym_candidates(clean):
                syn_label = _contains_word_phrase(combined_label, syn)
                syn_faers = any(
                    _contains_word_phrase(f, syn) or _contains_word_phrase(syn, f)
                    for f in faers_names
                    if f
                )
                if syn_label or syn_faers:
                    in_label, in_faers, matched_syn = syn_label, syn_faers, syn
                    break
        if in_label or in_faers:
            sources: list[str] = []
            if in_label:
                sources.append("FDA label")
            if in_faers:
                sources.append("FAERS")
            via = f" [via {matched_syn}]" if matched_syn else ""
            matched.append(f"{clean}{via} ({' & '.join(sources)})")
    return matched


class OpenFDAConnector:
    """Query OpenFDA structured drug labels and post-market FAERS event aggregations."""

    def __init__(self, client: CachedAPIClient) -> None:
        self._client = client

    async def lookup_drug_safety(
        self,
        drug: NormalizedDrug,
        symptoms: list[str] | None = None,
        faers_limit: int = 8,
    ) -> tuple[FDADrugSafetyReport, list[ToolTraceEntry]]:
        """Retrieve FDA label warnings and top FAERS adverse reaction counts."""
        traces: list[ToolTraceEntry] = []
        # Combination products keep every active ingredient ("acetaminophen, hydrocodone").
        ingredients = split_ingredients(drug.ingredient_name or drug.canonical_name or drug.query)

        # 1. Try label queries in specificity order:
        #    rxcui -> generic_name -> brand_name -> general search
        search_queries: list[str] = []
        if drug.rxcui:
            search_queries.append(f'openfda.rxcui:"{drug.rxcui}"')
        if ingredients:
            search_queries.append(
                " AND ".join(f'openfda.generic_name:"{ing}"' for ing in ingredients)
            )
        if drug.query and drug.query.lower() not in {i.lower() for i in ingredients}:
            search_queries.append(f'openfda.brand_name:"{drug.query}"')
        if ingredients:
            search_queries.append(" AND ".join(f'"{ing}"' for ing in ingredients))

        label_record: dict | None = None
        for q in search_queries:
            data, trace = await self._client.get_json(
                "openfda.label",
                f"{OPENFDA_BASE}/label.json",
                params={"search": q, "limit": 5},
                ttl_seconds=86400,
                tool_name="openfda_label",
            )
            traces.append(trace)
            results = (data or {}).get("results") or []
            if results:
                label_record = next(
                    (r for r in results if r.get("boxed_warning") or r.get("adverse_reactions")),
                    results[0],
                )
                break

        # 2. Query FAERS adverse reaction counts for the normalized substance
        faers_targets = ingredients or ([drug.query] if drug.query else [])
        faers_signals: list[AdverseReactionSignal] = []
        if faers_targets:
            faers_search = " AND ".join(
                f'patient.drug.medicinalproduct:"{t}"' for t in faers_targets
            )
            faers_data, faers_trace = await self._client.get_json(
                "openfda.faers",
                f"{OPENFDA_BASE}/event.json",
                params={
                    "search": faers_search,
                    "count": "patient.reaction.reactionmeddrapt.exact",
                    "limit": faers_limit,
                },
                ttl_seconds=86400,
                tool_name="openfda_faers",
            )
            traces.append(faers_trace)
            for row in (faers_data or {}).get("results") or []:
                term = row.get("term")
                count = row.get("count")
                if term and count is not None:
                    faers_signals.append(
                        AdverseReactionSignal(term=str(term), report_count=int(count))
                    )

            if faers_signals:
                await self._enrich_disproportionality(faers_search, faers_signals, traces)

        recalls, shortages = await asyncio.gather(
            self._fetch_recalls(faers_targets, traces),
            self._fetch_shortages(faers_targets, traces),
        )

        if label_record is None:
            symptom_hits = _match_symptoms_against_text(symptoms or [], [], faers_signals)
            return (
                FDADrugSafetyReport(
                    query=drug.query,
                    normalized=drug,
                    recalls=recalls,
                    shortages=shortages,
                    faers_top_reactions=faers_signals,
                    symptom_label_matches=symptom_hits,
                    source_urls=["https://open.fda.gov/apis/drug/"],
                    notes=(
                        f"No structured FDA SPL label matched '{drug.query}' directly."
                        if not faers_signals
                        else "FAERS signals retrieved; structured FDA label was not matched."
                    ),
                ),
                traces,
            )

        meta = label_record.get("openfda") or {}
        brand_names = [str(x) for x in (meta.get("brand_name") or [])[:5]]
        generic_names = [str(x) for x in (meta.get("generic_name") or [])[:5]]
        spl_ids = meta.get("spl_id") or []
        spl_id = str(spl_ids[0]) if spl_ids else None

        boxed = _excerpt(label_record.get("boxed_warning"), max_chars=700)
        warnings_list: list[str] = []
        for field in ("warnings_and_cautions", "warnings"):
            text = _excerpt(label_record.get(field), max_chars=550)
            if text:
                warnings_list.append(text)
        adverse = _excerpt(label_record.get("adverse_reactions"), max_chars=650)
        interactions = _excerpt(label_record.get("drug_interactions"), max_chars=550)
        contraindications = _excerpt(label_record.get("contraindications"), max_chars=450)
        preg_breast_fallback = _to_bullets(label_record.get("pregnancy_or_breast_feeding"))
        special_populations = SpecialPopulations(
            pregnancy=_to_bullets(label_record.get("pregnancy")) or preg_breast_fallback,
            lactation=(
                _to_bullets(label_record.get("lactation"))
                or _to_bullets(label_record.get("nursing_mothers"))
                or preg_breast_fallback
            ),
            pediatric=_to_bullets(label_record.get("pediatric_use")),
            geriatric=_to_bullets(label_record.get("geriatric_use")),
        )

        full_sections = _extract_full_sections(label_record)
        organ_impairment = _extract_organ_impairment(label_record)
        symptom_hits = _match_symptoms_against_text(
            symptoms or [],
            [
                boxed,
                *warnings_list,
                adverse,
                contraindications,
                full_sections.get("warnings"),
                full_sections.get("adverse_reactions"),
            ],
            faers_signals,
        )

        source_urls = ["https://open.fda.gov/apis/drug/label/"]
        if spl_id:
            source_urls.append(f"https://dailymed.nlm.nih.gov/dailymed/search.cfm?query={spl_id}")

        report = FDADrugSafetyReport(
            query=drug.query,
            normalized=drug,
            brand_names=brand_names,
            generic_names=generic_names,
            spl_id=spl_id,
            boxed_warning=boxed,
            warnings=warnings_list,
            adverse_reactions_summary=adverse,
            drug_interactions_summary=interactions,
            contraindications_summary=contraindications,
            full_label_sections=full_sections,
            special_populations=special_populations,
            organ_impairment=organ_impairment,
            recalls=recalls,
            shortages=shortages,
            faers_top_reactions=faers_signals,
            symptom_label_matches=symptom_hits,
            source_urls=source_urls,
        )
        report._label_sections = {
            section: clean_label_text(label_record.get(section)) for section in LABEL_SECTIONS
        }
        return report, traces

    async def _fetch_recalls(
        self, targets: list[str], traces: list[ToolTraceEntry]
    ) -> list[FDARecallNotice]:
        """Fetch recent Class I/II OpenFDA drug enforcement recall notices non-fatally."""
        if not targets:
            return []
        query = " AND ".join(f'openfda.generic_name:"{t}"' for t in targets)
        data, trace = await self._client.get_json(
            "openfda.recalls",
            f"{OPENFDA_BASE}/enforcement.json",
            params={"search": query, "limit": 3},
            ttl_seconds=86400,
            tool_name="openfda_recalls",
        )
        traces.append(trace)
        out: list[FDARecallNotice] = []
        for row in (data or {}).get("results") or []:
            classification = str(row.get("classification") or "")
            if classification and classification not in {"Class I", "Class II"}:
                continue
            reason = clean_label_text(row.get("reason_for_recall"))
            rnum = row.get("recall_number")
            rdate = row.get("recall_initiation_date")
            out.append(
                FDARecallNotice(
                    recall_number=str(rnum) if rnum else None,
                    classification=classification or None,
                    status=str(row.get("status")) if row.get("status") else None,
                    recall_initiation_date=str(rdate) if rdate else None,
                    reason_for_recall=_truncate_word_boundary(reason, 600) if reason else None,
                )
            )
        return out

    async def _fetch_shortages(
        self, targets: list[str], traces: list[ToolTraceEntry]
    ) -> list[FDAShortageNotice]:
        """Fetch OpenFDA drug supply shortage notices non-fatally."""
        if not targets:
            return []
        query = " ".join(f'"{t}"' for t in targets)
        data, trace = await self._client.get_json(
            "openfda.shortages",
            f"{OPENFDA_BASE}/shortages.json",
            params={"search": query, "limit": 3},
            ttl_seconds=43200,
            tool_name="openfda_shortages",
        )
        traces.append(trace)
        out: list[FDAShortageNotice] = []
        seen_names: set[str] = set()
        for row in (data or {}).get("results") or []:
            gname = str(row.get("generic_name") or "").strip() or None
            avail = str(row.get("availability") or "").strip() or None
            status = str(row.get("status") or "").strip() or None
            rel = clean_label_text(row.get("related_info"))
            if not (avail or status or rel):
                continue
            key = f"{gname or ''}|{avail or ''}|{status or ''}".lower()
            if key in seen_names:
                continue
            seen_names.add(key)
            out.append(
                FDAShortageNotice(
                    generic_name=gname,
                    status=status,
                    availability=avail,
                    update_type=str(row.get("update_type") or "") or None,
                    initial_posting_date=str(row.get("initial_posting_date") or "") or None,
                    related_info=_truncate_word_boundary(rel, 350) if rel else None,
                )
            )
        return out

    async def _enrich_disproportionality(
        self,
        faers_search: str,
        signals: list[AdverseReactionSignal],
        traces: list[ToolTraceEntry],
    ) -> None:
        """Populate PRR, chi2, ROR (95% CI), and IC025 when FAERS marginals are available."""
        drug_meta_task = self._client.get_json(
            "openfda.faers_drug_total",
            f"{OPENFDA_BASE}/event.json",
            params={"search": faers_search, "limit": 1},
            ttl_seconds=86400,
            tool_name="openfda_faers_stats",
        )
        global_meta_task = self._client.get_json(
            "openfda.faers_global_total",
            f"{OPENFDA_BASE}/event.json",
            params={"limit": 1},
            ttl_seconds=604800,
            tool_name="openfda_faers_stats",
        )
        bg_counts_task = self._client.get_json(
            "openfda.faers_reaction_bg",
            f"{OPENFDA_BASE}/event.json",
            params={"count": "patient.reaction.reactionmeddrapt.exact", "limit": 100},
            ttl_seconds=604800,
            tool_name="openfda_faers_stats",
        )
        outcomes = await asyncio.gather(
            drug_meta_task, global_meta_task, bg_counts_task, return_exceptions=True
        )
        parsed: list[tuple[dict | None, ToolTraceEntry | None]] = []
        for item in outcomes:
            if isinstance(item, BaseException):
                parsed.append((None, None))
            else:
                data, trace = item
                traces.append(trace)
                parsed.append((data, trace))

        drug_data, global_data, bg_data = (p[0] for p in parsed)
        drug_total = int(((drug_data or {}).get("meta") or {}).get("results", {}).get("total") or 0)
        faers_total = int(
            ((global_data or {}).get("meta") or {}).get("results", {}).get("total") or 0
        )
        if drug_total <= 0 or faers_total <= drug_total:
            return

        bg_map: dict[str, int] = {}
        for row in (bg_data or {}).get("results") or []:
            term = row.get("term")
            count = row.get("count")
            if term and count is not None:
                bg_map[str(term).upper()] = int(count)

        missing = [sig.term for sig in signals[:6] if sig.term.upper() not in bg_map]
        if missing:
            per_term = await asyncio.gather(
                *(
                    self._client.get_json(
                        "openfda.faers_reaction_total",
                        f"{OPENFDA_BASE}/event.json",
                        params={
                            "search": f'patient.reaction.reactionmeddrapt.exact:"{term}"',
                            "limit": 1,
                        },
                        ttl_seconds=604800,
                        tool_name="openfda_faers_stats",
                    )
                    for term in missing
                ),
                return_exceptions=True,
            )
            for term, outcome in zip(missing, per_term):
                if isinstance(outcome, BaseException):
                    continue
                tdata, ttrace = outcome
                traces.append(ttrace)
                total = int(((tdata or {}).get("meta") or {}).get("results", {}).get("total") or 0)
                if total > 0:
                    bg_map[term.upper()] = total

        if not bg_map:
            return

        for sig in signals:
            event_total = bg_map.get(sig.term.upper(), 0)
            stats = compute_disproportionality(
                sig.report_count, drug_total, event_total, faers_total
            )
            if stats is not None:
                sig.prr = float(stats["prr"])
                sig.chi2 = float(stats["chi2"])
                sig.ror = float(stats["ror"])
                sig.ror_ci_low = float(stats["ror_ci_low"])
                sig.ror_ci_high = float(stats["ror_ci_high"])
                sig.ic_025 = float(stats["ic_025"])
                sig.is_disproportionality_signal = bool(stats["is_disproportionality_signal"])
