"""Unit tests for app.status_client (100% offline, mocked via responses)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import requests
import responses

from app.config import UNKNOWN_STATUS_SPEC, UPSTREAM_STATUS_URL
from app.status_client import (
    StatusTimeoutError,
    StatusUpstreamError,
    fetch_status,
    normalize_summary_payload,
)

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "summary_sample.json"
FIXED_NOW = datetime(2026, 12, 15, 15, 0, 0, tzinfo=UTC)


def _fixed_clock() -> datetime:
    return FIXED_NOW


def _load_sample_payload() -> dict[str, Any]:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


@responses.activate
def test_fetch_status_all_operational_from_real_fixture() -> None:
    """Real summary.json fixture normalizes cleanly with all operational components."""
    sample = _load_sample_payload()
    responses.add(responses.GET, UPSTREAM_STATUS_URL, json=sample, status=200)

    report = fetch_status(now_fn=_fixed_clock)

    assert report.fetched_at == "2026-12-15T15:00:00Z"
    assert report.upstream_updated_at == sample["page"]["updated_at"]
    assert report.overall.indicator == "none"
    assert report.overall.description == "All Systems Operational"
    assert report.incidents == ()
    assert len(report.components) == len(sample["components"])
    assert all(component.severity == 0 for component in report.components)
    assert all(component.label == "Operational" for component in report.components)

    # Operational components are sorted alphabetically by name.
    names = [component.name for component in report.components]
    assert names == sorted(names, key=str.casefold)


@responses.activate
def test_fetch_status_mixed_statuses_and_group_filtering() -> None:
    """Non-operational components sort by descending severity; group entries are skipped."""
    payload = {
        "page": {"updated_at": "2026-12-15T12:00:00Z"},
        "status": {"indicator": "major", "description": "Major System Outage"},
        "components": [
            {"id": "grp1", "name": "Group Header", "status": "operational", "group": True},
            {"id": "c_op_z", "name": "Webhooks", "status": "operational", "group": False},
            {"id": "c_op_a", "name": "Actions", "status": "operational", "group": False},
            {
                "id": "c_maint",
                "name": "Codespaces",
                "status": "under_maintenance",
                "group": False,
            },
            {
                "id": "c_deg",
                "name": "API Requests",
                "status": "degraded_performance",
                "group": False,
            },
            {"id": "c_part", "name": "Packages", "status": "partial_outage", "group": False},
            {"id": "c_maj", "name": "Git Operations", "status": "major_outage", "group": False},
            "not-a-dict-entry",
        ],
        "incidents": [
            {
                "name": "Git push failures",
                "impact": "major",
                "status": "investigating",
                "shortlink": "https://stspg.io/abc123",
            },
            "not-a-dict-incident",
        ],
    }
    responses.add(responses.GET, UPSTREAM_STATUS_URL, json=payload, status=200)

    session = requests.Session()
    report = fetch_status(session=session, now_fn=_fixed_clock)

    assert [c.id for c in report.components] == [
        "c_maj",
        "c_part",
        "c_deg",
        "c_maint",
        "c_op_a",
        "c_op_z",
    ]
    assert [c.severity for c in report.components] == [4, 3, 2, 1, 0, 0]
    assert [c.label for c in report.components] == [
        "Major Outage",
        "Partial Outage",
        "Degraded Performance",
        "Under Maintenance",
        "Operational",
        "Operational",
    ]
    assert len(report.incidents) == 1
    assert report.incidents[0].name == "Git push failures"
    assert report.incidents[0].url == "https://stspg.io/abc123"


def test_normalize_unknown_status_and_missing_optional_fields() -> None:
    """Unknown status values and omitted optional fields fall back safely."""
    payload = {
        "page": None,
        "status": {},
        "components": [
            {
                "id": "c_new",
                "name": "Quantum Runner",
                "status": "solar_flare",
                "description": "   ",
                "updated_at": 12345,
            },
            {
                "id": "c_nonstr",
                "name": "Legacy Hook",
                "status": None,
            },
        ],
        "incidents": None,
    }

    report = normalize_summary_payload(payload, now_fn=_fixed_clock)

    assert report.upstream_updated_at == ""
    assert report.overall.indicator == "unknown"
    assert report.overall.description == "Status unavailable"
    assert report.incidents == ()
    assert len(report.components) == 2
    for component in report.components:
        assert component.status == UNKNOWN_STATUS_SPEC.status
        assert component.label == UNKNOWN_STATUS_SPEC.label
        assert component.severity == UNKNOWN_STATUS_SPEC.severity
        assert component.severity > 0
        assert component.description is None
        assert component.updated_at is None


def test_normalize_non_list_components_and_non_dict_payload() -> None:
    """Non-list components degrade to empty tuple; non-dict root payload raises error."""
    report = normalize_summary_payload({"components": "invalid"}, now_fn=_fixed_clock)
    assert report.components == ()

    with pytest.raises(StatusUpstreamError):
        normalize_summary_payload(["not", "an", "object"], now_fn=_fixed_clock)


@responses.activate
def test_fetch_status_timeout_raises_status_timeout_error() -> None:
    """Upstream timeouts raise StatusTimeoutError."""
    responses.add(
        responses.GET,
        UPSTREAM_STATUS_URL,
        body=requests.ReadTimeout("timed out"),
    )

    with pytest.raises(StatusTimeoutError):
        fetch_status()


@responses.activate
def test_fetch_status_connection_error_raises_upstream_error() -> None:
    """Network/connection failures raise StatusUpstreamError."""
    responses.add(
        responses.GET,
        UPSTREAM_STATUS_URL,
        body=requests.ConnectionError("DNS resolution failed"),
    )

    with pytest.raises(StatusUpstreamError):
        fetch_status()


@responses.activate
def test_fetch_status_http_500_raises_upstream_error() -> None:
    """Non-200 HTTP responses raise StatusUpstreamError via raise_for_status()."""
    responses.add(responses.GET, UPSTREAM_STATUS_URL, status=500, body="Internal Error")

    with pytest.raises(StatusUpstreamError):
        fetch_status()


@responses.activate
def test_fetch_status_invalid_json_raises_upstream_error() -> None:
    """Malformed JSON or HTML error pages raise StatusUpstreamError."""
    responses.add(
        responses.GET,
        UPSTREAM_STATUS_URL,
        status=200,
        body="<html><body>Bad Gateway</body></html>",
        content_type="text/html",
    )

    with pytest.raises(StatusUpstreamError):
        fetch_status()


def test_status_report_to_dict_serializes_expected_keys() -> None:
    """StatusReport.to_dict() produces the normalized dictionary contract."""
    payload = _load_sample_payload()
    report = normalize_summary_payload(payload, now_fn=_fixed_clock)
    serialized = report.to_dict()

    assert set(serialized.keys()) == {
        "fetched_at",
        "upstream_updated_at",
        "overall",
        "components",
        "incidents",
    }
    assert isinstance(serialized["components"], list)
    assert isinstance(serialized["incidents"], list)
