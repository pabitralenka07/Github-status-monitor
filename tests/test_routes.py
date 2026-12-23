"""Integration tests for Flask routes, caching, error handling, and security headers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import requests
import responses

from app import create_app
from app.config import SECURITY_HEADERS, UPSTREAM_STATUS_URL
from app.status_client import (
    ComponentStatus,
    IncidentSummary,
    OverallStatus,
    StatusReport,
    StatusTimeoutError,
    StatusUpstreamError,
)

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "summary_sample.json"


class FakeClock:
    """Deterministic clock for testing TTL cache without sleeping."""

    def __init__(self, initial: float = 100.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _sample_report(fetched_at: str = "2026-12-15T15:00:00Z") -> StatusReport:
    return StatusReport(
        fetched_at=fetched_at,
        upstream_updated_at="2026-12-15T14:33:07.499Z",
        overall=OverallStatus(indicator="none", description="All Systems Operational"),
        components=(
            ComponentStatus(
                id="8l4ygp009s5s",
                name="Git Operations",
                status="operational",
                label="Operational",
                severity=0,
                updated_at="2026-11-25T16:25:34.166Z",
                description="Performance of git clones, pulls, pushes, and associated operations",
            ),
        ),
        incidents=(
            IncidentSummary(
                name="Test incident",
                impact="minor",
                status="monitoring",
                url="https://stspg.io/example",
            ),
        ),
    )


def _assert_security_headers(headers: Any) -> None:
    for name, expected in SECURITY_HEADERS.items():
        assert headers.get(name) == expected


def test_index_returns_200_and_security_headers() -> None:
    """GET / serves the HTML shell without inline styles or event handlers."""
    app = create_app()
    client = app.test_client()

    response = client.get("/")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "GitHub Status" in html
    assert 'id="refresh-btn"' in html
    assert "style=" not in html
    assert "onclick=" not in html
    _assert_security_headers(response.headers)


@responses.activate
def test_api_status_success_shape_from_mocked_upstream() -> None:
    """GET /api/status returns the normalized API contract using mocked upstream JSON."""
    sample = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    responses.add(responses.GET, UPSTREAM_STATUS_URL, json=sample, status=200)

    app = create_app()
    client = app.test_client()
    response = client.get("/api/status")
    data = response.get_json()

    assert response.status_code == 200
    _assert_security_headers(response.headers)
    assert set(data.keys()) == {
        "fetched_at",
        "upstream_updated_at",
        "overall",
        "components",
        "incidents",
        "cached",
        "cache_age_seconds",
    }
    assert data["cached"] is False
    assert data["cache_age_seconds"] == 0.0
    assert data["overall"]["indicator"] == "none"
    assert len(data["components"]) == len(sample["components"])
    assert data["components"][0]["severity"] == 0


def test_api_status_cache_hit_and_expiry() -> None:
    """Repeated requests within TTL return cached data; requests past TTL re-fetch."""
    clock = FakeClock(initial=1000.0)
    calls = 0

    def fake_fetcher() -> StatusReport:
        nonlocal calls
        calls += 1
        return _sample_report(fetched_at=f"2026-12-15T15:00:0{calls}Z")

    app = create_app({"CACHE_TTL_SECONDS": 30.0}, clock=clock, fetcher=fake_fetcher)
    client = app.test_client()

    first = client.get("/api/status")
    assert first.status_code == 200
    assert first.get_json()["cached"] is False
    assert first.get_json()["cache_age_seconds"] == 0.0
    assert calls == 1

    clock.advance(12.5)
    second = client.get("/api/status")
    assert second.status_code == 200
    second_data = second.get_json()
    assert second_data["cached"] is True
    assert second_data["cache_age_seconds"] == 12.5
    assert second_data["fetched_at"] == "2026-12-15T15:00:01Z"
    assert calls == 1

    clock.advance(18.0)  # Total elapsed: 30.5s >= 30.0s TTL
    third = client.get("/api/status")
    assert third.status_code == 200
    third_data = third.get_json()
    assert third_data["cached"] is False
    assert third_data["cache_age_seconds"] == 0.0
    assert third_data["fetched_at"] == "2026-12-15T15:00:02Z"
    assert calls == 2


def test_api_status_maps_timeout_to_504() -> None:
    """Upstream timeouts return HTTP 504 with safe JSON error payload."""

    def failing_fetcher() -> StatusReport:
        raise StatusTimeoutError("read timed out")

    app = create_app(fetcher=failing_fetcher)
    client = app.test_client()

    response = client.get("/api/status")
    data = response.get_json()

    assert response.status_code == 504
    _assert_security_headers(response.headers)
    assert set(data.keys()) == {"error", "detail"}
    assert data["error"] == "Upstream timeout"
    assert "Traceback" not in response.get_data(as_text=True)


def test_api_status_maps_upstream_error_to_502() -> None:
    """Upstream HTTP/JSON/network failures return HTTP 502 with safe JSON error payload."""

    def failing_fetcher() -> StatusReport:
        raise StatusUpstreamError("bad gateway")

    app = create_app(fetcher=failing_fetcher)
    client = app.test_client()

    response = client.get("/api/status")
    data = response.get_json()

    assert response.status_code == 502
    _assert_security_headers(response.headers)
    assert set(data.keys()) == {"error", "detail"}
    assert data["error"] == "Upstream error"


def test_api_status_maps_unexpected_exception_to_502_without_leaking_trace() -> None:
    """Unexpected internal errors return HTTP 502 without leaking exception text."""

    def crashing_fetcher() -> StatusReport:
        raise RuntimeError("secret internal failure detail")

    app = create_app(fetcher=crashing_fetcher)
    client = app.test_client()

    response = client.get("/api/status")
    data = response.get_json()

    assert response.status_code == 502
    assert set(data.keys()) == {"error", "detail"}
    assert "secret internal failure detail" not in data["detail"]
    assert "Traceback" not in response.get_data(as_text=True)


@responses.activate
def test_api_status_connection_error_via_requests_returns_502() -> None:
    """End-to-end route test with mocked requests ConnectionError returning 502."""
    responses.add(
        responses.GET,
        UPSTREAM_STATUS_URL,
        body=requests.ConnectionError("network unreachable"),
    )

    app = create_app()
    client = app.test_client()

    response = client.get("/api/status")
    assert response.status_code == 502
    assert response.get_json()["error"] == "Upstream error"
