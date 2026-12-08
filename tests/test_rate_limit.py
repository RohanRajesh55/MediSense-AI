"""Tests for the proxy-aware, memory-bounded sliding-window rate limiter."""

from medisense.rate_limit import SlidingWindowRateLimiter, parse_proxy_trust, resolve_client_key


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_forwarding_headers_ignored_by_default() -> None:
    headers = {"x-forwarded-for": "203.0.113.7", "cf-connecting-ip": "198.51.100.9"}
    assert resolve_client_key(headers, "10.0.0.5") == "10.0.0.5"
    assert resolve_client_key(headers, "10.0.0.5", parse_proxy_trust(None)) == "10.0.0.5"
    assert resolve_client_key(headers, "10.0.0.5", parse_proxy_trust("0")) == "10.0.0.5"


def test_trusted_xff_uses_rightmost_hop_and_ignores_cf_header() -> None:
    mode = parse_proxy_trust("1")
    assert mode == "xff"
    headers = {
        "x-forwarded-for": "6.6.6.6, 203.0.113.7",
        "cf-connecting-ip": "198.51.100.9",
    }
    # The caller-supplied left entry and the unverified CF header are both ignored.
    assert resolve_client_key(headers, "10.0.0.5", mode) == "203.0.113.7"
    assert resolve_client_key({}, "10.0.0.5", mode) == "10.0.0.5"


def test_cloudflare_mode_prefers_cf_connecting_ip() -> None:
    mode = parse_proxy_trust("cloudflare")
    headers = {"x-forwarded-for": "6.6.6.6, 203.0.113.7", "cf-connecting-ip": "198.51.100.9"}
    assert resolve_client_key(headers, "10.0.0.5", mode) == "198.51.100.9"
    assert parse_proxy_trust(True) == "xff"
    assert parse_proxy_trust(False) == "off"


def test_limiter_blocks_after_limit_and_recovers() -> None:
    clock = FakeClock()
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60, clock=clock)
    assert limiter.allow("a") == (True, 0)
    assert limiter.allow("a") == (True, 0)
    allowed, retry = limiter.allow("a")
    assert allowed is False and retry >= 1
    clock.now += 61
    assert limiter.allow("a") == (True, 0)


def test_expired_keys_are_evicted() -> None:
    clock = FakeClock()
    limiter = SlidingWindowRateLimiter(max_requests=5, window_seconds=60, clock=clock)
    for i in range(500):
        limiter.allow(f"203.0.113.{i}")
    assert len(limiter) == 500
    clock.now += 61
    limiter.allow("fresh-client")
    # The periodic sweep drops every idle bucket; only the new client remains.
    assert len(limiter) == 1


def test_max_keys_bounds_memory_under_rotation() -> None:
    clock = FakeClock()
    limiter = SlidingWindowRateLimiter(max_requests=5, window_seconds=60, max_keys=50, clock=clock)
    for i in range(1000):
        clock.now += 0.01
        assert limiter.allow(f"rotating-{i}")[0] is True
        assert len(limiter) <= 50
    # The most recent client is still tracked and still counted.
    for _ in range(4):
        limiter.allow("rotating-999")
    assert limiter.allow("rotating-999")[0] is False
