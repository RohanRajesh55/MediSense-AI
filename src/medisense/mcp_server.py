"""MCP server exposing MediSense clinical safety and biomedical evidence tools."""

from typing import Any

try:
    from mcp.server.mcpserver import MCPServer as _MCPServer
except ImportError:  # mcp < 2.0 compatibility
    from mcp.server.fastmcp import FastMCP as _MCPServer  # type: ignore[no-redef]

from medisense.safety.citation_verifier import verify_citations
from medisense.safety.red_flags import screen_red_flags
from medisense.service import MediSenseService

INSTRUCTIONS = (
    "MediSense provides deterministic clinical red-flag screening, RxNorm medication "
    "normalization, OpenFDA drug labels & FAERS post-market signals, ClinicalTrials.gov v2 "
    "trial search, and NCBI PubMed citation retrieval. All outputs are strictly for "
    "educational, research, and appointment-preparation purposes—never medical diagnosis. "
    "Always run screen_red_flags first when symptoms are present and verify all cited "
    "PMIDs/NCT IDs with verify_citations before presenting final guidance."
)


def create_mcp_server(service: MediSenseService | None = None) -> _MCPServer:
    """Construct an MCP server bound to *service* (injectable for tests)."""
    svc = service or MediSenseService()
    mcp = _MCPServer("medisense-mcp", instructions=INSTRUCTIONS)

    @mcp.tool(name="screen_red_flags")
    def screen_red_flags_tool(symptoms: list[str], context_text: str = "") -> dict[str, Any]:
        """Run deterministic negation-aware emergency and urgent red-flag triage screening."""
        return screen_red_flags(symptoms, context_text=context_text).model_dump()

    @mcp.tool(name="normalize_medication")
    async def normalize_medication_tool(drug_name: str) -> dict[str, Any]:
        """Normalize a brand, generic, or misspelled medication name via NLM RxNorm."""
        norm, traces = await svc.rxnorm.normalize_drug(drug_name)
        return {
            "normalized": norm.model_dump(),
            "tool_trace": [t.model_dump() for t in traces],
        }

    @mcp.tool(name="lookup_drug_safety")
    async def lookup_drug_safety_tool(
        medication: str,
        symptoms: list[str] | None = None,
    ) -> dict[str, Any]:
        """Normalize a drug via RxNorm and fetch OpenFDA boxed warnings, labels, and FAERS."""
        report, traces = await svc.lookup_single_drug_safety(medication, symptoms=symptoms)
        return {
            "report": report.model_dump(),
            "tool_trace": [t.model_dump() for t in traces],
        }

    @mcp.tool(name="find_clinical_trials")
    async def find_clinical_trials_tool(
        condition: str | None = None,
        intervention: str | None = None,
        recruiting_only: bool = True,
        limit: int = 5,
    ) -> dict[str, Any]:
        """Search ClinicalTrials.gov API v2 for studies matching condition and/or intervention."""
        trials, trace = await svc.trials.search_trials(
            condition=condition,
            intervention=intervention,
            recruiting_only=recruiting_only,
            limit=limit,
        )
        return {
            "trials": [t.model_dump() for t in trials],
            "tool_trace": [trace.model_dump()],
        }

    @mcp.tool(name="search_pubmed_evidence")
    async def search_pubmed_evidence_tool(query: str, limit: int = 5) -> dict[str, Any]:
        """Query NCBI PubMed E-utilities for verified PMIDs, journals, types, and DOIs."""
        articles, traces = await svc.pubmed.search_articles(query, limit=limit)
        return {
            "articles": [a.model_dump() for a in articles],
            "tool_trace": [t.model_dump() for t in traces],
        }

    @mcp.tool(name="verify_citations")
    def verify_citations_tool(
        text: str,
        verified_registry: list[str],
        require_disclaimer: bool = True,
    ) -> dict[str, Any]:
        """Verify that every PMID, NCT ID, and RxCUI in *text* came from *verified_registry*."""
        return verify_citations(
            text, verified_registry, require_disclaimer=require_disclaimer
        ).model_dump()

    @mcp.tool(name="audit_external_citations")
    async def audit_external_citations_tool(text: str) -> dict[str, Any]:
        """Verify arbitrary PMIDs, NCT IDs, and DOIs live against PubMed, CT.gov & Crossref."""
        audit, traces = await svc.audit_citations(text)
        return {**audit.model_dump(), "tool_trace": [t.model_dump() for t in traces]}

    @mcp.tool(name="build_evidence_brief")
    async def build_evidence_brief_tool(
        symptoms: list[str] | None = None,
        medications: list[str] | None = None,
        condition: str | None = None,
        context_text: str = "",
        max_trials: int = 4,
        max_pubmed: int = 4,
    ) -> dict[str, Any]:
        """Run red-flag screen and parallel RxNorm, OpenFDA, ClinicalTrials, and PubMed calls."""
        brief = await svc.build_evidence_brief(
            symptoms=symptoms,
            medications=medications,
            condition=condition,
            context_text=context_text,
            max_trials=max_trials,
            max_pubmed=max_pubmed,
        )
        return brief.model_dump()

    return mcp


mcp = create_mcp_server()


def main() -> None:
    """Entry point for ``medisense-mcp`` stdio MCP server."""
    mcp.run()


if __name__ == "__main__":
    main()
