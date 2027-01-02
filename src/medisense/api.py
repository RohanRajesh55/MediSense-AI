"""FastAPI REST API backend for MediSense (production-hardened & Render-ready)."""

from __future__ import annotations

import json
import os
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from medisense import __version__
from medisense.rate_limit import (
    SlidingWindowRateLimiter,
    parse_proxy_trust,
    resolve_client_key,
)
from medisense.safety.citation_verifier import verify_citations
from medisense.safety.red_flags import screen_red_flags
from medisense.schemas import (
    CitationCheckResult,
    EvidenceBrief,
    RedFlagResult,
)
from medisense.service import MediSenseService

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_CLIENT_DIST = REPO_ROOT / "web" / "dist" / "client"
DEFAULT_EVAL_RESULTS = REPO_ROOT / "evals" / "results.json"

CSP_POLICY = (
    "default-src 'self'; "
    "img-src 'self' data:; "
    "style-src 'self'; "
    "script-src 'self'; "
    "connect-src 'self'; "
    "base-uri 'none'; "
    "frame-ancestors 'none'"
)

_RATE_LIMITED_PATHS = {
    "/api/v1/evidence-brief",
    "/api/v1/drug-safety",
    "/api/v1/trials",
    "/api/v1/pubmed",
    "/api/v1/audit-citations",
}

ShortText = Annotated[str, Field(max_length=120)]


class RedFlagRequest(BaseModel):
    symptoms: list[ShortText] = Field(default_factory=list, max_length=25)
    context_text: str = Field(default="", max_length=2000)


class DrugSafetyRequest(BaseModel):
    medication: str = Field(min_length=1, max_length=120)
    symptoms: list[ShortText] = Field(default_factory=list, max_length=25)


class TrialsRequest(BaseModel):
    condition: str | None = Field(default=None, max_length=200)
    intervention: str | None = Field(default=None, max_length=120)
    recruiting_only: bool = True
    limit: int = Field(default=5, ge=1, le=20)


class PubMedRequest(BaseModel):
    query: str = Field(min_length=1, max_length=300)
    limit: int = Field(default=5, ge=1, le=15)


class EvidenceBriefRequest(BaseModel):
    symptoms: list[ShortText] = Field(default_factory=list, max_length=25)
    medications: list[ShortText] = Field(default_factory=list, max_length=10)
    condition: str | None = Field(default=None, max_length=200)
    context_text: str = Field(default="", max_length=2000)
    max_trials: int = Field(default=4, ge=1, le=10)
    max_pubmed: int = Field(default=4, ge=1, le=10)


class CitationVerifyRequest(BaseModel):
    text: str = Field(max_length=25000)
    verified_registry: list[ShortText] = Field(default_factory=list, max_length=200)
    require_disclaimer: bool = True


class CitationAuditRequest(BaseModel):
    text: str = Field(min_length=1, max_length=60000)


def _error_payload(code: str, message: str, details: Any = None) -> dict[str, Any]:
    body: dict[str, Any] = {"error": {"code": code, "message": message}}
    if details is not None:
        body["error"]["details"] = details
    return body


def create_app(
    service: MediSenseService | None = None,
    eval_results_path: Path | None = None,
    *,
    enable_rate_limit: bool | None = None,
    rate_limit_per_min: int | None = None,
    trust_proxy_headers: bool | str | None = None,
) -> FastAPI:
    """Create the FastAPI application with injectable service for testing.

    ``trust_proxy_headers`` (or ``MEDISENSE_TRUST_PROXY_HEADERS``) controls whether
    ``X-Forwarded-For`` / ``CF-Connecting-IP`` are used to identify clients for rate limiting.
    It defaults to off so direct callers cannot rotate those headers to dodge the limit.
    """
    owns_service = service is None
    svc = service or MediSenseService()
    results_file = eval_results_path or DEFAULT_EVAL_RESULTS

    if enable_rate_limit is None:
        disabled_env = os.environ.get("MEDISENSE_DISABLE_RATE_LIMIT", "").lower() in {
            "1",
            "true",
            "yes",
        }
        rate_limit_enabled = not disabled_env
    else:
        rate_limit_enabled = enable_rate_limit

    rpm = rate_limit_per_min or int(os.environ.get("MEDISENSE_RATE_LIMIT_PER_MIN", "30"))
    limiter = SlidingWindowRateLimiter(max_requests=rpm, window_seconds=60)
    proxy_mode = parse_proxy_trust(
        trust_proxy_headers
        if trust_proxy_headers is not None
        else os.environ.get("MEDISENSE_TRUST_PROXY_HEADERS")
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            cache = getattr(svc.client, "cache", None)
            if cache is not None and hasattr(cache, "purge_expired"):
                cache.purge_expired()
        except Exception:  # cache hygiene must never block startup
            pass
        try:
            yield
        finally:
            if owns_service:
                await svc.close()

    app = FastAPI(
        title="MediSense Clinical & Medication Evidence API",
        version=__version__,
        description=(
            "Evidence-grounded medication safety, clinical trial, PubMed lookup, "
            "and deterministic red-flag triage API."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(GZipMiddleware, minimum_size=500)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def security_rate_limit_and_request_id(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        if (
            rate_limit_enabled
            and request.method == "POST"
            and request.url.path in _RATE_LIMITED_PATHS
        ):
            client_ip = resolve_client_key(
                request.headers,
                request.client.host if request.client else None,
                proxy_mode,
            )
            allowed, retry_after = limiter.allow(client_ip)
            if not allowed:
                resp = JSONResponse(
                    status_code=429,
                    content=_error_payload(
                        "RATE_LIMITED",
                        "Too many live-query requests. Please retry shortly.",
                    ),
                )
                resp.headers["Retry-After"] = str(retry_after)
                resp.headers["X-Request-ID"] = request_id
                resp.headers["X-Content-Type-Options"] = "nosniff"
                resp.headers["Referrer-Policy"] = "no-referrer"
                resp.headers["X-Frame-Options"] = "DENY"
                resp.headers["Content-Security-Policy"] = CSP_POLICY
                return resp

        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = CSP_POLICY

        if request.url.path.startswith("/assets/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        elif request.url.path in {"/logo-mark.png", "/medisense-logo.png"}:
            response.headers["Cache-Control"] = "public, max-age=86400"
        elif request.url.path == "/":
            response.headers["Cache-Control"] = "no-cache"

        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content=_error_payload(
                "VALIDATION_ERROR",
                "Invalid request parameters.",
                details=exc.errors(),
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(_request: Request, exc: StarletteHTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload("HTTP_ERROR", str(exc.detail)),
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(_request: Request, _exc: Exception):
        return JSONResponse(
            status_code=500,
            content=_error_payload("INTERNAL_ERROR", "An unexpected server error occurred."),
        )

    assets_dir = WEB_CLIENT_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="web-assets")

    @app.get("/logo-mark.png", include_in_schema=False, response_model=None)
    async def logo_mark() -> FileResponse | JSONResponse:
        path = WEB_CLIENT_DIST / "logo-mark.png"
        if path.exists():
            return FileResponse(path, media_type="image/png")
        raise HTTPException(status_code=404, detail="Logo not found")

    @app.get("/medisense-logo.png", include_in_schema=False, response_model=None)
    async def full_logo() -> FileResponse | JSONResponse:
        path = WEB_CLIENT_DIST / "medisense-logo.png"
        if path.exists():
            return FileResponse(path, media_type="image/png")
        raise HTTPException(status_code=404, detail="Logo not found")

    @app.get("/robots.txt", include_in_schema=False, response_model=None)
    async def robots_txt() -> FileResponse:
        path = WEB_CLIENT_DIST / "robots.txt"
        if path.exists():
            return FileResponse(path, media_type="text/plain")
        raise HTTPException(status_code=404, detail="Not found")

    @app.get("/sitemap.xml", include_in_schema=False, response_model=None)
    async def sitemap_xml() -> FileResponse:
        path = WEB_CLIENT_DIST / "sitemap.xml"
        if path.exists():
            return FileResponse(path, media_type="application/xml")
        raise HTTPException(status_code=404, detail="Not found")

    @app.get("/site.webmanifest", include_in_schema=False, response_model=None)
    async def site_manifest() -> FileResponse:
        path = WEB_CLIENT_DIST / "site.webmanifest"
        if path.exists():
            return FileResponse(path, media_type="application/manifest+json")
        raise HTTPException(status_code=404, detail="Not found")

    @app.get("/", include_in_schema=False, response_model=None)
    async def index() -> HTMLResponse | JSONResponse:
        index_html = WEB_CLIENT_DIST / "index.html"
        if index_html.exists():
            return HTMLResponse(index_html.read_text(encoding="utf-8"))
        return JSONResponse(
            {
                "name": "MediSense Clinical & Medication Evidence API",
                "service": "medisense-api",
                "version": __version__,
                "docs": "/docs",
                "healthz": "/healthz",
                "readyz": "/readyz",
            }
        )

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/readyz", response_model=None)
    async def readyz() -> JSONResponse:
        try:
            cache_stats = svc.client.cache.stats()
            eval_ready = results_file.exists()
            return JSONResponse(
                status_code=200,
                content={
                    "status": "ready",
                    "version": __version__,
                    "cache": cache_stats,
                    "eval_scorecard_present": eval_ready,
                },
            )
        except Exception:
            return JSONResponse(
                status_code=503,
                content=_error_payload("NOT_READY", "Local store is unavailable."),
            )

    @app.get("/health")
    @app.get("/api/v1/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "cache": svc.client.cache.stats(),
        }

    @app.post("/api/v1/red-flags", response_model=RedFlagResult)
    async def check_red_flags(req: RedFlagRequest) -> RedFlagResult:
        return screen_red_flags(req.symptoms, context_text=req.context_text)

    @app.post("/api/v1/drug-safety")
    async def drug_safety(req: DrugSafetyRequest) -> dict[str, Any]:
        report, traces = await svc.lookup_single_drug_safety(req.medication, symptoms=req.symptoms)
        return {
            "report": report.model_dump(),
            "tool_trace": [t.model_dump() for t in traces],
        }

    @app.post("/api/v1/trials")
    async def trials(req: TrialsRequest) -> dict[str, Any]:
        studies, trace = await svc.trials.search_trials(
            condition=req.condition,
            intervention=req.intervention,
            recruiting_only=req.recruiting_only,
            limit=req.limit,
        )
        return {
            "trials": [s.model_dump() for s in studies],
            "tool_trace": [trace.model_dump()],
        }

    @app.post("/api/v1/pubmed")
    async def pubmed(req: PubMedRequest) -> dict[str, Any]:
        articles, traces = await svc.pubmed.search_articles(req.query, limit=req.limit)
        return {
            "articles": [a.model_dump() for a in articles],
            "tool_trace": [t.model_dump() for t in traces],
        }

    @app.post("/api/v1/evidence-brief", response_model=EvidenceBrief)
    async def evidence_brief(req: EvidenceBriefRequest) -> EvidenceBrief:
        return await svc.build_evidence_brief(
            symptoms=req.symptoms,
            medications=req.medications,
            condition=req.condition,
            context_text=req.context_text,
            max_trials=req.max_trials,
            max_pubmed=req.max_pubmed,
        )

    @app.post("/api/v1/verify-citations", response_model=CitationCheckResult)
    async def verify_citations_endpoint(req: CitationVerifyRequest) -> CitationCheckResult:
        return verify_citations(
            req.text,
            req.verified_registry,
            require_disclaimer=req.require_disclaimer,
        )

    @app.post("/api/v1/audit-citations")
    async def audit_citations_endpoint(req: CitationAuditRequest) -> dict[str, Any]:
        audit, traces = await svc.audit_citations(req.text)
        return {**audit.model_dump(), "tool_trace": [t.model_dump() for t in traces]}

    @app.get("/api/v1/evals")
    async def eval_scorecard() -> dict[str, Any]:
        if results_file.exists():
            return json.loads(results_file.read_text(encoding="utf-8"))
        return {"available": False, "detail": "Run evals/run_evals.py to generate scorecard."}

    return app


app = create_app()


def main() -> None:
    """Entry point for ``medisense-api`` development server."""
    uvicorn.run("medisense.api:app", host="127.0.0.1", port=8000, reload=False)


if __name__ == "__main__":
    main()
