"""Integration tests for MediSenseService, hardened FastAPI endpoints, and MCP tools."""

import json
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from medisense.api import create_app
from medisense.cache import SQLiteTTLCache
from medisense.connectors.base import CachedAPIClient
from medisense.mcp_server import create_mcp_server
from medisense.service import MediSenseService

REPO_ROOT = Path(__file__).resolve().parents[1]


async def test_build_evidence_brief_end_to_end(mock_service) -> None:
    service, _, _ = mock_service
    brief = await service.build_evidence_brief(
        symptoms=["stomach pain"],
        medications=["Advil"],
        condition="Osteoarthritis",
    )
    assert brief.red_flag_screening.acuity == "ROUTINE"
    assert brief.drug_safety_reports[0].normalized.ingredient_name == "ibuprofen"
    assert "RxCUI:153010" in brief.verified_citation_registry
    assert "NCT05551234" in brief.verified_citation_registry
    assert "PMID:38001122" in brief.verified_citation_registry
    assert {s.source: s.status for s in brief.source_statuses} == {
        "rxnorm_openfda": "ok",
        "clinical_trials": "ok",
        "pubmed": "ok",
    }


async def test_partial_connector_failure_degrades_gracefully() -> None:
    """When PubMed fails/times out, OpenFDA and ClinicalTrials must still succeed."""

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/rxcui.json"):
            return httpx.Response(200, json={"idGroup": {"rxnormId": ["5640"]}})
        if path.endswith("/5640/properties.json"):
            return httpx.Response(
                200, json={"properties": {"rxcui": "5640", "name": "ibuprofen", "tty": "IN"}}
            )
        if path.endswith("/drug/label.json"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "openfda": {"generic_name": ["IBUPROFEN"]},
                            "warnings_and_cautions": ["GI bleeding risk."],
                        }
                    ]
                },
            )
        if path.endswith("/drug/event.json"):
            return httpx.Response(200, json={"results": [{"term": "NAUSEA", "count": 100}]})
        if path.endswith("/api/v2/studies"):
            return httpx.Response(
                200,
                json={
                    "studies": [
                        {
                            "protocolSection": {
                                "identificationModule": {
                                    "nctId": "NCT05551234",
                                    "briefTitle": "Trial OK",
                                },
                                "statusModule": {"overallStatus": "RECRUITING"},
                            }
                        }
                    ]
                },
            )
        if path.endswith("/esearch.fcgi"):
            return httpx.Response(500, json={"error": "ncbi down"})
        return httpx.Response(404, json={})

    cache = SQLiteTTLCache(":memory:")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as hc:
        svc = MediSenseService(CachedAPIClient(cache=cache, http_client=hc, max_retries=0))
        app = create_app(service=svc, enable_rate_limit=False)
        client = TestClient(app)
        resp = client.post(
            "/api/v1/evidence-brief",
            json={"medications": ["ibuprofen"], "condition": "osteoarthritis"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["drug_safety_reports"]) == 1
        assert body["clinical_trials"][0]["nct_id"] == "NCT05551234"
        assert body["pubmed_articles"] == []
        statuses = {s["source"]: s for s in body["source_statuses"]}
        assert statuses["rxnorm_openfda"]["status"] == "ok"
        assert statuses["clinical_trials"]["status"] == "ok"
        assert statuses["pubmed"]["status"] == "error"


def test_fastapi_routes_health_security_and_validation(
    mock_service, tmp_path, monkeypatch
) -> None:
    import medisense.api as api_mod

    service, _, _ = mock_service
    eval_file = tmp_path / "results.json"
    eval_file.write_text(
        json.dumps({"mode": "offline", "summary": {"total_cases": 31}}), encoding="utf-8"
    )

    app = create_app(service=service, eval_results_path=eval_file, enable_rate_limit=False)
    client = TestClient(app)

    hz = client.get("/healthz")
    assert hz.status_code == 200
    assert hz.headers["X-Content-Type-Options"] == "nosniff"
    assert hz.headers["Referrer-Policy"] == "no-referrer"
    assert hz.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in hz.headers["Content-Security-Policy"]
    assert "X-Request-ID" in hz.headers

    rz = client.get("/readyz")
    assert rz.status_code == 200
    assert rz.json()["eval_scorecard_present"] is True

    assert client.get("/api/v1/health").status_code == 200
    root_resp = client.get("/")
    assert root_resp.status_code == 200
    assert "no-cache" in root_resp.headers.get("Cache-Control", "")
    assert "MediSense" in root_resp.text

    if (REPO_ROOT / "web" / "dist" / "client" / "logo-mark.png").exists():
        logo_resp = client.get("/logo-mark.png")
        assert logo_resp.status_code == 200
        assert logo_resp.headers["content-type"].startswith("image/png")

    # Verify API-only JSON fallback explicitly even if web/dist/client is present locally.
    with monkeypatch.context() as ctx:
        ctx.setattr(api_mod, "WEB_CLIENT_DIST", tmp_path / "missing-web-dist")
        fallback_root = client.get("/")
        assert fallback_root.status_code == 200
        assert fallback_root.json()["service"] == "medisense-api"
        assert "MediSense" in fallback_root.json()["name"]
    assert client.get("/api/v1/evals").json()["summary"]["total_cases"] == 31

    # Bounds validation returns structured 422 JSON error (never raw stack trace)
    too_long = client.post(
        "/api/v1/evidence-brief",
        json={"condition": "x" * 250},
    )
    assert too_long.status_code == 422
    assert too_long.json()["error"]["code"] == "VALIDATION_ERROR"

    too_many = client.post(
        "/api/v1/evidence-brief",
        json={"medications": [f"drug{i}" for i in range(15)]},
    )
    assert too_many.status_code == 422
    assert too_many.json()["error"]["code"] == "VALIDATION_ERROR"

    rf_resp = client.post("/api/v1/red-flags", json={"symptoms": ["chest pain"]})
    assert rf_resp.status_code == 200
    assert rf_resp.json()["is_emergency"] is True

    brief_resp = client.post(
        "/api/v1/evidence-brief",
        json={"symptoms": ["nausea"], "medications": ["Advil"], "condition": "Osteoarthritis"},
    )
    assert brief_resp.status_code == 200
    payload = brief_resp.json()
    assert payload["clinical_trials"][0]["nct_id"] == "NCT05551234"

    ver_resp = client.post(
        "/api/v1/verify-citations",
        json={
            "text": "Citing PMID:99999999. Not medical advice.",
            "verified_registry": payload["verified_citation_registry"],
        },
    )
    assert ver_resp.status_code == 200
    assert ver_resp.json()["passed"] is False


def test_rate_limiter_enforces_429(mock_service) -> None:
    service, _, _ = mock_service
    app = create_app(service=service, enable_rate_limit=True, rate_limit_per_min=2)
    client = TestClient(app)

    for _ in range(2):
        r = client.post("/api/v1/evidence-brief", json={"condition": "asthma"})
        assert r.status_code == 200

    blocked = client.post("/api/v1/evidence-brief", json={"condition": "asthma"})
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"
    assert "Retry-After" in blocked.headers


def test_rate_limiter_ignores_spoofed_forwarding_headers(mock_service, monkeypatch) -> None:
    monkeypatch.delenv("MEDISENSE_TRUST_PROXY_HEADERS", raising=False)
    service, _, _ = mock_service
    app = create_app(service=service, enable_rate_limit=True, rate_limit_per_min=2)
    client = TestClient(app)

    statuses = []
    for i in range(4):
        r = client.post(
            "/api/v1/evidence-brief",
            json={"condition": "asthma"},
            headers={
                "X-Forwarded-For": f"203.0.113.{i}",
                "CF-Connecting-IP": f"198.51.100.{i}",
            },
        )
        statuses.append(r.status_code)
    assert statuses == [200, 200, 429, 429]


def test_rate_limiter_honors_proxy_headers_only_when_trusted(mock_service) -> None:
    service, _, _ = mock_service
    app = create_app(
        service=service,
        enable_rate_limit=True,
        rate_limit_per_min=1,
        trust_proxy_headers=True,
    )
    client = TestClient(app)

    first = client.post(
        "/api/v1/evidence-brief",
        json={"condition": "asthma"},
        headers={"X-Forwarded-For": "203.0.113.1"},
    )
    other = client.post(
        "/api/v1/evidence-brief",
        json={"condition": "asthma"},
        headers={"X-Forwarded-For": "203.0.113.2"},
    )
    repeat = client.post(
        "/api/v1/evidence-brief",
        json={"condition": "asthma"},
        headers={"X-Forwarded-For": "6.6.6.6, 203.0.113.1"},
    )
    assert (first.status_code, other.status_code, repeat.status_code) == (200, 200, 429)


def test_frontend_has_no_unsafe_innerhtml_sinks() -> None:
    src_dir = REPO_ROOT / "web" / "src"
    assert src_dir.exists()
    for path in src_dir.rglob("*.ts*"):
        text = path.read_text(encoding="utf-8")
        assert "innerHTML" not in text, f"Unsafe innerHTML sink in {path}"
        assert "dangerouslySetInnerHTML" not in text, f"Unsafe dangerouslySetInnerHTML in {path}"


def test_worker_does_not_persist_user_queries_in_d1() -> None:
    worker_text = (REPO_ROOT / "web" / "worker" / "index.ts").read_text(encoding="utf-8")
    assert "evidence_briefs" not in worker_text
    migration_init = (REPO_ROOT / "web" / "migrations" / "0001_init.sql").read_text(
        encoding="utf-8"
    )
    assert "evidence_briefs" not in migration_init


async def test_mcp_server_tools(mock_service) -> None:
    service, _, _ = mock_service
    mcp = create_mcp_server(service=service)

    tools = await mcp.list_tools()
    names = {t.name for t in tools}
    assert {
        "screen_red_flags",
        "normalize_medication",
        "lookup_drug_safety",
        "find_clinical_trials",
        "search_pubmed_evidence",
        "verify_citations",
        "build_evidence_brief",
    }.issubset(names)

    res = await mcp.call_tool("screen_red_flags", {"symptoms": ["facial droop"]})
    assert "RF-NEURO-03" in str(res)

    brief_res = await mcp.call_tool(
        "build_evidence_brief",
        {"symptoms": ["nausea"], "medications": ["Advil"], "condition": "Osteoarthritis"},
    )
    assert "NCT05551234" in str(brief_res)


def test_rate_limiter_covers_citation_audit(mock_service) -> None:
    service, _, _ = mock_service
    app = create_app(service=service, enable_rate_limit=True, rate_limit_per_min=1)
    with TestClient(app) as client:
        body = {"text": "No identifiers here."}
        assert client.post("/api/v1/audit-citations", json=body).status_code == 200
        assert client.post("/api/v1/audit-citations", json=body).status_code == 429
