"""Post-generation deterministic citation and disclaimer verifier."""

import re

from medisense.schemas import CitationCheckResult

_PMID_PATTERNS = (
    re.compile(r"\bPMID[:\s#-]*(\d{5,9})\b", re.IGNORECASE),
    re.compile(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d{5,9})", re.IGNORECASE),
)
_DOI_PATTERNS = (
    re.compile(
        r"\b(?:https?://(?:dx\.)?doi\.org/|DOI[:\s#-]*)(10\.\d{4,9}/[^\s,;\]\)\"'<>]+)",
        re.IGNORECASE,
    ),
    re.compile(r"\b(10\.\d{4,9}/[^\s,;\]\)\"'<>]+)"),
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


def extract_auditable_citations(text: str, max_items: int = 15) -> list[tuple[str, str]]:
    """Extract deduplicated ``(kind, raw_id)`` tuples for live PubMed/CTgov/Crossref auditing."""
    found: list[tuple[str, str]] = []
    seen: set[str] = set()

    def _add(kind: str, val: str) -> None:
        key = f"{kind}:{val.upper()}" if kind == "NCT" else f"{kind}:{val}"
        if key in seen or len(found) >= max_items:
            return
        seen.add(key)
        found.append((kind, val))

    for pattern in _PMID_PATTERNS:
        for match in pattern.finditer(text):
            _add("PMID", match.group(1))
    for match in _NCT_PATTERN.finditer(text):
        _add("NCT", match.group(1).upper())
    for pattern in _DOI_PATTERNS:
        for match in pattern.finditer(text):
            raw = match.group(1).rstrip(".,;:)")
            if raw:
                _add("DOI", raw)
    return found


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
