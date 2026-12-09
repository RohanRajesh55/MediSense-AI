"""Tests for live citation auditing, FDA recalls, organ dosing, and PubMed XML abstracts."""

from __future__ import annotations

import httpx
from fastapi.testclient import TestClient

from medisense.api import create_app
from medisense.cache import SQLiteTTLCache
from medisense.connectors.base import CachedAPIClient
from medisense.connectors.pubmed import PubMedConnector, parse_pubmed_efetch_xml
from medisense.mcp_server import create_mcp_server
from medisense.safety.citation_verifier import extract_auditable_citations
from medisense.service import MediSenseService


def test_extract_auditable_citations_normalizes_and_deduplicates() -> None:
    text = (
        "Confirmed in PMID:38241775, pmid 38241775, NCT04375241, and DOI 10.1056/NEJMoa2032183). "
        "Also compare https://doi.org/10.1000/retracted.1;"
    )
    items = extract_auditable_citations(text)
    assert items == [
        ("PMID", "38241775"),
        ("NCT", "NCT04375241"),
        ("DOI", "10.1056/NEJMoa2032183"),
        ("DOI", "10.1000/retracted.1"),
    ]


def test_parse_pubmed_efetch_xml_handles_structured_and_non_xml() -> None:
    assert parse_pubmed_efetch_xml(None) == {}
    assert parse_pubmed_efetch_xml('{"error":"not xml"}') == {}
    assert parse_pubmed_efetch_xml("<broken><xml") == {}

    xml_payload = """
    <PubmedArticleSet>
      <PubmedArticle>
        <MedlineCitation>
          <PMID>38241775</PMID>
          <Article>
            <Abstract>
              <AbstractText Label="BACKGROUND">
                Obesity increases cardiometabolic risk.
              </AbstractText>
              <AbstractText Label="RESULTS">Mean weight reduction was 14.9%.</AbstractText>
            </Abstract>
          </Article>
        </MedlineCitation>
      </PubmedArticle>
    </PubmedArticleSet>
    """
    parsed = parse_pubmed_efetch_xml(xml_payload)
    assert parsed["38241775"] == (
        "BACKGROUND: Obesity increases cardiometabolic risk.\n\n"
        "RESULTS: Mean weight reduction was 14.9%."
    )


def _mock_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        params = request.url.params

        if path.endswith("/rxcui.json"):
            return httpx.Response(200, json={"idGroup": {"rxnormId": ["6809"]}})
        if path.endswith("/6809/properties.json"):
            return httpx.Response(
                200, json={"properties": {"rxcui": "6809", "name": "metformin", "tty": "IN"}}
            )
        if path.endswith("/rxclass/class/byRxcui.json"):
            return httpx.Response(200, json={"rxclassDrugInfoList": {}})
        if path.endswith("/v1/pair"):
            return httpx.Response(200, json=[])
        if path.endswith("/drug/label.json"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "openfda": {
                                "generic_name": ["METFORMIN"],
                                "brand_name": ["GLUCOPHAGE"],
                            },
                            "boxed_warning": ["Lactic acidosis risk."],
                            "use_in_specific_populations": [
                                "Assess eGFR before initiating metformin; "
                                "contraindicated with eGFR below 30 mL/min. "
                                "Avoid use in patients with clinical or "
                                "laboratory evidence of hepatic disease."
                            ],
                            "dosage_and_administration": [
                                "In moderate renal impairment (eGFR 30-45 mL/min), "
                                "weigh benefit vs risk."
                            ],
                        }
                    ]
                },
            )
        if path.endswith("/drug/enforcement.json"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "recall_number": "D-0422-2026",
                            "classification": "Class II",
                            "status": "Ongoing",
                            "recall_initiation_date": "20260120",
                            "reason_for_recall": "NDMA impurity above acceptable daily intake.",
                        }
                    ]
                },
            )
        if path.endswith("/drug/event.json"):
            return httpx.Response(200, json={"results": []})
        if path.endswith("/api/v2/studies"):
            return httpx.Response(200, json={"studies": []})
        if path.endswith("/api/v2/studies/NCT04375241"):
            return httpx.Response(
                200,
                json={
                    "protocolSection": {
                        "identificationModule": {
                            "nctId": "NCT04375241",
                            "briefTitle": "Metformin Study",
                        },
                        "statusModule": {"overallStatus": "COMPLETED"},
                    }
                },
            )
        if path.endswith("/esearch.fcgi"):
            return httpx.Response(200, json={"esearchresult": {"idlist": ["38241775"]}})
        if path.endswith("/esummary.fcgi"):
            ids = params.get("id", "").split(",")
            result: dict[str, object] = {}
            if "38241775" in ids:
                result["38241775"] = {
                    "title": "Real Semaglutide Outcomes Trial.",
                    "source": "NEJM",
                    "pubdate": "2024",
                    "pubtype": ["Randomized Controlled Trial"],
                }
            if "99112233" in ids:
                result["99112233"] = {
                    "title": "Withdrawn Clinical Report.",
                    "source": "JAMA",
                    "pubdate": "2023",
                    "pubtype": ["Journal Article", "Retracted Publication"],
                }
            return httpx.Response(200, json={"result": result})
        if path.endswith("/efetch.fcgi"):
            return httpx.Response(
                200,
                text=(
                    "<PubmedArticleSet><PubmedArticle><MedlineCitation>"
                    "<PMID>38241775</PMID><Article><Abstract>"
                    "<AbstractText Label='METHODS'>Double-blind RCT.</AbstractText>"
                    "</Abstract></Article></MedlineCitation></PubmedArticle></PubmedArticleSet>"
                ),
            )
        if path == "/works/10.1056/NEJMoa2032183":
            return httpx.Response(
                200,
                json={
                    "message": {
                        "DOI": "10.1056/NEJMoa2032183",
                        "title": ["Once-Weekly Semaglutide in Adults with Overweight"],
                        "container-title": ["New England Journal of Medicine"],
                        "published": {"date-parts": [[2021]]},
                    }
                },
            )
        if path == "/works/10.1000/retracted.1":
            return httpx.Response(
                200,
                json={
                    "message": {
                        "DOI": "10.1000/retracted.1",
                        "title": ["Retracted Observational Report"],
                        "container-title": ["Lancet"],
                        "published": {"date-parts": [[2020]]},
                        "update-to": [{"type": "retraction", "label": "Retraction"}],
                    }
                },
            )
        return httpx.Response(404, json={})

    return httpx.MockTransport(handler)


async def test_live_citation_auditor_api_mcp_recalls_and_abstracts() -> None:
    cache = SQLiteTTLCache(":memory:")
    async with httpx.AsyncClient(transport=_mock_transport()) as hc:
        client = CachedAPIClient(cache=cache, http_client=hc, max_retries=0)
        svc = MediSenseService(client)

        # 1. PubMed abstract search opt-in
        articles, _ = await PubMedConnector(client).search_articles(
            "semaglutide", limit=2, include_abstracts=True
        )
        assert articles[0].abstract == "METHODS: Double-blind RCT."

        # 2. EvidenceBrief includes FDA recalls, organ_impairment, ongoing question & abstract
        brief = await svc.build_evidence_brief(medications=["metformin"], condition="diabetes")
        rep = brief.drug_safety_reports[0]
        assert len(rep.recalls) == 1
        assert rep.recalls[0].status == "Ongoing"
        assert any("eGFR" in line for line in rep.organ_impairment.renal)
        assert any("hepatic" in line.lower() for line in rep.organ_impairment.hepatic)
        assert any("ongoing Class I/II recall notice" in q for q in brief.clinician_questions)
        assert brief.pubmed_articles[0].abstract == "METHODS: Double-blind RCT."

        # 3. Live CitationAuditor mixes verified, retracted, and missing PMID/NCT/DOI
        draft = (
            "Real refs PMID:38241775, NCT04375241, 10.1056/NEJMoa2032183; "
            "retracted PMID:99112233 and 10.1000/retracted.1; "
            "fake PMID:99999999, NCT00000000, and 10.9999/fake.doi. "
            "For educational purposes only; not medical advice."
        )
        app = create_app(service=svc, enable_rate_limit=False)
        api_client = TestClient(app)

        resp = api_client.post("/api/v1/audit-citations", json={"text": draft})
        assert resp.status_code == 200
        body = resp.json()
        assert body["total_found"] == 8
        assert body["verified_count"] == 3
        assert body["retracted_count"] == 2
        assert body["not_found_count"] == 3
        assert body["has_disclaimer"] is True
        assert body["passed"] is False

        clean_resp = api_client.post(
            "/api/v1/audit-citations",
            json={
                "text": (
                    "Verified in PMID:38241775, NCT04375241, and 10.1056/NEJMoa2032183. "
                    "For educational purposes only; not medical advice."
                )
            },
        )
        assert clean_resp.status_code == 200
        assert clean_resp.json()["passed"] is True

        # 4. MCP tool exposes audit_external_citations
        mcp = create_mcp_server(service=svc)
        tools = {t.name for t in await mcp.list_tools()}
        assert "audit_external_citations" in tools
        mcp_res = await mcp.call_tool("audit_external_citations", {"text": "Fake NCT00000000"})
        assert "NOT_FOUND" in str(mcp_res)
