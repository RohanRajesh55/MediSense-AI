"""Tests for live citation auditing, FDA recalls, organ dosing, and PubMed XML abstracts."""

from __future__ import annotations

import httpx
from fastapi.testclient import TestClient

from medisense.api import create_app
from medisense.cache import SQLiteTTLCache
from medisense.connectors.base import CachedAPIClient
from medisense.connectors.citation_audit import CitationAuditor
from medisense.connectors.pubmed import PubMedConnector, parse_pubmed_efetch_xml
from medisense.mcp_server import create_mcp_server
from medisense.safety.citation_verifier import (
    extract_auditable_citations,
    parse_citation_targets,
)
from medisense.safety.ddi_rules import evaluate_structured_ddis
from medisense.schemas import FDADrugSafetyReport, NormalizedDrug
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

    multi = (
        "Once-weekly semaglutide trial (Wilding et al., 2021, 10.1056/NEJMoa2032183, "
        "NCT03548935) and GLP-1 emergency clinicians review (PMID:38241775)."
    )
    targets = {t.id: t for t in parse_citation_targets(multi)}
    assert targets["10.1056/NEJMoa2032183"].claimed_authors == ["Wilding"]
    assert targets["10.1056/NEJMoa2032183"].claimed_year == "2021"
    assert targets["38241775"].claimed_authors == []
    assert targets["38241775"].claimed_year is None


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


def test_structured_ddi_severity_rules_and_triple_whammy() -> None:
    def _rep(name: str, classes: list[str] | None = None) -> FDADrugSafetyReport:
        return FDADrugSafetyReport(
            query=name,
            normalized=NormalizedDrug(query=name, canonical_name=name, ingredient_name=name),
            drug_classes=classes or [],
        )

    contra = evaluate_structured_ddis([_rep("nitroglycerin"), _rep("sildenafil")])
    assert contra[0].severity == "CONTRAINDICATED"
    assert contra[0].rule_id == "DDI-NITRATE-PDE5"

    triple = evaluate_structured_ddis(
        [_rep("lisinopril"), _rep("furosemide"), _rep("ibuprofen")]
    )
    rule_ids = {w.rule_id for w in triple}
    assert "DDI-TRIPLE-WHAMMY" in rule_ids


async def test_frankenstein_mismatch_bibtex_shortages_and_openalex() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/rxcui.json"):
            id_val = "11289" if "warfarin" in str(request.url).lower() else "5640"
            return httpx.Response(200, json={"idGroup": {"rxnormId": [id_val]}})
        if path.endswith("/properties.json"):
            cid = path.split("/")[-2]
            name = "warfarin" if cid == "11289" else "ibuprofen"
            return httpx.Response(
                200, json={"properties": {"rxcui": cid, "name": name, "tty": "IN"}}
            )
        if path.endswith("/drug/label.json"):
            return httpx.Response(
                200,
                json={
                    "results": [{"openfda": {"generic_name": ["IBUPROFEN"]}, "warnings": ["GI"]}]
                },
            )
        if path.endswith("/drug/shortages.json"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "generic_name": "Ibuprofen Suspension",
                            "status": "Current",
                            "availability": "Limited Availability",
                            "related_info": "Manufacturing capacity delay.",
                        }
                    ]
                },
            )
        if path.endswith("/drug/enforcement.json") or path.endswith("/drug/event.json"):
            return httpx.Response(200, json={"results": []})
        if path.endswith("/rxclass/class/byRxcui.json"):
            return httpx.Response(200, json={"rxclassDrugInfoList": {}})
        if path.endswith("/v1/pair"):
            return httpx.Response(200, json=[])
        if path.endswith("/api/v2/studies"):
            return httpx.Response(200, json={"studies": []})
        if path.endswith("/api/v2/studies/NCT04375241"):
            return httpx.Response(
                200,
                json={
                    "protocolSection": {
                        "identificationModule": {
                            "nctId": "NCT04375241",
                            "briefTitle": "Detection of Asymptomatic Atrial Fibrillation",
                        },
                        "statusModule": {"overallStatus": "COMPLETED"},
                        "conditionsModule": {"conditions": ["Atrial Fibrillation"]},
                    }
                },
            )
        if path == "/works/10.1056/NEJMoa2032183":
            return httpx.Response(
                200,
                json={
                    "message": {
                        "DOI": "10.1056/NEJMoa2032183",
                        "title": ["Once-Weekly Semaglutide in Adults with Overweight"],
                        "container-title": ["NEJM"],
                        "published": {"date-parts": [[2021]]},
                        "author": [{"family": "Wilding", "given": "John"}],
                    }
                },
            )
        if path.endswith("/works") and "api.openalex.org" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "doi": "https://doi.org/10.1056/nejmoa2032183",
                            "is_retracted": False,
                            "cited_by_count": 6648,
                        }
                    ]
                },
            )
        if path.endswith("/esearch.fcgi"):
            return httpx.Response(200, json={"esearchresult": {"idlist": []}})
        return httpx.Response(404, json={})

    cache = SQLiteTTLCache(":memory:")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as hc:
        svc = MediSenseService(CachedAPIClient(cache=cache, http_client=hc, max_retries=0))

        # 1. Brief populates structured_interactions, shortages & alert clinician questions
        brief = await svc.build_evidence_brief(medications=["warfarin", "ibuprofen"])
        assert any(d.rule_id == "DDI-COAG-NSAID" for d in brief.structured_interactions)
        assert any("Structured interaction alert" in q for q in brief.clinician_questions)
        assert any(
            s.availability == "Limited Availability"
            for s in brief.drug_safety_reports[0].shortages
        )

        # 2. BibTeX + prose Frankenstein detector catches wrong author/year/topic
        bib_and_prose = (
            "@article{fake2015,\n"
            "  author = {Smith, Jane},\n"
            "  title = {Cardiac pacing in heart block},\n"
            "  year = {2015},\n"
            "  doi = {10.1056/NEJMoa2032183}\n"
            "}\n"
            "Semaglutide weight loss and obesity trial NCT04375241. "
            "For educational purposes only; not medical advice."
        )
        res, _ = await svc.audit_citations(bib_and_prose)
        assert res.total_found == 2
        assert res.mismatch_count == 2
        assert res.passed is False
        assert res.entries[0].status == "MISMATCH_SUSPECTED"
        assert res.entries[0].citation_count == 6648
        assert res.entries[1].status == "MISMATCH_SUSPECTED"

        # 3. Clean matching Wilding 2021 passes + keeps citation_count
        clean_bib = (
            "@article{wilding2021,\n"
            "  author = {Wilding, John},\n"
            "  title = {Once-Weekly Semaglutide in Adults with Overweight},\n"
            "  year = {2021},\n"
            "  doi = {10.1056/NEJMoa2032183}\n"
            "}\n"
            "Not medical advice."
        )
        clean_res, _ = await svc.audit_citations(clean_bib)
        assert clean_res.passed is True
        assert clean_res.mismatch_count == 0
        assert clean_res.entries[0].citation_count == 6648


async def test_audit_does_not_pass_when_a_lookup_failed() -> None:
    mocked = _mock_transport()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.crossref.org":
            return httpx.Response(400, json={})
        return mocked.handler(request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as hc:
        client = CachedAPIClient(cache=SQLiteTTLCache(":memory:"), http_client=hc, max_retries=0)
        result, _ = await CitationAuditor(client).audit_text(
            "PMID:38241775, 10.1056/NEJMoa2032183. Educational use only; not medical advice."
        )
    assert sorted(e.status for e in result.entries) == ["ERROR", "VERIFIED"]
    assert result.passed is False
