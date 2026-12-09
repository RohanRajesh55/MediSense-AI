"""NCBI PubMed E-utilities connector for peer-reviewed literature retrieval."""

import os
import re
import xml.etree.ElementTree as ET

from medisense.connectors.base import CachedAPIClient
from medisense.connectors.text_utils import classify_pubmed_evidence
from medisense.schemas import PubMedArticle, ToolTraceEntry

EUTILS_BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"


DEFAULT_EMAIL = "medisense-oss@users.noreply.github.com"


def parse_pubmed_efetch_xml(xml_text: str | None) -> dict[str, str]:
    """Extract clean abstracts keyed by PMID from NCBI EFetch XML payloads."""
    if not xml_text or not xml_text.lstrip().startswith("<"):
        return {}
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return {}

    abstracts: dict[str, str] = {}
    for article in root.findall(".//PubmedArticle"):
        pmid_el = article.find(".//MedlineCitation/PMID")
        if pmid_el is None or not pmid_el.text:
            continue
        pmid = pmid_el.text.strip()
        parts: list[str] = []
        for node in article.findall(".//Abstract/AbstractText"):
            txt = re.sub(r"\s+", " ", "".join(node.itertext())).strip()
            if not txt:
                continue
            label = (node.attrib.get("Label") or "").strip()
            parts.append(f"{label}: {txt}" if label and not txt.startswith(f"{label}:") else txt)
        if parts:
            abstracts[pmid] = "\n\n".join(parts)
    return abstracts


class PubMedConnector:
    """Query NCBI PubMed for verified PMIDs, journal metadata, and DOIs."""

    def __init__(
        self,
        client: CachedAPIClient,
        api_key: str | None = None,
        email: str | None = None,
    ) -> None:
        self._client = client
        self._api_key = api_key or os.environ.get("PUBMED_API_KEY")
        self._email = email or os.environ.get("PUBMED_EMAIL", DEFAULT_EMAIL)

    async def search_articles(
        self,
        query: str,
        *,
        limit: int = 5,
        include_abstracts: bool = False,
    ) -> tuple[list[PubMedArticle], list[ToolTraceEntry]]:
        """Search PubMed and fetch structured article summaries."""
        clean_query = query.strip()
        if not clean_query:
            return [], [
                ToolTraceEntry(
                    tool="pubmed",
                    endpoint=f"{EUTILS_BASE}/esearch.fcgi",
                    status="empty",
                    detail="Empty search query",
                )
            ]

        traces: list[ToolTraceEntry] = []
        search_params: dict[str, str | int] = {
            "db": "pubmed",
            "term": clean_query,
            "retmax": max(1, min(limit, 15)),
            "sort": "relevance",
            "retmode": "json",
            "tool": "medisense-ai",
            "email": self._email,
        }
        if self._api_key:
            search_params["api_key"] = self._api_key

        esearch_data, search_trace = await self._client.get_json(
            "pubmed.esearch",
            f"{EUTILS_BASE}/esearch.fcgi",
            params=search_params,
            ttl_seconds=43200,
            tool_name="pubmed_esearch",
        )
        traces.append(search_trace)

        pmids: list[str] = [
            str(uid)
            for uid in (esearch_data or {}).get("esearchresult", {}).get("idlist") or []
        ]
        if not pmids:
            if search_trace.status == "ok":
                search_trace.status = "empty"
            return [], traces

        summary_params: dict[str, str] = {
            "db": "pubmed",
            "id": ",".join(pmids),
            "retmode": "json",
            "tool": "medisense-ai",
            "email": self._email,
        }
        if self._api_key:
            summary_params["api_key"] = self._api_key

        esummary_data, sum_trace = await self._client.get_json(
            "pubmed.esummary",
            f"{EUTILS_BASE}/esummary.fcgi",
            params=summary_params,
            ttl_seconds=86400,
            tool_name="pubmed_esummary",
        )
        traces.append(sum_trace)

        abstract_map: dict[str, str] = {}
        if include_abstracts and pmids:
            efetch_params: dict[str, str] = {
                "db": "pubmed",
                "id": ",".join(pmids),
                "retmode": "xml",
                "tool": "medisense-ai",
                "email": self._email,
            }
            if self._api_key:
                efetch_params["api_key"] = self._api_key
            xml_body, efetch_trace = await self._client.get_text(
                "pubmed.efetch",
                f"{EUTILS_BASE}/efetch.fcgi",
                params=efetch_params,
                ttl_seconds=86400,
                tool_name="pubmed_efetch",
            )
            traces.append(efetch_trace)
            abstract_map = parse_pubmed_efetch_xml(xml_body)

        result_map = (esummary_data or {}).get("result") or {}
        articles: list[PubMedArticle] = []
        for pmid in pmids:
            item = result_map.get(pmid)
            if not isinstance(item, dict):
                continue

            authors = [
                str(a.get("name"))
                for a in (item.get("authors") or [])[:3]
                if a.get("name")
            ]
            doi: str | None = None
            for aid in item.get("articleids") or []:
                if aid.get("idtype") == "doi" and aid.get("value"):
                    doi = str(aid["value"])
                    break

            pub_types = [str(pt) for pt in (item.get("pubtype") or [])]
            evidence_level, is_retracted = classify_pubmed_evidence(pub_types)
            articles.append(
                PubMedArticle(
                    pmid=pmid,
                    title=str(item.get("title") or f"PubMed Article {pmid}").rstrip("."),
                    journal=str(item.get("fulljournalname") or item.get("source") or "Unknown"),
                    pub_date=str(item.get("pubdate") or "Unknown"),
                    pub_types=pub_types,
                    evidence_level=evidence_level,
                    is_retracted=is_retracted,
                    authors=authors,
                    doi=doi,
                    abstract=abstract_map.get(pmid),
                    url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                )
            )

        return articles, traces
