"""Live primary-source citation auditor against PubMed, ClinicalTrials.gov, and Crossref."""

from __future__ import annotations

import asyncio
import os
from urllib.parse import quote

from medisense.connectors.base import CachedAPIClient
from medisense.connectors.pubmed import DEFAULT_EMAIL, EUTILS_BASE
from medisense.connectors.text_utils import classify_pubmed_evidence
from medisense.safety.citation_verifier import (
    extract_auditable_citations,
    has_required_disclaimer,
)
from medisense.schemas import CitationAuditEntry, CitationAuditResult, ToolTraceEntry

CTGOV_STUDY_BASE = "https://clinicaltrials.gov/api/v2/studies"
CROSSREF_BASE = "https://api.crossref.org/works"


class CitationAuditor:
    """Verify cited PMIDs, NCT IDs, and DOIs directly against authoritative registries."""

    def __init__(
        self,
        client: CachedAPIClient,
        api_key: str | None = None,
        email: str | None = None,
    ) -> None:
        self._client = client
        self._api_key = api_key or os.environ.get("PUBMED_API_KEY")
        self._email = email or os.environ.get("PUBMED_EMAIL", DEFAULT_EMAIL)

    async def audit_text(
        self, text: str, max_items: int = 15
    ) -> tuple[CitationAuditResult, list[ToolTraceEntry]]:
        """Audit cited PMIDs, NCT IDs, and DOIs in *text* via live registry lookups."""
        targets = extract_auditable_citations(text, max_items=max_items)
        disclaimer_ok = has_required_disclaimer(text)
        if not targets:
            return (
                CitationAuditResult(
                    total_found=0,
                    has_disclaimer=disclaimer_ok,
                    passed=False,
                    entries=[],
                ),
                [],
            )

        pmids = [val for kind, val in targets if kind == "PMID"]
        ncts = [val for kind, val in targets if kind == "NCT"]
        dois = [val for kind, val in targets if kind == "DOI"]
        traces: list[ToolTraceEntry] = []

        pmid_task = self._fetch_pmids(pmids) if pmids else None
        nct_tasks = [self._fetch_nct(nct) for nct in ncts]
        doi_tasks = [self._fetch_doi(doi) for doi in dois]

        gathered = await asyncio.gather(
            *( [pmid_task] if pmid_task else [] ),
            *nct_tasks,
            *doi_tasks,
            return_exceptions=True,
        )

        entry_map: dict[str, CitationAuditEntry] = {}
        idx = 0
        if pmid_task is not None:
            pmid_res = gathered[idx]
            idx += 1
            if not isinstance(pmid_res, BaseException):
                pm_entries, pm_trace = pmid_res
                if pm_trace is not None:
                    traces.append(pm_trace)
                entry_map.update(pm_entries)
        for nct in ncts:
            res = gathered[idx]
            idx += 1
            if isinstance(res, BaseException):
                entry_map[f"NCT:{nct}"] = CitationAuditEntry(id=nct, kind="NCT", status="ERROR")
            else:
                ent, tr = res
                traces.append(tr)
                entry_map[f"NCT:{nct}"] = ent
        for doi in dois:
            res = gathered[idx]
            idx += 1
            if isinstance(res, BaseException):
                entry_map[f"DOI:{doi}"] = CitationAuditEntry(id=doi, kind="DOI", status="ERROR")
            else:
                ent, tr = res
                traces.append(tr)
                entry_map[f"DOI:{doi}"] = ent

        ordered: list[CitationAuditEntry] = []
        for kind, val in targets:
            lookup = f"PMID:{val}" if kind == "PMID" else f"{kind}:{val}"
            entry = entry_map.get(lookup) or CitationAuditEntry(
                id=f"PMID:{val}" if kind == "PMID" else val,
                kind=kind,  # type: ignore[arg-type]
                status="NOT_FOUND",
            )
            ordered.append(entry)

        verified = sum(1 for e in ordered if e.status == "VERIFIED")
        retracted = sum(1 for e in ordered if e.status == "RETRACTED")
        not_found = sum(1 for e in ordered if e.status == "NOT_FOUND")
        return (
            CitationAuditResult(
                total_found=len(ordered),
                verified_count=verified,
                retracted_count=retracted,
                not_found_count=not_found,
                has_disclaimer=disclaimer_ok,
                passed=(not_found == 0 and retracted == 0 and verified > 0 and disclaimer_ok),
                entries=ordered,
            ),
            traces,
        )

    async def _fetch_pmids(
        self, pmids: list[str]
    ) -> tuple[dict[str, CitationAuditEntry], ToolTraceEntry | None]:
        params: dict[str, str] = {
            "db": "pubmed",
            "id": ",".join(pmids),
            "retmode": "json",
            "tool": "medisense-ai",
            "email": self._email,
        }
        if self._api_key:
            params["api_key"] = self._api_key
        data, trace = await self._client.get_json(
            "audit.pubmed",
            f"{EUTILS_BASE}/esummary.fcgi",
            params=params,
            ttl_seconds=86400,
            tool_name="audit_pubmed",
        )
        res = (data or {}).get("result") or {}
        out: dict[str, CitationAuditEntry] = {}
        for pmid in pmids:
            item = res.get(pmid)
            url = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
            if trace.status == "error":
                out[f"PMID:{pmid}"] = CitationAuditEntry(
                    id=f"PMID:{pmid}", kind="PMID", status="ERROR", detail=trace.detail, url=url
                )
            elif isinstance(item, dict) and item.get("title"):
                pub_types = [str(pt) for pt in (item.get("pubtype") or [])]
                level, retracted = classify_pubmed_evidence(pub_types)
                journal = str(item.get("fulljournalname") or item.get("source") or "PubMed")
                year = str(item.get("pubdate") or "").split(" ")[0]
                out[f"PMID:{pmid}"] = CitationAuditEntry(
                    id=f"PMID:{pmid}",
                    kind="PMID",
                    status="RETRACTED" if retracted else "VERIFIED",
                    title=str(item["title"]).rstrip("."),
                    detail=f"{journal} ({year}) · {level}" if year else f"{journal} · {level}",
                    url=url,
                )
            else:
                out[f"PMID:{pmid}"] = CitationAuditEntry(
                    id=f"PMID:{pmid}",
                    kind="PMID",
                    status="NOT_FOUND",
                    detail="No PubMed record returned for this PMID.",
                    url=url,
                )
        return out, trace

    async def _fetch_nct(self, nct: str) -> tuple[CitationAuditEntry, ToolTraceEntry]:
        data, trace = await self._client.get_json(
            "audit.ctgov",
            f"{CTGOV_STUDY_BASE}/{nct}",
            ttl_seconds=43200,
            tool_name="audit_ctgov",
        )
        url = f"https://clinicaltrials.gov/study/{nct}"
        if trace.status == "error":
            err = CitationAuditEntry(
                id=nct, kind="NCT", status="ERROR", detail=trace.detail, url=url
            )
            return err, trace
        ps = (data or {}).get("protocolSection") or {}
        ident = ps.get("identificationModule") or {}
        if not ident.get("nctId"):
            return CitationAuditEntry(
                id=nct,
                kind="NCT",
                status="NOT_FOUND",
                detail="No ClinicalTrials.gov study matched this NCT ID.",
                url=url,
            ), trace
        status = (ps.get("statusModule") or {}).get("overallStatus") or "Unknown"
        title = str(ident.get("briefTitle") or ident.get("officialTitle") or nct)
        return CitationAuditEntry(
            id=nct, kind="NCT", status="VERIFIED", title=title, detail=f"Status: {status}", url=url
        ), trace

    async def _fetch_doi(self, doi: str) -> tuple[CitationAuditEntry, ToolTraceEntry]:
        encoded = quote(doi, safe="/")
        data, trace = await self._client.get_json(
            "audit.crossref",
            f"{CROSSREF_BASE}/{encoded}",
            ttl_seconds=86400,
            tool_name="audit_crossref",
        )
        url = f"https://doi.org/{doi}"
        if trace.status == "error":
            err = CitationAuditEntry(
                id=doi, kind="DOI", status="ERROR", detail=trace.detail, url=url
            )
            return err, trace
        msg = (data or {}).get("message") if isinstance(data, dict) else None
        if not isinstance(msg, dict) or (not msg.get("DOI") and not msg.get("title")):
            return CitationAuditEntry(
                id=doi,
                kind="DOI",
                status="NOT_FOUND",
                detail="No Crossref DOI metadata matched this identifier.",
                url=url,
            ), trace
        titles = msg.get("title") or []
        title = str(titles[0]) if titles else doi
        journals = msg.get("container-title") or []
        journal = str(journals[0]) if journals else "Crossref"
        parts = ((msg.get("published") or {}).get("date-parts") or [[]])[0]
        year = str(parts[0]) if parts else ""
        updates = msg.get("update-to") or []
        retracted = any(
            "retract" in str(u.get("type") or "").lower()
            or "withdraw" in str(u.get("type") or "").lower()
            for u in updates
            if isinstance(u, dict)
        )
        return CitationAuditEntry(
            id=doi,
            kind="DOI",
            status="RETRACTED" if retracted else "VERIFIED",
            title=title,
            detail=f"{journal} ({year})" if year else journal,
            url=url,
        ), trace
