"""Tests for v2.1.0 research & clinical-utility features across Python connectors."""

from __future__ import annotations

import httpx

from medisense.cache import SQLiteTTLCache
from medisense.connectors.base import CachedAPIClient, HostRateLimiter
from medisense.connectors.text_utils import classify_pubmed_evidence, expand_class_terms
from medisense.safety.faers_signals import compute_disproportionality
from medisense.service import MediSenseService


def test_compute_disproportionality_evans_and_edge_cases() -> None:
    """PRR, Yates chi2, ROR 95% CI, IC025, and zero-cell guardrails behave accurately."""
    sig = compute_disproportionality(
        a=4000, drug_total=200000, event_total=50000, faers_total=20000000
    )
    assert sig is not None
    assert sig["is_disproportionality_signal"] is True
    assert sig["prr"] > 8.0
    assert sig["chi2"] > 1000.0
    assert 1.0 < sig["ror_ci_low"] < sig["ror"] < sig["ror_ci_high"]
    assert sig["ic_025"] > 0

    low_count = compute_disproportionality(
        a=2, drug_total=200000, event_total=50000, faers_total=20000000
    )
    assert low_count is not None
    assert low_count["is_disproportionality_signal"] is False

    assert compute_disproportionality(0, 100, 100, 10000) is None
    assert compute_disproportionality(10, 10, 100, 10000) is None
    assert compute_disproportionality(10, 100, 10, 10000) is None
    assert compute_disproportionality(10, 5000, 5000, 9990) is None


def test_pubmed_evidence_grading_and_retraction_detection() -> None:
    """NCBI publication types map cleanly to evidence levels and flag retractions."""
    assert classify_pubmed_evidence(["Meta-Analysis", "Journal Article"]) == (
        "Meta-Analysis / Systematic Review",
        False,
    )
    assert classify_pubmed_evidence(["Randomized Controlled Trial", "Retracted Publication"]) == (
        "Randomized Controlled Trial",
        True,
    )
    assert classify_pubmed_evidence(["Clinical Trial"]) == ("Clinical Trial", False)
    assert classify_pubmed_evidence(["Cohort Studies", "Observational Study"]) == (
        "Observational / Cohort Study",
        False,
    )
    assert classify_pubmed_evidence(["Case Reports"]) == ("Case Report", False)
    assert classify_pubmed_evidence([]) == ("Journal Article", False)


def test_expand_class_terms_extracts_clinical_aliases() -> None:
    """FDA EPC/MOA class strings expand to short label-scan aliases."""
    terms = expand_class_terms(
        ["Nonsteroidal Anti-inflammatory Drug [EPC]", "Cyclooxygenase Inhibitors"]
    )
    assert "nsaid" in terms
    assert "nsaids" in terms
    # Live RxClass FDASPL EPC "Serotonin Reuptake Inhibitor" (N0000175696) includes SARIs
    # (trazodone, nefazodone), so only "Selective Serotonin Reuptake Inhibitor" maps to SSRIs.
    sri_terms = expand_class_terms(["Serotonin Reuptake Inhibitor"])
    assert "serotonergic" in sri_terms
    assert "ssri" not in sri_terms and "ssris" not in sri_terms
    ssri_atc_terms = expand_class_terms(
        ["Serotonin Reuptake Inhibitor"],
        ["N06AB (Selective serotonin reuptake inhibitors)"],
    )
    assert "ssri" in ssri_atc_terms and "ssris" in ssri_atc_terms
    assert "cytochrome p450 2c19 inhibitors" not in expand_class_terms(
        ["Cytochrome P450 2C19 Inhibitors"]
    )


async def test_rxclass_atc_enrichment_prefers_single_ingredient_over_combos() -> None:
    """RxClass ATC fetch keeps single-ingredient ATC codes and drops MIN combo bleed."""
    from medisense.connectors.pharmacogenomics import RxClassConnector

    def handler(request: httpx.Request) -> httpx.Response:
        if (
            request.url.path.endswith("/rxclass/class/byRxcui.json")
            and request.url.params.get("relaSource") == "ATC"
        ):
            return httpx.Response(
                200,
                json={
                    "rxclassDrugInfoList": {
                        "rxclassDrugInfo": [
                            {
                                "minConcept": {
                                    "rxcui": "1189803",
                                    "name": "simvastatin / sitagliptin",
                                    "tty": "MIN",
                                },
                                "rxclassMinConceptItem": {
                                    "classId": "A10BH",
                                    "className": "Dipeptidyl peptidase 4 (DPP-4) inhibitors",
                                    "classType": "ATC1-4",
                                },
                            },
                            {
                                "minConcept": {
                                    "rxcui": "36567",
                                    "name": "simvastatin",
                                    "tty": "IN",
                                },
                                "rxclassMinConceptItem": {
                                    "classId": "C10AA",
                                    "className": "HMG CoA reductase inhibitors",
                                    "classType": "ATC1-4",
                                },
                            },
                        ]
                    }
                },
            )
        return httpx.Response(404, json={})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as hc:
        conn = RxClassConnector(
            CachedAPIClient(
                cache=SQLiteTTLCache(":memory:"), http_client=hc, rate_limiter=HostRateLimiter()
            )
        )
        atc_codes, trace = await conn.get_atc_codes("36567")
    assert atc_codes == ["C10AA (HMG CoA reductase inhibitors)"]
    assert trace is not None and trace.status == "ok"


def _research_handler(request: httpx.Request) -> httpx.Response:
    path, params = request.url.path, request.url.params
    if path.endswith("/rxcui.json"):
        name = params.get("name", "").lower()
        rxcuis = {"ibuprofen": "5640", "warfarin": "11289"}
        rid = rxcuis.get(name)
        return httpx.Response(200, json={"idGroup": {"rxnormId": [rid] if rid else []}})
    if path.endswith("/properties.json"):
        cid = path.split("/")[-2]
        names = {"5640": "ibuprofen", "11289": "warfarin"}
        return httpx.Response(
            200, json={"properties": {"rxcui": cid, "name": names[cid], "tty": "IN"}}
        )
    if path.endswith("/rxclass/class/byRxcui.json"):
        if params.get("relaSource") == "ATC":
            if params.get("rxcui") == "5640":
                return httpx.Response(
                    200,
                    json={
                        "rxclassDrugInfoList": {
                            "rxclassDrugInfo": [
                                {
                                    "minConcept": {"tty": "MIN", "name": "codeine / ibuprofen"},
                                    "rxclassMinConceptItem": {
                                        "classId": "N02AJ",
                                        "className": "Opioids in combination",
                                        "classType": "ATC1-4",
                                    },
                                },
                                {
                                    "minConcept": {"tty": "IN", "name": "ibuprofen"},
                                    "rxclassMinConceptItem": {
                                        "classId": "M01AE",
                                        "className": "Propionic acid derivatives",
                                        "classType": "ATC1-4",
                                    },
                                },
                            ]
                        }
                    },
                )
            return httpx.Response(200, json={"rxclassDrugInfoList": {}})
        if params.get("rxcui") == "5640":
            return httpx.Response(
                200,
                json={
                    "rxclassDrugInfoList": {
                        "rxclassDrugInfo": [
                            {
                                "rxclassMinConceptItem": {
                                    "classId": "N0000175721",
                                    "className": "Nonsteroidal Anti-inflammatory Drug [EPC]",
                                    "classType": "EPC",
                                }
                            }
                        ]
                    }
                },
            )
        return httpx.Response(200, json={"rxclassDrugInfoList": {}})
    if path.endswith("/v1/pair"):
        if params.get("drugid") == "eq.RxNorm:11289":
            return httpx.Response(
                200,
                json=[
                    {
                        "genesymbol": "CYP2C9",
                        "cpiclevel": "A",
                        "guidelineid": 100425,
                        "citations": ["28198005"],
                        "guideline": {
                            "name": "CPIC Guideline for Pharmacogenetics-Guided Warfarin Dosing",
                            "url": "https://cpicpgx.org/guidelines/guideline-for-warfarin-and-cyp2c9-and-vkorc1/",
                        },
                    }
                ],
            )
        return httpx.Response(200, json=[])
    if path.endswith("/drug/label.json"):
        search = params.get("search", "").lower()
        if "5640" in search:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "openfda": {"brand_name": ["ADVIL"], "generic_name": ["IBUPROFEN"]},
                            "boxed_warning": ["NSAIDs increase serious GI bleeding events."],
                            "warnings_and_cautions": [
                                "Cardiovascular risk sentence one with clinical details. " * 20
                            ],
                            "adverse_reactions": ["Nausea, dyspepsia, stomach pain."],
                            "drug_interactions": [
                                "Concomitant anticoagulants increase bleeding risk."
                            ],
                        }
                    ]
                },
            )
        if "11289" in search:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "openfda": {"brand_name": ["COUMADIN"], "generic_name": ["WARFARIN"]},
                            "boxed_warning": ["Major or fatal bleeding risk."],
                            "adverse_reactions": ["Hemorrhage, bruising."],
                            # Mentions class "NSAIDs", NOT "ibuprofen" directly!
                            "drug_interactions": ["NSAIDs substantially elevate GI bleeding risk."],
                        }
                    ]
                },
            )
        return httpx.Response(404, json={})
    if path.endswith("/drug/event.json"):
        search = params.get("search", "").lower()
        count = params.get("count", "")
        if not search and not count:
            return httpx.Response(
                200, json={"meta": {"results": {"total": 20000000}}, "results": [{}]}
            )
        if not search and count == "patient.reaction.reactionmeddrapt.exact":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"term": "GASTROINTESTINAL HAEMORRHAGE", "count": 45000},
                        {"term": "NAUSEA", "count": 400000},
                    ]
                },
            )
        if "ibuprofen" in search and not count:
            return httpx.Response(
                200, json={"meta": {"results": {"total": 200000}}, "results": [{}]}
            )
        if "ibuprofen" in search and count:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"term": "GASTROINTESTINAL HAEMORRHAGE", "count": 4200},
                        {"term": "NAUSEA", "count": 3100},
                    ]
                },
            )
        return httpx.Response(404, json={})
    if path.endswith("/api/v2/studies"):
        return httpx.Response(
            200,
            json={
                "studies": [
                    {
                        "protocolSection": {
                            "identificationModule": {
                                "nctId": "NCT09998888",
                                "briefTitle": "DDI Trial",
                            },
                            "statusModule": {"overallStatus": "RECRUITING"},
                            "designModule": {"phases": ["PHASE4"], "studyType": "INTERVENTIONAL"},
                            "eligibilityModule": {
                                "sex": "ALL",
                                "minimumAge": "18 Years",
                                "maximumAge": "80 Years",
                                "healthyVolunteers": True,
                                "eligibilityCriteria": "Inclusion Criteria: Adults on therapy.",
                            },
                        }
                    }
                ]
            },
        )
    if path.endswith("/esearch.fcgi"):
        return httpx.Response(200, json={"esearchresult": {"idlist": ["39001122"]}})
    if path.endswith("/esummary.fcgi"):
        return httpx.Response(
            200,
            json={
                "result": {
                    "39001122": {
                        "title": "Retracted study on NSAIDs.",
                        "fulljournalname": "J Test",
                        "pubdate": "2025",
                        "pubtype": ["Randomized Controlled Trial", "Retracted Publication"],
                        "authors": [{"name": "Doe J"}],
                    }
                }
            },
        )
    return httpx.Response(404, json={})


async def test_service_end_to_end_research_enrichment() -> None:
    """Verify FAERS signals, RxClass, CPIC PGx + PMIDs, class DDI, eligibility & retraction."""
    async with httpx.AsyncClient(transport=httpx.MockTransport(_research_handler)) as hc:
        svc = MediSenseService(
            CachedAPIClient(
                cache=SQLiteTTLCache(":memory:"), http_client=hc, rate_limiter=HostRateLimiter()
            )
        )
        brief = await svc.build_evidence_brief(
            medications=["ibuprofen", "warfarin"],
            symptoms=["heartburn", "ankle sprain"],
            condition="pain",
        )

    assert len(brief.drug_safety_reports) == 2
    ibu, warf = brief.drug_safety_reports

    # MedDRA synonym mapping on label + negative control stays absent
    assert any("heartburn [via dyspepsia]" in m for m in ibu.symptom_label_matches)
    assert not any("ankle sprain" in m for m in ibu.symptom_label_matches)

    # Full clean label sections are retained beyond the 550-char summary cap
    assert len(ibu.full_label_sections["warnings"]) > 800
    assert len(ibu.warnings[0]) <= 555

    # RxClass EPC tag, ATC single-ingredient code & FAERS disproportionality signal metrics
    assert "Nonsteroidal Anti-inflammatory Drug [EPC]" in ibu.drug_classes
    assert ibu.atc_codes == ["M01AE (Propionic acid derivatives)"]
    gi = next(r for r in ibu.faers_top_reactions if "HAEMORRHAGE" in r.term)
    assert gi.is_disproportionality_signal is True
    assert gi.prr and gi.prr > 2.0
    assert gi.ror_ci_low and gi.ror and gi.ror_ci_high
    assert gi.ror_ci_low < gi.ror < gi.ror_ci_high

    # Class-level co-medication cross-check: Warfarin mentions "NSAIDs" -> matches ibuprofen class!
    assert any(
        m.mentioned_drug == "ibuprofen" and m.match_type == "class" and m.matched_term == "nsaids"
        for m in warf.co_medication_mentions
    )

    # CPIC PGx guidance + cited PMID added to verified_citation_registry + clinician questions
    assert len(warf.pgx_guidance) == 1
    assert warf.pgx_guidance[0].gene == "CYP2C9"
    assert "PMID:28198005" in brief.verified_citation_registry
    assert any(
        "CYP2C9" in q and "CPIC pharmacogenomic guidelines" in q for q in brief.clinician_questions
    )

    # ClinicalTrials eligibility + PubMed evidence tier & retraction flag
    [trial] = brief.clinical_trials
    assert (trial.study_type, trial.sex, trial.min_age, trial.healthy_volunteers) == (
        "INTERVENTIONAL",
        "ALL",
        "18 Years",
        True,
    )
    [article] = brief.pubmed_articles
    assert article.evidence_level == "Randomized Controlled Trial"
    assert article.is_retracted is True
