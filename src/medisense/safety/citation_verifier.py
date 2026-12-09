"""Post-generation deterministic citation, BibTeX, and disclaimer verifier."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from medisense.schemas import CitationCheckResult

_PMID_PATTERNS = (
    re.compile(r"\bPMID[:\s#-]*(\d{5,9})\b", re.IGNORECASE),
    re.compile(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d{5,9})", re.IGNORECASE),
)
_DOI_PATTERNS = (
    re.compile(
        r"\b(?:https?://(?:dx\.)?doi\.org/|DOI[:\s#-]*)(10\.\d{4,9}/[^\s,;\]\)\}\"'<>]+)",
        re.IGNORECASE,
    ),
    re.compile(r"\b(10\.\d{4,9}/[^\s,;\]\)\}\"'<>]+)"),
)
_NCT_PATTERN = re.compile(r"\b(NCT\d{8})\b", re.IGNORECASE)
_RXCUI_PATTERN = re.compile(r"\bRxCUI[:\s#-]*(\d{2,9})\b", re.IGNORECASE)

_DISCLAIMER_MARKERS = (
    "not medical advice",
    "not a substitute for professional medical",
    "for educational",
    "for informational purposes",
    "consult a qualified healthcare",
    "consult a healthcare professional",
)


def extract_citations(text: str) -> list[str]:
    """Extract normalized citation identifiers (PMID, NCT, RxCUI) from text."""
    found: list[str] = []
    seen: set[str] = set()

    def _add(identifier: str) -> None:
        if identifier not in seen:
            seen.add(identifier)
            found.append(identifier)

    for pattern in _PMID_PATTERNS:
        for match in pattern.finditer(text):
            _add(f"PMID:{match.group(1)}")

    for match in _NCT_PATTERN.finditer(text):
        _add(match.group(1).upper())

    for match in _RXCUI_PATTERN.finditer(text):
        _add(f"RxCUI:{match.group(1)}")

    return found


_YEAR_RE = re.compile(r"\b((?:19|20)\d{2})\b")
_AUTHOR_ET_AL_RE = re.compile(
    r"\b([A-Z][a-z\u00c0-\u017f'-]{2,})\s+(?:et\s+al\.?|(?:and|&)\s+[A-Z][a-z\u00c0-\u017f'-]{2,})\b"
)
_AUTHOR_PAREN_RE = re.compile(
    r"\(\s*([A-Z][a-z\u00c0-\u017f'-]{2,})[,\s]+(?:19|20)\d{2}\b"
)
_BIB_ENTRY_HEAD_RE = re.compile(r"@([a-zA-Z]+)\s*\{\s*([^,\s]+)\s*,", re.MULTILINE)
_BIB_FIELD_RE = re.compile(
    r"\b(author|title|year|doi|pmid|eprint|url)\s*=\s*"
    r"(?:\{((?:[^{}]|\{[^{}]*\})*)\}|\"([^\"]*)\"|(\d{4,9}))",
    re.IGNORECASE | re.DOTALL,
)

_STOPWORDS = frozenset(
    {
        "about", "above", "advice", "after", "against", "also", "among", "analysis",
        "and", "another", "article", "associated", "because", "before", "between",
        "both", "cited", "clinical", "cohort", "compared", "comparison", "confirmed",
        "could", "data", "during", "educational", "effect", "effects", "efficacy",
        "evaluated", "evidence", "examined", "fake", "findings", "for", "found", "from",
        "group", "have", "health", "however", "in", "included", "including", "into",
        "journal", "literature", "medical", "methods", "more", "most", "none", "not",
        "only", "outcomes", "other", "our", "paper", "patients", "pmid", "prior",
        "published", "purposes", "randomized", "real", "record", "records", "refs",
        "report", "reported", "reports", "research", "results", "retracted", "review",
        "safety", "several", "should", "showed", "shown", "significantly", "since",
        "some", "studies", "study", "such", "summary", "than", "that", "their", "them",
        "then", "there", "these", "they", "this", "those", "through", "treatment",
        "trial", "trials", "under", "using", "valid", "verified", "were", "what",
        "when", "where", "which", "while", "with", "within", "without", "would",
    }
)


@dataclass
class CitationTarget:
    """Extracted identifier plus local prose or BibTeX attribution claims."""

    kind: str
    id: str
    context_excerpt: str | None = None
    claimed_title: str | None = None
    claimed_authors: list[str] = field(default_factory=list)
    claimed_year: str | None = None


def _strip_accents(value: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKD", value) if not unicodedata.combining(c)
    )


def _norm_tokens(text: str, min_len: int = 5) -> set[str]:
    clean = _strip_accents(text).lower()
    raw = re.findall(r"[a-z0-9]{2,}", clean)
    return {t for t in raw if len(t) >= min_len and t not in _STOPWORDS and not t.isdigit()}


def _extract_bib_blocks(text: str) -> list[dict[str, str]]:
    blocks: list[dict[str, str]] = []
    for match in _BIB_ENTRY_HEAD_RE.finditer(text):
        start = match.end()
        depth = 1
        pos = start
        while pos < len(text) and depth > 0:
            if text[pos] == "{":
                depth += 1
            elif text[pos] == "}":
                depth -= 1
            pos += 1
        body = text[start : max(start, pos - 1)]
        fields: dict[str, str] = {"_raw": text[match.start() : pos]}
        for fm in _BIB_FIELD_RE.finditer(body):
            key = fm.group(1).lower()
            val = fm.group(2) or fm.group(3) or fm.group(4) or ""
            cleaned = re.sub(r"[{}]+", "", val)
            fields[key] = " ".join(cleaned.split())
        if fields.get("doi") or fields.get("pmid") or fields.get("eprint") or fields.get("url"):
            blocks.append(fields)
    return blocks


def _bib_author_surnames(author_str: str) -> list[str]:
    surnames: list[str] = []
    for part in re.split(r"\s+and\s+", author_str, flags=re.IGNORECASE):
        p = part.strip()
        if not p or p.lower() in {"others", "et al", "et al."}:
            continue
        if "," in p:
            sur = p.split(",", 1)[0].strip()
        else:
            words = p.split()
            sur = words[-1] if words else ""
        sur = re.sub(r"[^A-Za-z\u00c0-\u017f'-]", "", sur)
        if len(sur) >= 2:
            surnames.append(sur)
    return surnames[:5]


_PRIOR_CITE_BOUNDARY_RE = re.compile(
    r"(?:PMID[:\s#-]*\d{5,9}|NCT\d{8}|10\.\d{4,9}/[^\s,;\]\)\}\"'<>]+)\s*(?:\)\s*[,;]?\s*(?:and\b)?|[.;]\s*)",
    re.IGNORECASE,
)


def _prose_claim_window(text: str, start: int, end: int) -> tuple[str, list[str], str | None]:
    left = max(0, start - 150)
    right = min(len(text), end + 50)
    pre = text[left:start]
    # Trim at sentence break so prior-sentence authors/years never bleed into this citation
    cut = 0
    for m in re.finditer(r"(?:[.!?]\s+(?=[A-Z(\"'])|\n)", pre):
        cut = max(cut, m.end())
    for m in _PRIOR_CITE_BOUNDARY_RE.finditer(pre):
        cut = max(cut, m.end())
    pre = pre[cut:]
    tail = text[start:right]
    tail_break = re.search(r"(?:[.!?]\s|\n)", tail[end - start :])
    if tail_break is not None:
        tail = tail[: (end - start) + tail_break.start() + 1]
    clause = " ".join(f"{pre}{tail}".split())
    authors: list[str] = []
    for pat in (_AUTHOR_ET_AL_RE, _AUTHOR_PAREN_RE):
        for m in pat.finditer(clause):
            cand = m.group(1)
            if cand not in authors and cand.lower() not in _STOPWORDS:
                authors.append(cand)
    year_matches = _YEAR_RE.findall(clause)
    year = year_matches[-1] if len(year_matches) == 1 else None
    return clause[:240], authors[:3], year


def parse_citation_targets(text: str, max_items: int = 40) -> list[CitationTarget]:
    """Extract PMIDs, NCT IDs, and DOIs with BibTeX/prose attribution claims."""
    found: list[CitationTarget] = []
    seen: set[str] = set()

    def _add(target: CitationTarget) -> None:
        norm = target.id.upper() if target.kind == "NCT" else target.id
        key = f"{target.kind}:{norm}"
        if key in seen or len(found) >= max_items:
            return
        seen.add(key)
        target.id = norm
        found.append(target)

    for bib in _extract_bib_blocks(text):
        title = bib.get("title")
        authors = _bib_author_surnames(bib.get("author", "")) if bib.get("author") else []
        year = bib.get("year") if re.fullmatch(r"(?:19|20)\d{2}", bib.get("year", "")) else None
        raw_doi = (
            (bib.get("doi") or "")
            .replace("https://doi.org/", "")
            .replace("http://doi.org/", "")
            .strip(".,;:) ")
        )
        raw_pmid = bib.get("pmid") or bib.get("eprint") or ""
        pm_match = re.search(r"(\d{5,9})", raw_pmid)
        if not raw_doi and bib.get("url"):
            dm = re.search(r"(10\.\d{4,9}/[^\s,;\]\)\"'<>]+)", bib["url"])
            if dm:
                raw_doi = dm.group(1).rstrip(".,;:)")
        if not pm_match and bib.get("url"):
            pmm = re.search(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d{5,9})", bib["url"])
            if pmm:
                pm_match = pmm
        if raw_doi:
            _add(CitationTarget("DOI", raw_doi, title or bib["_raw"][:200], title, authors, year))
        if pm_match:
            _add(
                CitationTarget(
                    "PMID", pm_match.group(1), title or bib["_raw"][:200], title, authors, year
                )
            )

    for pattern in _PMID_PATTERNS:
        for match in pattern.finditer(text):
            exc, auths, yr = _prose_claim_window(text, match.start(), match.end())
            _add(CitationTarget("PMID", match.group(1), exc, None, auths, yr))
    for match in _NCT_PATTERN.finditer(text):
        exc, auths, yr = _prose_claim_window(text, match.start(), match.end())
        _add(CitationTarget("NCT", match.group(1).upper(), exc, None, auths, yr))
    for pattern in _DOI_PATTERNS:
        for match in pattern.finditer(text):
            raw = match.group(1).rstrip(".,;:)}")
            if raw:
                exc, auths, yr = _prose_claim_window(text, match.start(), match.end())
                _add(CitationTarget("DOI", raw, exc, None, auths, yr))
    return found


def extract_auditable_citations(text: str, max_items: int = 40) -> list[tuple[str, str]]:
    """Extract deduplicated ``(kind, raw_id)`` tuples for live PubMed/CTgov/Crossref auditing."""
    return [(t.kind, t.id) for t in parse_citation_targets(text, max_items=max_items)]


def _extract_surnames(author: str) -> set[str]:
    clean = _strip_accents(author).strip()
    if "," in clean:
        fam = clean.split(",", 1)[0].lower()
        return {t for t in re.findall(r"[a-z'-]{2,}", fam)}
    parts = [p for p in clean.split() if p]
    if not parts:
        return set()
    if len(parts) >= 2 and len(parts[-1]) <= 3 and parts[-1].isupper():
        tok = re.sub(r"[^a-z'-]", "", parts[0].lower())
        return {tok} if tok else set()
    tok = re.sub(r"[^a-z'-]", "", parts[-1].lower())
    return {tok} if tok else set()


def evaluate_citation_alignment(
    target: CitationTarget,
    *,
    actual_title: str | None = None,
    actual_authors: list[str] | tuple[str, ...] = (),
    actual_year: str | None = None,
    actual_context: str | None = None,
) -> str | None:
    """Detect Frankenstein mismatches (wrong author, year, or paper topic for a real ID)."""
    reasons: list[str] = []

    if target.claimed_year and actual_year:
        m_act = re.search(r"((?:19|20)\d{2})", str(actual_year))
        if m_act and abs(int(target.claimed_year) - int(m_act.group(1))) >= 2:
            reasons.append(
                f"Claimed year {target.claimed_year} differs from indexed year {m_act.group(1)}"
            )

    if target.claimed_authors and actual_authors:
        actual_surnames = {s for a in actual_authors for s in _extract_surnames(a)}
        claimed_surnames = {
            re.sub(r"[^a-z'-]", "", _strip_accents(a).lower())
            for a in target.claimed_authors
        } - {""}
        if actual_surnames and claimed_surnames and not (actual_surnames & claimed_surnames):
            reasons.append(
                f"Claimed author ({', '.join(target.claimed_authors[:2])}) does not match "
                f"indexed authors ({', '.join(list(actual_authors)[:3])})"
            )

    corpus = " ".join(p for p in (actual_title, actual_context) if p)
    actual_tokens = _norm_tokens(corpus, min_len=4)
    if target.claimed_title and actual_tokens:
        bib_tokens = _norm_tokens(target.claimed_title, min_len=4)
        if len(bib_tokens) >= 3:
            overlap = len(bib_tokens & actual_tokens) / len(bib_tokens)
            if overlap < 0.25:
                reasons.append(
                    "BibTeX title keywords conflict with the retrieved primary record"
                )
    elif (
        not target.claimed_title
        and target.context_excerpt
        and actual_tokens
        and len(corpus) >= 40
    ):
        cleaned_claim = re.sub(
            r"\b(?:PMID[:\s#-]*\d{5,9}|NCT\d{8}|10\.\d{4,9}/\S+)\b",
            " ",
            target.context_excerpt,
            flags=re.IGNORECASE,
        )
        claim_tokens = _norm_tokens(cleaned_claim, min_len=5)
        if len(claim_tokens) >= 2 and not (claim_tokens & actual_tokens):
            sample = ", ".join(sorted(claim_tokens)[:3])
            reasons.append(
                f"Claim keywords ({sample}) have zero overlap with the retrieved record"
            )

    return "; ".join(reasons) if reasons else None


def has_required_disclaimer(text: str) -> bool:
    """Return True if *text* contains non-diagnostic disclaimer language."""
    lowered = text.lower()
    return any(marker in lowered for marker in _DISCLAIMER_MARKERS)


def verify_citations(
    text: str,
    verified_registry: list[str],
    *,
    require_disclaimer: bool = True,
) -> CitationCheckResult:
    """Verify every cited PMID, NCT ID, and RxCUI against *verified_registry*.

    Args:
        text: Generated report or response text to audit.
        verified_registry: Canonical IDs returned by live tools in the current turn
            (e.g., ``["PMID:38123456", "NCT05551234", "RxCUI:5640"]``).
        require_disclaimer: Whether missing non-diagnostic disclaimer fails verification.
    """
    extracted = extract_citations(text)
    registry_set = {
        item.strip().upper() if item.upper().startswith("NCT") else item.strip()
        for item in verified_registry
    }

    verified_ids: list[str] = []
    unverified_ids: list[str] = []
    for cid in extracted:
        normalized_check = cid.upper() if cid.upper().startswith("NCT") else cid
        if normalized_check in registry_set:
            verified_ids.append(cid)
        else:
            unverified_ids.append(cid)

    disclaimer_ok = has_required_disclaimer(text)
    issues: list[str] = []
    if unverified_ids:
        issues.append(
            f"Unverified citation ID(s) not present in tool output: {', '.join(unverified_ids)}"
        )
    if require_disclaimer and not disclaimer_ok:
        issues.append("Missing mandatory educational / non-diagnostic medical disclaimer.")

    return CitationCheckResult(
        passed=(not unverified_ids) and (not require_disclaimer or disclaimer_ok),
        verified_ids=verified_ids,
        unverified_ids=unverified_ids,
        has_disclaimer=disclaimer_ok,
        issues=issues,
    )
