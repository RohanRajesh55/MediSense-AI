"""Shared async HTTP client with rate limiting, retries, and SQLite TTL caching."""

import asyncio
import os
import time
from typing import Any
from urllib.parse import urlencode, urlparse

import httpx

from medisense.cache import SQLiteTTLCache, make_cache_key
from medisense.schemas import ToolTraceEntry

DEFAULT_USER_AGENT = "MediSense-AI/2.0 (+https://github.com/RohanRajesh55/MediSense-AI)"

NCBI_HOST = "eutils.ncbi.nlm.nih.gov"
# NCBI E-utilities allow 3 req/s without an API key and 10 req/s with one; keep a margin.
NCBI_INTERVAL_NO_KEY = 0.34
NCBI_INTERVAL_WITH_KEY = 0.11
# Query parameters that must never appear in cache keys or tool traces.
SECRET_PARAMS = frozenset({"api_key"})
MAX_RETRY_AFTER_SECONDS = 5.0


def default_host_intervals(api_key: str | None = None) -> dict[str, float]:
    """Per-host minimum spacing used for live calls (NCBI depends on API key presence)."""
    key = api_key if api_key is not None else os.environ.get("PUBMED_API_KEY")
    return {NCBI_HOST: NCBI_INTERVAL_WITH_KEY if key else NCBI_INTERVAL_NO_KEY}


def _retry_delay(resp: httpx.Response | None, attempt: int) -> float:
    """Back-off delay, honoring a numeric ``Retry-After`` header (capped)."""
    if resp is not None:
        header = resp.headers.get("Retry-After", "").strip()
        if header:
            try:
                return max(0.0, min(float(header), MAX_RETRY_AFTER_SECONDS))
            except ValueError:
                pass
    return 0.25 * (attempt + 1)


class HostRateLimiter:
    """Async minimum-interval rate limiter keyed by URL hostname."""

    def __init__(self, host_intervals: dict[str, float] | None = None) -> None:
        self._intervals = host_intervals or {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._last_call: dict[str, float] = {}

    async def wait(self, url: str) -> None:
        host = urlparse(url).netloc.lower()
        min_interval = self._intervals.get(host, 0.0)
        if min_interval <= 0:
            return
        lock = self._locks.setdefault(host, asyncio.Lock())
        async with lock:
            now = time.monotonic()
            prev = self._last_call.get(host, 0.0)
            delay = min_interval - (now - prev)
            if delay > 0:
                await asyncio.sleep(delay)
            self._last_call[host] = time.monotonic()


class CachedAPIClient:
    """Async JSON HTTP client with deterministic caching, rate limits, and trace logging."""

    def __init__(
        self,
        cache: SQLiteTTLCache | None = None,
        http_client: httpx.AsyncClient | None = None,
        timeout_seconds: float = 12.0,
        max_retries: int = 2,
        rate_limiter: HostRateLimiter | None = None,
    ) -> None:
        self.cache = cache if cache is not None else SQLiteTTLCache()
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(
            timeout=timeout_seconds,
            headers={"User-Agent": DEFAULT_USER_AGENT, "Accept": "application/json"},
            follow_redirects=True,
        )
        self._max_retries = max_retries
        # Always pace NCBI E-utilities (3 req/s, or 10 req/s with PUBMED_API_KEY), including
        # when a custom http_client is injected. Pass ``rate_limiter=HostRateLimiter()`` to
        # opt out explicitly (e.g. for offline mocked tests).
        self._rate_limiter = rate_limiter or HostRateLimiter(
            host_intervals=default_host_intervals()
        )

    async def close(self) -> None:
        """Close the HTTP client if owned by this instance."""
        if self._owns_client:
            await self._client.aclose()

    async def _get_cached(
        self,
        namespace: str,
        url: str,
        params: dict[str, Any] | None = None,
        *,
        ttl_seconds: int = 86400,
        tool_name: str = "",
        treat_404_as_empty: bool = True,
        as_text: bool = False,
    ) -> tuple[Any | None, ToolTraceEntry]:
        """Fetch JSON or XML/text with SQLite TTL caching, retry on errors, and trace."""
        clean_params = {k: v for k, v in (params or {}).items() if v is not None and v != ""}
        public_params = {k: v for k, v in clean_params.items() if k not in SECRET_PARAMS}
        cache_key = make_cache_key(namespace, {"url": url, "params": public_params})
        full_endpoint = f"{url}?{urlencode(public_params)}" if public_params else url
        label = tool_name or namespace

        start = time.perf_counter()
        cached = self.cache.get(cache_key)
        if cached is not None:
            elapsed = round((time.perf_counter() - start) * 1000, 2)
            status = "empty" if cached == {"__empty__": True} else "ok"
            if status == "empty":
                data = None
            elif as_text and isinstance(cached, dict) and "__text__" in cached:
                data = cached["__text__"]
            else:
                data = cached
            return data, ToolTraceEntry(
                tool=label,
                endpoint=full_endpoint,
                cache_hit=True,
                latency_ms=elapsed,
                status=status,
            )

        last_err: str | None = None
        for attempt in range(self._max_retries + 1):
            try:
                await self._rate_limiter.wait(url)
                headers = {"Accept": "application/xml, text/plain, */*"} if as_text else None
                resp = await self._client.get(url, params=clean_params, headers=headers)
                elapsed = round((time.perf_counter() - start) * 1000, 2)

                if resp.status_code == 200:
                    data = resp.text if as_text else resp.json()
                    store_val = {"__text__": data} if as_text else data
                    self.cache.set(cache_key, namespace, store_val, ttl_seconds=ttl_seconds)
                    return data, ToolTraceEntry(
                        tool=label,
                        endpoint=full_endpoint,
                        cache_hit=False,
                        latency_ms=elapsed,
                        status="ok",
                    )

                if resp.status_code == 404 and treat_404_as_empty:
                    self.cache.set(cache_key, namespace, {"__empty__": True}, ttl_seconds=3600)
                    return None, ToolTraceEntry(
                        tool=label,
                        endpoint=full_endpoint,
                        cache_hit=False,
                        latency_ms=elapsed,
                        status="empty",
                        detail="No matching records (HTTP 404)",
                    )

                if resp.status_code in (429, 500, 502, 503, 504) and attempt < self._max_retries:
                    await asyncio.sleep(_retry_delay(resp, attempt))
                    continue

                return None, ToolTraceEntry(
                    tool=label,
                    endpoint=full_endpoint,
                    cache_hit=False,
                    latency_ms=elapsed,
                    status="error",
                    detail=f"HTTP {resp.status_code}",
                )
            except (httpx.HTTPError, ValueError) as exc:
                last_err = str(exc)
                if attempt < self._max_retries:
                    await asyncio.sleep(_retry_delay(None, attempt))
                    continue

        elapsed = round((time.perf_counter() - start) * 1000, 2)
        return None, ToolTraceEntry(
            tool=label,
            endpoint=full_endpoint,
            cache_hit=False,
            latency_ms=elapsed,
            status="error",
            detail=last_err or "Request failed",
        )

    async def get_json(
        self,
        namespace: str,
        url: str,
        params: dict[str, Any] | None = None,
        *,
        ttl_seconds: int = 86400,
        tool_name: str = "",
        treat_404_as_empty: bool = True,
    ) -> tuple[Any | None, ToolTraceEntry]:
        """Fetch JSON with SQLite TTL caching, retry on transient errors, and latency trace."""
        return await self._get_cached(
            namespace,
            url,
            params,
            ttl_seconds=ttl_seconds,
            tool_name=tool_name,
            treat_404_as_empty=treat_404_as_empty,
            as_text=False,
        )

    async def get_text(
        self,
        namespace: str,
        url: str,
        params: dict[str, Any] | None = None,
        *,
        ttl_seconds: int = 86400,
        tool_name: str = "",
        treat_404_as_empty: bool = True,
    ) -> tuple[str | None, ToolTraceEntry]:
        """Fetch plain text or XML using shared pacing, retries, and SQLite TTL cache."""
        data, trace = await self._get_cached(
            namespace,
            url,
            params,
            ttl_seconds=ttl_seconds,
            tool_name=tool_name,
            treat_404_as_empty=treat_404_as_empty,
            as_text=True,
        )
        return (str(data) if data is not None else None), trace
