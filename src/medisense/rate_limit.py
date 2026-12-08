"""In-memory sliding-window rate limiting and proxy-aware client key resolution."""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable, Mapping
from typing import Literal

ProxyTrustMode = Literal["off", "xff", "cloudflare"]

_TRUTHY = {"1", "true", "yes", "on"}


def parse_proxy_trust(value: bool | str | None) -> ProxyTrustMode:
    """Map a ``trust_proxy_headers`` argument or env value to a trust mode.

    * ``False`` / unset / ``"0"`` -> ``"off"``: forwarding headers are ignored and the TCP
      peer address is used, so callers cannot spoof their rate-limit bucket.
    * ``True`` / ``"1"`` -> ``"xff"``: use the right-most ``X-Forwarded-For`` entry, i.e. the
      address appended by the trusted reverse proxy (e.g. Render, nginx).
    * ``"cloudflare"`` -> also honor ``CF-Connecting-IP``. Enable only when every request is
      guaranteed to arrive through Cloudflare, which overwrites that header.
    """
    if value is None or value is False:
        return "off"
    if value is True:
        return "xff"
    norm = str(value).strip().lower()
    if norm in {"cloudflare", "cf"}:
        return "cloudflare"
    if norm in _TRUTHY or norm == "xff":
        return "xff"
    return "off"


def resolve_client_key(
    headers: Mapping[str, str],
    peer_host: str | None,
    mode: ProxyTrustMode = "off",
) -> str:
    """Return the identity used for rate limiting a request.

    Forwarding headers are client-controlled unless a trusted proxy rewrites them, so they
    are only consulted when *mode* explicitly opts in.
    """
    if mode == "cloudflare":
        cf_ip = (headers.get("cf-connecting-ip") or "").strip()
        if cf_ip:
            return cf_ip
    if mode in {"xff", "cloudflare"}:
        forwarded = [p.strip() for p in (headers.get("x-forwarded-for") or "").split(",")]
        forwarded = [p for p in forwarded if p]
        if forwarded:
            # The right-most hop is the one appended by our own trusted proxy; anything to
            # its left was supplied by the caller and may be forged.
            return forwarded[-1]
    return peer_host or "unknown"


class SlidingWindowRateLimiter:
    """Per-key sliding-window rate limiter with bounded memory.

    Empty buckets are dropped as soon as they expire, all buckets are swept at most once per
    window, and ``max_keys`` caps the number of tracked clients (evicting the least recently
    active key) so rotating or spoofed identities cannot grow memory without limit.
    """

    def __init__(
        self,
        max_requests: int = 30,
        window_seconds: int = 60,
        *,
        max_keys: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_requests = max(1, max_requests)
        self.window_seconds = max(1, window_seconds)
        self.max_keys = max(1, max_keys)
        self._clock = clock
        self._buckets: dict[str, deque[float]] = {}
        self._last_sweep = clock()

    def __len__(self) -> int:
        return len(self._buckets)

    def _prune(self, bucket: deque[float], cutoff: float) -> None:
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

    def sweep(self, now: float | None = None) -> int:
        """Drop every key whose requests have all left the window; return removed count."""
        now = self._clock() if now is None else now
        cutoff = now - self.window_seconds
        stale = []
        for key, bucket in self._buckets.items():
            self._prune(bucket, cutoff)
            if not bucket:
                stale.append(key)
        for key in stale:
            del self._buckets[key]
        self._last_sweep = now
        return len(stale)

    def allow(self, client_key: str) -> tuple[bool, int]:
        now = self._clock()
        cutoff = now - self.window_seconds
        if now - self._last_sweep >= self.window_seconds:
            self.sweep(now)

        bucket = self._buckets.get(client_key)
        if bucket is not None:
            self._prune(bucket, cutoff)
        if bucket is None or not bucket:
            if bucket is not None:
                del self._buckets[client_key]
            if len(self._buckets) >= self.max_keys:
                self.sweep(now)
            while len(self._buckets) >= self.max_keys:
                # Evict the least recently active client.
                oldest = min(self._buckets, key=lambda k: self._buckets[k][-1])
                del self._buckets[oldest]
            bucket = deque()
            self._buckets[client_key] = bucket

        if len(bucket) >= self.max_requests:
            retry_after = max(1, int(self.window_seconds - (now - bucket[0])) + 1)
            return False, retry_after
        bucket.append(now)
        return True, 0
