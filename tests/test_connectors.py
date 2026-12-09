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


def test_ncbi_pacing_applies_even_with_injected_http_client(monkeypatch) -> None:
    from medisense.connectors.base import (
        NCBI_HOST,
        NCBI_INTERVAL_NO_KEY,
        NCBI_INTERVAL_WITH_KEY,
    )

    hc = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    monkeypatch.delenv("PUBMED_API_KEY", raising=False)
    client = CachedAPIClient(cache=SQLiteTTLCache(":memory:"), http_client=hc)
    assert client._rate_limiter._intervals[NCBI_HOST] == NCBI_INTERVAL_NO_KEY

    monkeypatch.setenv("PUBMED_API_KEY", "test-key")
    keyed = CachedAPIClient(cache=SQLiteTTLCache(":memory:"), http_client=hc)
    assert keyed._rate_limiter._intervals[NCBI_HOST] == NCBI_INTERVAL_WITH_KEY


async def test_ncbi_pacing_spaces_consecutive_eutils_calls(monkeypatch) -> None:
    from medisense.connectors import base

    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(base.asyncio, "sleep", fake_sleep)
    limiter = base.HostRateLimiter({base.NCBI_HOST: 0.34})
    await limiter.wait("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi")
    await limiter.wait("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi")
    await limiter.wait("https://api.fda.gov/drug/label.json")
    assert len(sleeps) == 1 and 0 < sleeps[0] <= 0.34


async def test_pubmed_api_key_is_sent_but_never_traced_or_cached() -> None:
    from medisense.connectors.base import HostRateLimiter
    from medisense.connectors.pubmed import PubMedConnector

    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if request.url.path.endswith("esearch.fcgi"):
            return httpx.Response(200, json={"esearchresult": {"idlist": ["38001122"]}})
        return httpx.Response(
            200, json={"result": {"38001122": {"title": "A study.", "source": "J"}}}
        )

    cache = SQLiteTTLCache(":memory:")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as hc:
        client = CachedAPIClient(cache=cache, http_client=hc, rate_limiter=HostRateLimiter())
        connector = PubMedConnector(client, api_key="SECRET-NCBI-KEY", email="dev@example.org")
        articles, traces = await connector.search_articles("aspirin")

    assert [a.pmid for a in articles] == ["38001122"]
    assert all("api_key=SECRET-NCBI-KEY" in url for url in seen)
    assert all("SECRET" not in t.endpoint for t in traces)
    assert all("dev%40example.org" in t.endpoint for t in traces)


async def test_retry_after_header_is_honored_on_429(monkeypatch) -> None:
    from medisense.connectors import base

    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(base.asyncio, "sleep", fake_sleep)
    attempts = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        if attempts["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "2"}, json={})
        return httpx.Response(200, json={"ok": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as hc:
        client = CachedAPIClient(
            cache=SQLiteTTLCache(":memory:"), http_client=hc, rate_limiter=base.HostRateLimiter()
        )
        data, trace = await client.get_json("t", "https://eutils.ncbi.nlm.nih.gov/x")
    assert data == {"ok": True} and trace.status == "ok"
    assert sleeps == [2.0]


def _multi_med_handler(seen: list[httpx.Request]):
    rx = {"metformin": "6809", "semaglutide": "1991302", "vicodin": "214181"}
    names = {"6809": "metformin", "1991302": "semaglutide", "214181": "Vicodin"}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.path
        params = request.url.params
        if path.endswith("/rxcui.json"):
            rid = rx.get(params.get("name", "").lower())
            return httpx.Response(200, json={"idGroup": {"rxnormId": [rid] if rid else []}})
        if path.endswith("/approximateTerm.json"):
            cands = {
                "banana bread": [{"rxcui": "891830", "name": "Banana", "score": "12.6"}],
                "metformn": [{"rxcui": "6809", "name": "metformin", "score": "8.4"}],
            }.get(params.get("term", "").lower(), [])
            return httpx.Response(200, json={"approximateGroup": {"candidate": cands}})
        if path.endswith("/properties.json"):
            cid = path.split("/")[-2]
            tty = "BN" if cid == "214181" else "IN"
            return httpx.Response(
                200, json={"properties": {"rxcui": cid, "name": names[cid], "tty": tty}}
            )
        if path.endswith("/related.json"):
            cps = [{"name": "acetaminophen"}, {"name": "hydrocodone"}]
            return httpx.Response(
                200, json={"relatedGroup": {"conceptGroup": [{"conceptProperties": cps}]}}
            )
        if path.endswith("/drug/label.json") or path.endswith("/drug/event.json"):
            return httpx.Response(404, json={})
        if path.endswith("/api/v2/studies"):
            intr = params.get("query.intr", "")
            status = params.get("filter.overallStatus", "")
            if intr == "semaglutide" and status == "RECRUITING":
                return httpx.Response(200, json={"studies": []})
            nct = {"metformin": "NCT00000001", "semaglutide": "NCT00000002"}.get(intr)
            if not nct:
                return httpx.Response(200, json={"studies": []})
            study = {
                "protocolSection": {
                    "identificationModule": {"nctId": nct, "briefTitle": intr},
                    "statusModule": {
                        "overallStatus": "RECRUITING" if status == "RECRUITING" else "COMPLETED"
                    },
                }
            }
            return httpx.Response(200, json={"studies": [study]})
        if path.endswith("/esearch.fcgi"):
            term = params.get("term", "")
            ids = ["30000001"] if "metformin" in term else ["30000002"]
            return httpx.Response(200, json={"esearchresult": {"idlist": ids}})
        if path.endswith("/esummary.fcgi"):
            ids = params.get("id", "").split(",")
            return httpx.Response(
                200, json={"result": {i: {"title": f"Article {i}", "source": "J"} for i in ids}}
            )
        return httpx.Response(404, json={})

    return handler


async def test_evidence_brief_queries_every_medication() -> None:
    from medisense.connectors.base import HostRateLimiter
    from medisense.service import MediSenseService

    seen: list[httpx.Request] = []
    transport = httpx.MockTransport(_multi_med_handler(seen))
    async with httpx.AsyncClient(transport=transport) as hc:
        svc = MediSenseService(
            CachedAPIClient(
                cache=SQLiteTTLCache(":memory:"), http_client=hc, rate_limiter=HostRateLimiter()
            )
        )
        brief = await svc.build_evidence_brief(
            medications=["metformin", "semaglutide"], condition="type 2 diabetes"
        )

    assert {t.nct_id for t in brief.clinical_trials} == {"NCT00000001", "NCT00000002"}
    assert {a.pmid for a in brief.pubmed_articles} == {"30000001", "30000002"}
    # Semaglutide had no recruiting study: the active/completed fallback filled the gap.
    sema = next(t for t in brief.clinical_trials if t.nct_id == "NCT00000002")
    assert sema.status == "COMPLETED"
    intr_queried = {r.url.params.get("query.intr") for r in seen if "studies" in r.url.path}
    assert intr_queried == {"metformin", "semaglutide"}


async def test_trials_fall_back_to_active_and_completed_statuses() -> None:
    from medisense.connectors.base import HostRateLimiter
    from medisense.connectors.clinical_trials import FALLBACK_STATUSES, ClinicalTrialsConnector

    seen: list[httpx.Request] = []
    async with httpx.AsyncClient(transport=httpx.MockTransport(_multi_med_handler(seen))) as hc:
        client = CachedAPIClient(
            cache=SQLiteTTLCache(":memory:"), http_client=hc, rate_limiter=HostRateLimiter()
        )
        trials, trace = await ClinicalTrialsConnector(client).search_trials(
            intervention="semaglutide"
        )
        strict, strict_trace = await ClinicalTrialsConnector(client).search_trials(
            intervention="semaglutide", status_fallback=False
        )
    assert [t.nct_id for t in trials] == ["NCT00000002"]
    assert "completed" in (trace.detail or "").lower()
    statuses = [r.url.params.get("filter.overallStatus") for r in seen]
    assert statuses[:2] == ["RECRUITING", FALLBACK_STATUSES]
    assert strict == [] and strict_trace.status == "empty"


async def test_combination_products_keep_all_ingredients() -> None:
    from medisense.connectors.base import HostRateLimiter
    from medisense.connectors.rxnorm import RxNormConnector

    seen: list[httpx.Request] = []
    async with httpx.AsyncClient(transport=httpx.MockTransport(_multi_med_handler(seen))) as hc:
        client = CachedAPIClient(
            cache=SQLiteTTLCache(":memory:"), http_client=hc, rate_limiter=HostRateLimiter()
        )
        drug, _ = await RxNormConnector(client).normalize_drug("Vicodin")
        await OpenFDAConnector(client).lookup_drug_safety(drug)

    assert drug.ingredient_name == "acetaminophen, hydrocodone"
    label_searches = [r.url.params["search"] for r in seen if r.url.path.endswith("label.json")]
    assert 'openfda.generic_name:"acetaminophen" AND openfda.generic_name:"hydrocodone"' in (
        label_searches
    )
    faers = [r.url.params["search"] for r in seen if r.url.path.endswith("event.json")]
    assert faers == [
        'patient.drug.medicinalproduct:"acetaminophen" AND '
        'patient.drug.medicinalproduct:"hydrocodone"'
    ]


async def test_weak_rxnorm_approximate_matches_stay_unmapped() -> None:
    from medisense.connectors.base import HostRateLimiter
    from medisense.connectors.rxnorm import RxNormConnector
    from medisense.connectors.text_utils import name_similarity, split_ingredients

    async with httpx.AsyncClient(transport=httpx.MockTransport(_multi_med_handler([]))) as hc:
        client = CachedAPIClient(
            cache=SQLiteTTLCache(":memory:"), http_client=hc, rate_limiter=HostRateLimiter()
        )
        junk, _ = await RxNormConnector(client).normalize_drug("banana bread")
        typo, _ = await RxNormConnector(client).normalize_drug("metformn")

    assert junk.rxcui is None and junk.match_type == "unmapped"
    assert typo.rxcui == "6809" and typo.match_type == "approximate"
    assert name_similarity("amoxicilin 500", "amoxicillin 500 MG Oral Capsule") >= 0.75
    assert split_ingredients("acetaminophen / hydrocodone, acetaminophen") == [
        "acetaminophen",
        "hydrocodone",
    ]
