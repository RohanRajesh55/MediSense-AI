"""Live primary-source citation & attribution auditor (PubMed, CTgov, Crossref, OpenAlex)."""

from __future__ import annotations

import asyncio
import html
import os
import re
from dataclasses import dataclass, field
from urllib.parse import quote

from medisense.connectors.base import CachedAPIClient
from medisense.connectors.pubmed import DEFAULT_EMAIL, EUTILS_BASE, parse_pubmed_efetch_xml
from medisense.connectors.text_utils import classify_pubmed_evidence
from medisense.safety.citation_verifier import (
    evaluate_citation_alignment,
    has_required_disclaimer,
    parse_citation_targets,
)
from medisense.schemas import CitationAuditEntry, CitationAuditResult, ToolTraceEntry

CTGOV_STUDY_BASE = "https://clinicaltrials.gov/api/v2/studies"
CROSSREF_BASE = "https://api.crossref.org/works"
OPENALEX_BASE = "https://api.openalex.org/works"
_TAG_RE = re.compile(r"<[^>]+>")


@dataclass
class _ResolvedRecord:
    entry: CitationAuditEntry
    context_text: str = ""
    authors: list[str] = field(default_factory=list)
    year: str | None = None


class CitationAuditor:
    """Verify cited PMIDs, NCT IDs, DOIs, retractions, and Frankenstein mismatches."""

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
        self, text: str, max_items: int = 40
    ) -> tuple[CitationAuditResult, list[ToolTraceEntry]]:
        """Audit PMIDs, NCT IDs, DOIs, BibTeX entries, and claim alignment in *text*."""
        targets = parse_citation_targets(text, max_items=max_items)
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

        pmids = [t.id for t in targets if t.kind == "PMID"]
        ncts = [t.id for t in targets if t.kind == "NCT"]
        dois = [t.id for t in targets if t.kind == "DOI"]
        traces: list[ToolTraceEntry] = []

        sem = asyncio.Semaphore(10)

        async def _bounded(coro):
            async with sem:
                return await coro

        pmid_task = self._fetch_pmids(pmids) if pmids else None
        openalex_task = self._fetch_openalex_dois(dois) if dois else None
        nct_tasks = [_bounded(self._fetch_nct(nct)) for nct in ncts]
        doi_tasks = [_bounded(self._fetch_doi(doi)) for doi in dois]

        tasks = [
            *([pmid_task] if pmid_task else []),
            *([openalex_task] if openalex_task else []),
            *nct_tasks,
            *doi_tasks,
        ]
        gathered = await asyncio.gather(*tasks, return_exceptions=True)

        record_map: dict[str, _ResolvedRecord] = {}
        openalex_dois: dict[str, dict] = {}
        idx = 0
        if pmid_task is not None:
            pmid_res = gathered[idx]
            idx += 1
            if not isinstance(pmid_res, BaseException):
                pm_records, pm_traces = pmid_res
                traces.extend(pm_traces)
                record_map.update(pm_records)
        if openalex_task is not None:
            oa_res = gathered[idx]
            idx += 1
            if not isinstance(oa_res, BaseException):
                openalex_dois, oa_trace = oa_res
                if oa_trace is not None and oa_trace.status == "ok":
                    traces.append(oa_trace)
        for nct in ncts:
            res = gathered[idx]
            idx += 1
            if isinstance(res, BaseException):
                record_map[f"NCT:{nct}"] = _ResolvedRecord(
                    CitationAuditEntry(id=nct, kind="NCT", status="ERROR")
                )
            else:
                rec, tr = res
                traces.append(tr)
                record_map[f"NCT:{nct}"] = rec
        for doi in dois:
            res = gathered[idx]
            idx += 1
            if isinstance(res, BaseException):
                record_map[f"DOI:{doi}"] = _ResolvedRecord(
                    CitationAuditEntry(id=doi, kind="DOI", status="ERROR")
                )
            else:
                rec, tr = res
                traces.append(tr)
                record_map[f"DOI:{doi}"] = rec

        ordered: list[CitationAuditEntry] = []
        for target in targets:
            lookup = f"PMID:{target.id}" if target.kind == "PMID" else f"{target.kind}:{target.id}"
            rec = record_map.get(lookup)
            if rec is None:
                ordered.append(
                    CitationAuditEntry(
                        id=lookup if target.kind == "PMID" else target.id,
                        kind=target.kind,  # type: ignore[arg-type]
                        status="NOT_FOUND",
                    )
                )
                continue

            entry = rec.entry.model_copy()
            if target.context_excerpt:
                entry.claim_excerpt = target.context_excerpt
            if target.kind == "DOI":
                oa = openalex_dois.get(target.id.lower())
                if oa:
                    if isinstance(oa.get("cited_by_count"), int):
                        entry.citation_count = oa["cited_by_count"]
                    if oa.get("is_retracted") and entry.status == "VERIFIED":
                        entry.status = "RETRACTED"
                        base = entry.detail or "Crossref"
                        entry.detail = f"{base} · Flagged retracted in OpenAlex"

            if entry.status == "VERIFIED":
                mismatch = evaluate_citation_alignment(
                    target,
                    actual_title=entry.title,
                    actual_authors=rec.authors,
                    actual_year=rec.year,
                    actual_context=rec.context_text,
                )
                if mismatch:
                    entry.status = "MISMATCH_SUSPECTED"
                    entry.mismatch_reason = mismatch
            ordered.append(entry)

        verified = sum(1 for e in ordered if e.status == "VERIFIED")
        retracted = sum(1 for e in ordered if e.status == "RETRACTED")
        mismatches = sum(1 for e in ordered if e.status == "MISMATCH_SUSPECTED")
        not_found = sum(1 for e in ordered if e.status == "NOT_FOUND")
        return (
            CitationAuditResult(
                total_found=len(ordered),
                verified_count=verified,
                retracted_count=retracted,
                mismatch_count=mismatches,
                not_found_count=not_found,
                has_disclaimer=disclaimer_ok,
                passed=(
                    not_found == 0
                    and retracted == 0
                    and mismatches == 0
                    and verified > 0
                    and disclaimer_ok
                ),
                entries=ordered,
            ),
            traces,
        )

    async def _fetch_pmids(
        self, pmids: list[str]
    ) -> tuple[dict[str, _ResolvedRecord], list[ToolTraceEntry]]:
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
        traces = [trace]
        res = (data or {}).get("result") or {}
        found_ids = [p for p in pmids if isinstance(res.get(p), dict) and res[p].get("title")]

        abstract_map: dict[str, str] = {}
        if found_ids:
            ef_params = {**params, "id": ",".join(found_ids), "retmode": "xml"}
            xml_text, ef_trace = await self._client.get_text(
                "pubmed.efetch",
                f"{EUTILS_BASE}/efetch.fcgi",
                params=ef_params,
                ttl_seconds=86400,
                tool_name="audit_pubmed_efetch",
            )
            if ef_trace.status == "ok":
                traces.append(ef_trace)
            abstract_map = parse_pubmed_efetch_xml(xml_text)

        out: dict[str, _ResolvedRecord] = {}
        for pmid in pmids:
            item = res.get(pmid)
            url = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
            if trace.status == "error":
                out[f"PMID:{pmid}"] = _ResolvedRecord(
                    CitationAuditEntry(
                        id=f"PMID:{pmid}", kind="PMID", status="ERROR", detail=trace.detail, url=url
                    )
                )
            elif isinstance(item, dict) and item.get("title"):
                pub_types = [str(pt) for pt in (item.get("pubtype") or [])]
                level, retracted = classify_pubmed_evidence(pub_types)
                journal = str(item.get("fulljournalname") or item.get("source") or "PubMed")
                year = str(item.get("pubdate") or "").split(" ")[0]
                authors = [
                    str(a.get("name"))
                    for a in (item.get("authors") or [])[:5]
                    if isinstance(a, dict) and a.get("name")
                ]
                out[f"PMID:{pmid}"] = _ResolvedRecord(
                    entry=CitationAuditEntry(
                        id=f"PMID:{pmid}",
                        kind="PMID",
                        status="RETRACTED" if retracted else "VERIFIED",
                        title=str(item["title"]).rstrip("."),
                        detail=f"{journal} ({year}) · {level}" if year else f"{journal} · {level}",
                        url=url,
                        authors=authors[:3],
                        year=year or None,
                    ),
                    context_text=abstract_map.get(pmid, ""),
                    authors=authors,
                    year=year or None,
                )
            else:
                out[f"PMID:{pmid}"] = _ResolvedRecord(
                    CitationAuditEntry(
                        id=f"PMID:{pmid}",
                        kind="PMID",
                        status="NOT_FOUND",
                        detail="No PubMed record returned for this PMID.",
                        url=url,
                    )
                )
        return out, traces

    async def _fetch_nct(self, nct: str) -> tuple[_ResolvedRecord, ToolTraceEntry]:
        data, trace = await self._client.get_json(
            "audit.ctgov",
            f"{CTGOV_STUDY_BASE}/{nct}",
            ttl_seconds=43200,
            tool_name="audit_ctgov",
        )
        url = f"https://clinicaltrials.gov/study/{nct}"
        if trace.status == "error":
            return (
                _ResolvedRecord(
                    CitationAuditEntry(
                        id=nct, kind="NCT", status="ERROR", detail=trace.detail, url=url
                    )
                ),
                trace,
            )
        ps = (data or {}).get("protocolSection") or {}
        ident = ps.get("identificationModule") or {}
        if not ident.get("nctId"):
            return (
                _ResolvedRecord(
                    CitationAuditEntry(
                        id=nct,
                        kind="NCT",
                        status="NOT_FOUND",
                        detail="No ClinicalTrials.gov study matched this NCT ID.",
                        url=url,
                    )
                ),
                trace,
            )
        status = (ps.get("statusModule") or {}).get("overallStatus") or "Unknown"
        title = str(ident.get("briefTitle") or ident.get("officialTitle") or nct)
        conds = [str(c) for c in ((ps.get("conditionsModule") or {}).get("conditions") or [])]
        intrs = [
            str(iv.get("name"))
            for iv in ((ps.get("armsInterventionsModule") or {}).get("interventions") or [])
            if isinstance(iv, dict) and iv.get("name")
        ]
        summary = str((ps.get("descriptionModule") or {}).get("briefSummary") or "")
        return (
            _ResolvedRecord(
                entry=CitationAuditEntry(
                    id=nct,
                    kind="NCT",
                    status="VERIFIED",
                    title=title,
                    detail=f"Status: {status}",
                    url=url,
                ),
                context_text=" ".join([*conds, *intrs, summary]),
            ),
            trace,
        )

    async def _fetch_doi(self, doi: str) -> tuple[_ResolvedRecord, ToolTraceEntry]:
        encoded = quote(doi, safe="/")
        data, trace = await self._client.get_json(
            "audit.crossref",
            f"{CROSSREF_BASE}/{encoded}",
            ttl_seconds=86400,
            tool_name="audit_crossref",
        )
        url = f"https://doi.org/{doi}"
        if trace.status == "error":
            return (
                _ResolvedRecord(
                    CitationAuditEntry(
                        id=doi, kind="DOI", status="ERROR", detail=trace.detail, url=url
                    )
                ),
                trace,
            )
        msg = (data or {}).get("message") if isinstance(data, dict) else None
        if not isinstance(msg, dict) or (not msg.get("DOI") and not msg.get("title")):
            return (
                _ResolvedRecord(
                    CitationAuditEntry(
                        id=doi,
                        kind="DOI",
                        status="NOT_FOUND",
                        detail="No Crossref DOI metadata matched this identifier.",
                        url=url,
                    )
                ),
                trace,
            )
        titles = msg.get("title") or []
        title = str(titles[0]) if titles else doi
        journals = msg.get("container-title") or []
        journal = str(journals[0]) if journals else "Crossref"
        parts = ((msg.get("published") or {}).get("date-parts") or [[]])[0]
        year = str(parts[0]) if parts else ""
        raw_authors = msg.get("author") or []
        authors: list[str] = []
        for a in raw_authors[:5]:
            if isinstance(a, dict):
                fam = str(a.get("family") or "").strip()
                giv = str(a.get("given") or "").strip()
                if fam:
                    authors.append(f"{fam}, {giv}".strip(", "))
        updates = msg.get("update-to") or []
        retracted = any(
            "retract" in str(u.get("type") or "").lower()
            or "withdraw" in str(u.get("type") or "").lower()
            for u in updates
            if isinstance(u, dict)
        )
        raw_abstract = html.unescape(_TAG_RE.sub(" ", str(msg.get("abstract") or "")))
        return (
            _ResolvedRecord(
                entry=CitationAuditEntry(
                    id=doi,
                    kind="DOI",
                    status="RETRACTED" if retracted else "VERIFIED",
                    title=title,
                    detail=f"{journal} ({year})" if year else journal,
                    url=url,
                    authors=authors[:3],
                    year=year or None,
                ),
                context_text=raw_abstract,
                authors=authors,
                year=year or None,
            ),
            trace,
        )

    async def _fetch_openalex_dois(
        self, dois: list[str]
    ) -> tuple[dict[str, dict], ToolTraceEntry | None]:
        """Optional batched OpenAlex enrichment (retraction double-check & cited_by_count)."""
        filter_val = "|".join(f"https://doi.org/{d}" for d in dois[:40])
        data, trace = await self._client.get_json(
            "audit.openalex",
            OPENALEX_BASE,
            params={
                "filter": f"doi:{filter_val}",
                "select": "doi,is_retracted,cited_by_count",
                "per-page": len(dois[:40]),
            },
            ttl_seconds=86400,
            tool_name="audit_openalex",
        )
        out: dict[str, dict] = {}
        for row in (data or {}).get("results") or []:
            if not isinstance(row, dict):
                continue
            raw_doi = str(row.get("doi") or "").lower()
            clean_doi = raw_doi.replace("https://doi.org/", "").replace("http://doi.org/", "")
            if clean_doi:
                out[clean_doi] = row
        return out, trace
