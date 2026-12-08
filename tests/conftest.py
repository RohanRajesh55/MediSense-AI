"""Shared pytest fixtures and deterministic offline biomedical HTTP mocks."""

import httpx
import pytest

from medisense.cache import SQLiteTTLCache
from medisense.connectors.base import CachedAPIClient, HostRateLimiter
from medisense.service import MediSenseService


def make_mock_handler():
    """Return a stateful httpx mock handler tracking request counts per path."""
    calls: dict[str, int] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        calls[path] = calls.get(path, 0) + 1
        params = dict(request.url.params)

        if path.endswith("/rxcui.json"):
            name = params.get("name", "").lower()
            if name == "advil":
                return httpx.Response(200, json={"idGroup": {"rxnormId": ["153010"]}})
            if name == "ibuprofen":
                return httpx.Response(200, json={"idGroup": {"rxnormId": ["5640"]}})
            return httpx.Response(200, json={"idGroup": {}})

        if path.endswith("/approximateTerm.json"):
            if "ibuprof" in params.get("term", "").lower():
                cand = [{"rxcui": "5640", "name": "ibuprofen"}]
                return httpx.Response(200, json={"approximateGroup": {"candidate": cand}})
            return httpx.Response(200, json={"approximateGroup": {}})

        if path.endswith("/153010/properties.json"):
            props = {"rxcui": "153010", "name": "Advil", "tty": "BN", "synonym": "Advil"}
            return httpx.Response(200, json={"properties": props})

        if path.endswith("/5640/properties.json"):
            return httpx.Response(
                200, json={"properties": {"rxcui": "5640", "name": "ibuprofen", "tty": "IN"}}
            )

        if path.endswith("/153010/related.json"):
            cg = [{"tty": "IN", "conceptProperties": [{"rxcui": "5640", "name": "ibuprofen"}]}]
            return httpx.Response(200, json={"relatedGroup": {"conceptGroup": cg}})

        if path.endswith("/drug/label.json"):
            search = params.get("search", "").lower()
            if "ibuprofen" in search or "advil" in search:
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {
                                "openfda": {
                                    "brand_name": ["ADVIL"],
                                    "generic_name": ["IBUPROFEN"],
                                    "spl_id": ["spl-1234"],
                                },
                                "boxed_warning": [
                                    "NSAIDs cause an increased risk of serious GI bleeding."
                                ],
                                "warnings_and_cautions": [
                                    "Monitor for stomach pain or ulceration."
                                ],
                                "adverse_reactions": ["Nausea, dyspepsia, stomach pain, rash."],
                                "drug_interactions": ["Warfarin, aspirin, ACE inhibitors."],
                                "contraindications": ["CABG surgery setting."],
                            }
                        ]
                    },
                )
            return httpx.Response(404, json={"error": {"code": "NOT_FOUND"}})

        if path.endswith("/drug/event.json"):
            if "ibuprofen" in params.get("search", "").lower():
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {"term": "NAUSEA", "count": 4100},
                            {"term": "GASTROINTESTINAL HAEMORRHAGE", "count": 2900},
                        ]
                    },
                )
            return httpx.Response(404, json={"error": {"code": "NOT_FOUND"}})

        if path.endswith("/api/v2/studies"):
            return httpx.Response(
                200,
                json={
                    "studies": [
                        {
                            "protocolSection": {
                                "identificationModule": {
                                    "nctId": "NCT05551234",
                                    "briefTitle": "Study of Gastroprotective NSAID Co-Therapy",
                                },
                                "statusModule": {"overallStatus": "RECRUITING"},
                                "designModule": {"phases": ["PHASE3"]},
                                "conditionsModule": {"conditions": ["Osteoarthritis"]},
                                "armsInterventionsModule": {
                                    "interventions": [{"name": "Ibuprofen"}]
                                },
                                "eligibilityModule": {
                                    "eligibilityCriteria": "Adults >= 18 years."
                                },
                                "contactsLocationsModule": {
                                    "locations": [
                                        {
                                            "facility": "Mayo Clinic",
                                            "city": "Rochester",
                                            "country": "United States",
                                        }
                                    ]
                                },
                            }
                        }
                    ]
                },
            )

        if path.endswith("/esearch.fcgi"):
            return httpx.Response(200, json={"esearchresult": {"idlist": ["38001122"]}})

        if path.endswith("/esummary.fcgi"):
            return httpx.Response(
                200,
                json={
                    "result": {
                        "uids": ["38001122"],
                        "38001122": {
                            "uid": "38001122",
                            "title": "NSAID-associated gastrointestinal bleeding risks.",
                            "fulljournalname": "BMJ Clinical Evidence",
                            "pubdate": "2025 Jan",
                            "pubtype": ["Review"],
                            "authors": [{"name": "Smith J"}],
                            "articleids": [{"idtype": "doi", "value": "10.1136/bmj.test"}],
                        },
                    }
                },
            )

        return httpx.Response(404, json={})

    return httpx.MockTransport(handler), calls


@pytest.fixture
def mock_transport():
    """Return raw MockTransport and call-count map for shared connector tests."""
    return make_mock_handler()


@pytest.fixture
def mock_service():
    """Return an isolated MediSenseService backed by in-memory SQLite + MockTransport."""
    transport, calls = make_mock_handler()
    cache = SQLiteTTLCache(":memory:")
    http_client = httpx.AsyncClient(transport=transport)
    # Offline mocks: opt out of live NCBI pacing explicitly to keep the suite fast.
    client = CachedAPIClient(
        cache=cache, http_client=http_client, rate_limiter=HostRateLimiter()
    )
    service = MediSenseService(client=client)
    return service, calls, cache
