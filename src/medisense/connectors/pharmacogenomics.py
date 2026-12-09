"""Connectors for NLM RxClass (FDA EPC/MOA classes) and CPIC Pharmacogenomics."""

from __future__ import annotations

from medisense.connectors.base import CachedAPIClient
from medisense.schemas import PharmacogenomicGuidance, ToolTraceEntry

RXCLASS_BASE = "https://rxnav.nlm.nih.gov/REST/rxclass/class/byRxcui.json"
CPIC_BASE = "https://api.cpicpgx.org/v1/pair"

_CLINICAL_CPIC_LEVELS = {"A", "A/B", "B"}


class RxClassConnector:
    """Retrieve FDA Established Pharmacologic Class & MOA tags from NLM RxClass."""

    def __init__(self, client: CachedAPIClient) -> None:
        self._client = client

    async def get_drug_classes(self, rxcui: str | None) -> tuple[list[str], ToolTraceEntry | None]:
        """Return deduplicated FDA EPC/MOA class names for *rxcui*."""
        if not rxcui:
            return [], None
        data, trace = await self._client.get_json(
            "rxclass.fdaspl",
            RXCLASS_BASE,
            params={"rxcui": rxcui, "relaSource": "FDASPL"},
            ttl_seconds=604800,
            tool_name="rxclass_fdaspl",
        )
        entries = (data or {}).get("rxclassDrugInfoList", {}).get("rxclassDrugInfo") or []
        classes: list[str] = []
        for entry in entries:
            item = entry.get("rxclassMinConceptItem") or {}
            name = str(item.get("className") or "").strip()
            ctype = str(item.get("classType") or "").upper()
            if name and ctype in {"EPC", "MOA", ""} and name not in classes:
                classes.append(name)
            if len(classes) >= 6:
                break
        if not classes and trace.status == "ok":
            trace.status = "empty"
        return classes, trace


class CPICConnector:
    """Retrieve peer-reviewed CPIC Level A/B pharmacogenomic gene-drug pairs."""

    def __init__(self, client: CachedAPIClient) -> None:
        self._client = client

    async def get_pgx_guidance(
        self, rxcui: str | None
    ) -> tuple[list[PharmacogenomicGuidance], ToolTraceEntry | None]:
        """Return clinically actionable CPIC gene-drug annotations for *rxcui*."""
        if not rxcui:
            return [], None
        data, trace = await self._client.get_json(
            "cpic.pair",
            CPIC_BASE,
            params={
                "drugid": f"eq.RxNorm:{rxcui}",
                "removed": "eq.false",
                "select": "genesymbol,cpiclevel,guidelineid,citations,guideline(name,url)",
            },
            ttl_seconds=604800,
            tool_name="cpic_pgx",
        )
        rows = data if isinstance(data, list) else []
        out: list[PharmacogenomicGuidance] = []
        seen: set[tuple[str, str]] = set()
        for row in rows:
            if not isinstance(row, dict):
                continue
            gene = str(row.get("genesymbol") or "").strip()
            level = str(row.get("cpiclevel") or "").strip()
            if not gene or not level or level.upper() not in _CLINICAL_CPIC_LEVELS:
                continue
            key = (gene.upper(), level.upper())
            if key in seen:
                continue
            seen.add(key)
            guide = row.get("guideline") if isinstance(row.get("guideline"), dict) else None
            cits = [str(c).strip() for c in (row.get("citations") or []) if c][:4]
            out.append(
                PharmacogenomicGuidance(
                    gene=gene,
                    cpic_level=level,
                    guideline_name=str(guide.get("name")) if guide and guide.get("name") else None,
                    guideline_url=str(guide.get("url")) if guide and guide.get("url") else None,
                    citations=cits,
                )
            )
        if not out and trace.status == "ok":
            trace.status = "empty"
        return out, trace
