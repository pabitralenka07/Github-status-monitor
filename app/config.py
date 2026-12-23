"""Application configuration, constants, and status-to-severity mappings."""

from __future__ import annotations

from dataclasses import dataclass

UPSTREAM_STATUS_URL: str = "https://www.githubstatus.com/api/v2/summary.json"

# Separate connect and read timeouts (seconds) prevent slow sockets from hanging workers.
REQUEST_TIMEOUT_SECONDS: tuple[float, float] = (5.0, 5.0)

# Descriptive User-Agent identifies this client responsibly to the upstream API.
USER_AGENT: str = "github-status-monitor/1.0 (+https://www.githubstatus.com/api)"

# In-memory cache TTL in seconds so rapid button clicks do not hammer the upstream endpoint.
CACHE_TTL_SECONDS: float = 30.0

UNKNOWN_STATUS_KEY: str = "unknown"
DEFAULT_OVERALL_INDICATOR: str = "unknown"
DEFAULT_OVERALL_DESCRIPTION: str = "Status unavailable"

ERROR_UPSTREAM_TIMEOUT: str = "Upstream timeout"
ERROR_UPSTREAM_FAILURE: str = "Upstream error"


@dataclass(frozen=True, slots=True)
class StatusSpec:
    """Normalized metadata for a component status value."""

    status: str
    label: str
    severity: int


# Severity mapping drives both backend sorting (highest first) and frontend visual emphasis.
STATUS_SPECS: dict[str, StatusSpec] = {
    "operational": StatusSpec(
        status="operational",
        label="Operational",
        severity=0,
    ),
    "under_maintenance": StatusSpec(
        status="under_maintenance",
        label="Under Maintenance",
        severity=1,
    ),
    "degraded_performance": StatusSpec(
        status="degraded_performance",
        label="Degraded Performance",
        severity=2,
    ),
    "partial_outage": StatusSpec(
        status="partial_outage",
        label="Partial Outage",
        severity=3,
    ),
    "major_outage": StatusSpec(
        status="major_outage",
        label="Major Outage",
        severity=4,
    ),
}

# Fallback used whenever GitHub introduces a new or unexpected status string.
# Using a non-zero severity ensures unknown states still sort near issues and highlight.
UNKNOWN_STATUS_SPEC: StatusSpec = StatusSpec(
    status=UNKNOWN_STATUS_KEY,
    label="Unknown",
    severity=2,
)

# Restrictive response security headers applied to all HTTP responses via after_request.
SECURITY_HEADERS: dict[str, str] = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self'; "
        "img-src 'self'; "
        "connect-src 'self'; "
        "object-src 'none'; "
        "base-uri 'self'; "
        "frame-ancestors 'none'"
    ),
}
