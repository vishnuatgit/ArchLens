"""The rate limiter's client identity must not be forgeable through X-Forwarded-For."""

import pytest
from starlette.requests import Request

from app.config import Settings, settings
from app.dependencies import get_client_ip
from app.services.rate_limiter import SlidingWindowRateLimiter

PEER = "192.0.2.50"


def make_request(forwarded_for: str | list[str] | None, peer: str | None = PEER) -> Request:
    values = [forwarded_for] if isinstance(forwarded_for, str) else forwarded_for or []
    headers = [(b"x-forwarded-for", value.encode()) for value in values]
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": headers,
            "client": (peer, 1234) if peer else None,
        }
    )


@pytest.fixture
def proxies(monkeypatch):
    def set_count(count: int) -> None:
        monkeypatch.setattr(settings, "TRUSTED_PROXIES", count)

    return set_count


def test_default_trusts_one_proxy():
    assert Settings(_env_file=None).TRUSTED_PROXIES == 1


def test_trusted_proxies_comes_from_the_archlens_env_var(monkeypatch):
    monkeypatch.setenv("ARCHLENS_TRUSTED_PROXIES", "2")
    assert Settings(_env_file=None).TRUSTED_PROXIES == 2


def test_one_proxy_uses_the_last_hop(proxies):
    proxies(1)
    assert get_client_ip(make_request("198.51.100.9, 203.0.113.7")) == "203.0.113.7"


def test_forged_leading_entries_cannot_mint_a_fresh_bucket(proxies):
    """Every request has a different forged first entry but the same real caller."""
    proxies(1)
    limiter = SlidingWindowRateLimiter(max_events=2, window_seconds=600)
    results = [
        limiter.hit(get_client_ip(make_request(f"198.51.100.{n}, 203.0.113.7"))) for n in range(5)
    ]
    assert results[:2] == [None, None]
    assert all(r is not None for r in results[2:])


def test_repeated_header_lines_are_read_as_one_list(proxies):
    """A forged first header line must not hide the entry the proxy appended last."""
    proxies(1)
    assert get_client_ip(make_request(["198.51.100.9", "203.0.113.7"])) == "203.0.113.7"


def test_two_proxies_use_the_second_from_the_right(proxies):
    proxies(2)
    assert get_client_ip(make_request("1.1.1.1, 203.0.113.7, 10.0.0.1")) == "203.0.113.7"


def test_zero_proxies_ignores_the_header(proxies):
    proxies(0)
    assert get_client_ip(make_request("203.0.113.7")) == PEER


def test_too_few_entries_fall_back_to_the_socket_peer(proxies):
    proxies(2)
    assert get_client_ip(make_request("203.0.113.7")) == PEER


def test_missing_header_falls_back_to_the_socket_peer(proxies):
    proxies(1)
    assert get_client_ip(make_request(None)) == PEER


@pytest.mark.parametrize("junk", ["", "not-an-ip", "<script>", "1" * 500])
def test_non_ip_entry_falls_back_to_the_socket_peer(proxies, junk):
    proxies(1)
    assert get_client_ip(make_request(f"203.0.113.7, {junk}")) == PEER


def test_no_peer_and_no_header_is_unknown(proxies):
    proxies(0)
    assert get_client_ip(make_request(None, peer=None)) == "unknown"
