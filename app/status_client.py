"""Pure-Python client for fetching and normalizing GitHub Statuspage JSON data.

This module intentionally has zero Flask imports so it can be reused and unit-tested
independently of any web framework.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any

import requests

from app.config import (
    DEFAULT_OVERALL_DESCRIPTION,
    DEFAULT_OVERALL_INDICATOR,
    REQUEST_TIMEOUT_SECONDS,
    STATUS_SPECS,
    UNKNOWN_STATUS_SPEC,
    UPSTREAM_STATUS_URL,
    USER_AGENT,
    StatusSpec,
)


class StatusClientError(Exception):
    """Base exception raised when fetching or parsing GitHub status fails."""


class StatusTimeoutError(StatusClientError):
    """Raised when the upstream Statuspage API times out."""


class StatusUpstreamError(StatusClientError):
    """Raised when the upstream API fails, returns non-200, or serves invalid JSON."""


@dataclass(frozen=True, slots=True)
class OverallStatus:
    """Summary banner status for the overall GitHub platform."""

    indicator: str
    description: str


@dataclass(frozen=True, slots=True)
class ComponentStatus:
    """Normalized representation of a single GitHub service component."""

    id: str
    name: str
    status: str
    label: str
    severity: int
    updated_at: str | None = None
    description: str | None = None


@dataclass(frozen=True, slots=True)
class IncidentSummary:
    """Normalized representation of an active Statuspage incident."""

    name: str
    impact: str
    status: str
    url: str


@dataclass(frozen=True, slots=True)
class StatusReport:
    """Top-level normalized status report returned by ``fetch_status``."""

    fetched_at: str
    upstream_updated_at: str
    overall: OverallStatus
    components: tuple[ComponentStatus, ...]
    incidents: tuple[IncidentSummary, ...]

    def to_dict(self) -> dict[str, Any]:
        """Serialize the report into JSON-friendly dictionaries and lists."""
        return {
            "fetched_at": self.fetched_at,
            "upstream_updated_at": self.upstream_updated_at,
            "overall": asdict(self.overall),
            "components": [asdict(component) for component in self.components],
            "incidents": [asdict(incident) for incident in self.incidents],
        }


def _resolve_status_spec(raw_status: Any) -> StatusSpec:
    """Map an upstream status string to a known StatusSpec or safe fallback.

    Why: Statuspage can introduce new status strings in the future. Mapping unknown
    values to a safe non-zero severity prevents crashes and ensures unrecognised
    states remain visible rather than blending in as operational.
    """
    if isinstance(raw_status, str):
        normalized_key = raw_status.strip().lower()
        spec = STATUS_SPECS.get(normalized_key)
        if spec is not None:
            return spec
    return UNKNOWN_STATUS_SPEC


def _as_optional_str(value: Any) -> str | None:
    """Convert non-empty strings safely; coerce empty or non-string values to None."""
    if isinstance(value, str):
        stripped = value.strip()
        return stripped if stripped else None
    return None


def _as_str(value: Any, default: str = "") -> str:
    """Return a trimmed string or a safe default when missing or non-string."""
    parsed = _as_optional_str(value)
    return parsed if parsed is not None else default


def _normalize_overall(raw_status: Any) -> OverallStatus:
    """Normalize the top-level ``status`` object from summary.json."""
    status_obj = raw_status if isinstance(raw_status, dict) else {}
    return OverallStatus(
        indicator=_as_str(status_obj.get("indicator"), DEFAULT_OVERALL_INDICATOR),
        description=_as_str(status_obj.get("description"), DEFAULT_OVERALL_DESCRIPTION),
    )


def _normalize_components(raw_components: Any) -> tuple[ComponentStatus, ...]:
    """Filter, normalize, and sort component entries.

    Why: Entries with ``group: true`` are parent section containers rather than
    individual services; skipping them avoids duplicate or misleading status rows.
    Sorting places non-operational components first (highest severity at the top)
    followed by operational components alphabetically.
    """
    if not isinstance(raw_components, list):
        return ()

    normalized: list[ComponentStatus] = []
    for entry in raw_components:
        if not isinstance(entry, dict):
            continue
        if bool(entry.get("group")):
            continue

        spec = _resolve_status_spec(entry.get("status"))
        normalized.append(
            ComponentStatus(
                id=_as_str(entry.get("id")),
                name=_as_str(entry.get("name"), "Unnamed component"),
                status=spec.status,
                label=spec.label,
                severity=spec.severity,
                updated_at=_as_optional_str(entry.get("updated_at")),
                description=_as_optional_str(entry.get("description")),
            )
        )

    normalized.sort(key=lambda item: (-item.severity, item.name.casefold()))
    return tuple(normalized)


def _normalize_incidents(raw_incidents: Any) -> tuple[IncidentSummary, ...]:
    """Normalize active incidents from summary.json."""
    if not isinstance(raw_incidents, list):
        return ()

    incidents: list[IncidentSummary] = []
    for entry in raw_incidents:
        if not isinstance(entry, dict):
            continue
        incidents.append(
            IncidentSummary(
                name=_as_str(entry.get("name"), "Active incident"),
                impact=_as_str(entry.get("impact"), "unknown"),
                status=_as_str(entry.get("status"), "unknown"),
                url=_as_str(entry.get("shortlink")),
            )
        )
    return tuple(incidents)


def normalize_summary_payload(
    payload: Any,
    *,
    now_fn: Callable[[], datetime] | None = None,
) -> StatusReport:
    """Validate and normalize a raw Statuspage ``summary.json`` payload.

    Why: Isolating normalization from HTTP transport keeps our internal API contract
    explicit and lets tests exercise edge cases without mocking sockets.
    """
    if not isinstance(payload, dict):
        raise StatusUpstreamError("Upstream status payload must be a JSON object.")

    current_time = (now_fn or (lambda: datetime.now(UTC)))()
    fetched_at = current_time.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    page_obj = payload.get("page")
    upstream_updated_at = _as_str(page_obj.get("updated_at")) if isinstance(page_obj, dict) else ""

    return StatusReport(
        fetched_at=fetched_at,
        upstream_updated_at=upstream_updated_at,
        overall=_normalize_overall(payload.get("status")),
        components=_normalize_components(payload.get("components")),
        incidents=_normalize_incidents(payload.get("incidents")),
    )


def fetch_status(
    *,
    url: str = UPSTREAM_STATUS_URL,
    timeout: tuple[float, float] = REQUEST_TIMEOUT_SECONDS,
    session: requests.Session | None = None,
    now_fn: Callable[[], datetime] | None = None,
) -> StatusReport:
    """Fetch GitHub's public Statuspage summary and return a normalized StatusReport."""
    http_get = session.get if session is not None else requests.get
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }

    try:
        response = http_get(url, headers=headers, timeout=timeout)
        response.raise_for_status()
    except requests.Timeout as exc:
        raise StatusTimeoutError("Timed out waiting for GitHub Status API.") from exc
    except requests.RequestException as exc:
        raise StatusUpstreamError(f"Failed to retrieve GitHub Status API: {exc}") from exc

    try:
        payload = response.json()
    except ValueError as exc:
        raise StatusUpstreamError("GitHub Status API returned invalid JSON.") from exc

    return normalize_summary_payload(payload, now_fn=now_fn)
