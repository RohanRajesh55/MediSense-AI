"""Tests for async biomedical connectors, retry logic, and SQLite TTL caching."""

import json
from pathlib import Path

import httpx
import pytest

from medisense.cache import SQLiteTTLCache
from medisense.connectors.base import CachedAPIClient
from medisense.connectors.openfda import OpenFDAConnector, _match_symptoms_against_text, _to_bullets
from medisense.schemas import AdverseReactionSignal, NormalizedDrug

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "openfda_special_populations.json"


async def test_rxnorm_brand_to_ingredient_and_cache_hit(mock_service) -> None:
    service, calls, _ = mock_service

    norm1, traces1 = await service.rxnorm.normalize_drug("Advil")
    assert norm1.rxcui == "153010"
    assert norm1.ingredient_name == "ibuprofen"
    assert norm1.match_type == "exact"
    assert all(not t.cache_hit for t in traces1)

    initial_rxcui_calls = calls["/REST/rxcui.json"]
    norm2, traces2 = await service.rxnorm.normalize_drug("Advil")
    assert norm2.ingredient_name == "ibuprofen"
    assert all(t.cache_hit for t in traces2)
    assert calls["/REST/rxcui.json"] == initial_rxcui_calls


async def test_rxnorm_approximate_and_unmapped(mock_service) -> None:
    service, _, _ = mock_service
    approx, _ = await service.rxnorm.normalize_drug("ibuprofn")
    assert approx.rxcui == "5640"
    assert approx.match_type == "approximate"

    unmapped, _ = await service.rxnorm.normalize_drug("zzzunknown")
    assert unmapped.rxcui is None
    assert unmapped.match_type == "unmapped"


async def test_openfda_label_faers_and_symptom_overlap(mock_service) -> None:
    service, _, _ = mock_service
    report, _ = await service.lookup_single_drug_safety(
        "Advil", symptoms=["stomach pain", "nausea"]
    )
    assert report.boxed_warning is not None
    assert "stomach pain (FDA label)" in report.symptom_label_matches
    assert "nausea (FDA label & FAERS)" in report.symptom_label_matches
    assert report.faers_top_reactions[0].term == "NAUSEA"


def test_symptom_matches_require_word_boundaries() -> None:
    faers = [
        AdverseReactionSignal(term="PAIN IN EXTREMITY", report_count=12),
        AdverseReactionSignal(term="NAUSEA", report_count=8),
        AdverseReactionSignal(term="GASTROINTESTINAL HAEMORRHAGE", report_count=3),
    ]

    matches = _match_symptoms_against_text(
        ["rash", "pain", "itch", "gas", " stomach__pain ", "nausea"],
        ["TRASH, PAINT, STITCH, and GASTRIC; severe stomach__pain and nausea."],
        faers,
    )

    assert matches == [
        "pain (FDA label & FAERS)",
        "stomach pain (FDA label)",
        "nausea (FDA label & FAERS)",
    ]


async def test_clinical_trials_and_pubmed(mock_service) -> None:
    service, _, _ = mock_service
    trials, tr_trace = await service.trials.search_trials(
        condition="Osteoarthritis", intervention="Ibuprofen"
    )
    assert tr_trace.status == "ok"
    assert trials[0].nct_id == "NCT05551234"
    assert trials[0].url == "https://clinicaltrials.gov/study/NCT05551234"

    articles, pm_traces = await service.pubmed.search_articles("ibuprofen bleeding")
    assert len(pm_traces) == 2
    assert articles[0].pmid == "38001122"
    assert articles[0].doi == "10.1136/bmj.test"


async def test_service_pubmed_falls_back_when_conjunction_empty() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        params = dict(request.url.params)
        if path.endswith("/rxcui.json"):
            return httpx.Response(200, json={"idGroup": {"rxnormId": ["5640"]}})
        if path.endswith("/5640/properties.json"):
            return httpx.Response(
                200, json={"properties": {"rxcui": "5640", "name": "ibuprofen", "tty": "IN"}}
            )
        if path.endswith("/drug/label.json") or path.endswith("/drug/event.json"):
            return httpx.Response(404, json={})
        if path.endswith("/api/v2/studies"):
            return httpx.Response(200, json={"studies": []})
        if path.endswith("/esearch.fcgi"):
            term = params.get("term", "")
            if "AND" in term:
                return httpx.Response(200, json={"esearchresult": {"idlist": []}})
            return httpx.Response(200, json={"esearchresult": {"idlist": ["11223344"]}})
        if path.endswith("/esummary.fcgi"):
            return httpx.Response(
                200,
                json={
                    "result": {
                        "uids": ["11223344"],
                        "11223344": {
                            "uid": "11223344",
                            "title": "Osteoarthritis overview",
                            "fulljournalname": "Lancet",
                            "pubdate": "2024",
                            "pubtype": ["Review"],
                            "authors": [],
                            "articleids": [],
                        },
                    }
                },
            )
        return httpx.Response(404, json={})

    from medisense.service import MediSenseService

    cache = SQLiteTTLCache(":memory:")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as hc:
        svc = MediSenseService(CachedAPIClient(cache=cache, http_client=hc))
        brief = await svc.build_evidence_brief(
            medications=["ibuprofen"], condition="osteoarthritis"
        )
        assert len(brief.pubmed_articles) == 1
        assert brief.pubmed_articles[0].pmid == "11223344"
        assert "PMID:11223344" in brief.verified_citation_registry


async def test_retry_on_503_and_404_empty() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if request.url.path == "/flaky":
            if attempts == 1:
                return httpx.Response(503, json={"err": "busy"})
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(404, json={})

    cache = SQLiteTTLCache(":memory:")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as hc:
        client = CachedAPIClient(cache=cache, http_client=hc)
        data, trace = await client.get_json("test.flaky", "https://example.org/flaky")
        assert data == {"ok": True}
        assert trace.status == "ok"
        assert attempts == 2

        empty_data, empty_trace = await client.get_json("test.missing", "https://example.org/missing")
        assert empty_data is None
        assert empty_trace.status == "empty"


def test_to_bullets_handles_none_and_whitespace() -> None:
    assert _to_bullets(None) == []
    assert _to_bullets("") == []
    assert _to_bullets("   \n\t\u00a0 ") == []
    assert _to_bullets(["", "   "]) == []
    assert _to_bullets("No data.") == ["No data."]
    assert _to_bullets("Avoid in pregnancy. Monitor closely.") == [
        "Avoid in pregnancy.",
        "Monitor closely.",
    ]
    # Ensure '+N more' notice is not counted twice or deduplicated away
    many = " ".join(
        f"Sentence {i} contains clinically relevant safety guidance." for i in range(1, 14)
    )
    assert _to_bullets(many)[-1] == "+1 more item on the full FDA label."


async def test_openfda_special_populations_fixture_parity() -> None:
    cases = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    drug = NormalizedDrug(
        query="testmed",
        rxcui="999999",
        canonical_name="testmed",
        ingredient_name="testmed",
        term_type="IN",
        match_type="exact",
    )

    for case in cases:
        label_payload = case["label"]

        def handler(request: httpx.Request, payload=label_payload) -> httpx.Response:
            if request.url.path.endswith("/drug/label.json"):
                return httpx.Response(200, json={"results": [payload]})
            if request.url.path.endswith("/drug/event.json"):
                return httpx.Response(404, json={})
            return httpx.Response(404, json={})

        cache = SQLiteTTLCache(":memory:")
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as hc:
            connector = OpenFDAConnector(CachedAPIClient(cache=cache, http_client=hc))
            report, _ = await connector.lookup_drug_safety(drug)
            assert report.special_populations.model_dump() == case["expected"], case["id"]


async def test_openfda_404_returns_empty_special_populations() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": {"code": "NOT_FOUND"}})

    drug = NormalizedDrug(
        query="missingmed",
        rxcui=None,
        canonical_name="missingmed",
        ingredient_name="missingmed",
        match_type="unmapped",
    )
    cache = SQLiteTTLCache(":memory:")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as hc:
        connector = OpenFDAConnector(CachedAPIClient(cache=cache, http_client=hc))
        report, traces = await connector.lookup_drug_safety(drug)
        assert report.special_populations.model_dump() == {
            "pregnancy": [],
            "lactation": [],
            "pediatric": [],
            "geriatric": [],
        }
        assert all(t.status == "empty" for t in traces)


async def test_openfda_429_and_network_error_not_hidden_as_empty() -> None:
    drug = NormalizedDrug(
        query="ratelimited",
        rxcui="12345",
        canonical_name="ratelimited",
        ingredient_name="ratelimited",
        term_type="IN",
        match_type="exact",
    )

    def handler_429(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "rate limit"})

    cache_429 = SQLiteTTLCache(":memory:")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler_429)) as hc:
        connector = OpenFDAConnector(
            CachedAPIClient(cache=cache_429, http_client=hc, max_retries=0)
        )
        _, traces = await connector.lookup_drug_safety(drug)
        label_traces = [t for t in traces if t.tool == "openfda_label"]
        assert label_traces
        assert all(t.status == "error" and "429" in (t.detail or "") for t in label_traces)

    def handler_net_err(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("network down", request=request)

    cache_net = SQLiteTTLCache(":memory:")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler_net_err)) as hc:
        connector = OpenFDAConnector(
            CachedAPIClient(cache=cache_net, http_client=hc, max_retries=0)
        )
        _, traces = await connector.lookup_drug_safety(drug)
        label_traces = [t for t in traces if t.tool == "openfda_label"]
        assert label_traces
        assert all(t.status == "error" and "network down" in (t.detail or "") for t in label_traces)

    class RaisingClient(CachedAPIClient):
        async def get_json(self, *args, **kwargs):
            raise httpx.ConnectError("upstream unreachable")

    with pytest.raises(httpx.ConnectError, match="upstream unreachable"):
        await OpenFDAConnector(RaisingClient(cache=SQLiteTTLCache(":memory:"))).lookup_drug_safety(
            drug
        )
