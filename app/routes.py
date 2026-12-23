"""Flask routes and TTL response cache for GitHub Status."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from flask import Blueprint, Response, current_app, jsonify, render_template

from app.config import (
    CACHE_TTL_SECONDS,
    ERROR_UPSTREAM_FAILURE,
    ERROR_UPSTREAM_TIMEOUT,
)
from app.status_client import (
    StatusReport,
    StatusTimeoutError,
    StatusUpstreamError,
    fetch_status,
)

status_bp = Blueprint("status", __name__)

StatusFetcher = Callable[[], StatusReport]


@dataclass(frozen=True, slots=True)
class _CacheEntry:
    """Cached normalized report along with the clock timestamp when stored."""

    report: StatusReport
    stored_at: float


class StatusCache:
    """Thread-safe in-memory TTL cache with an injectable monotonic clock.

    Why: Injecting ``clock`` lets unit tests verify cache hits and TTL expiration
    deterministically without sleeping.
    """

    def __init__(
        self,
        ttl_seconds: float = CACHE_TTL_SECONDS,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._ttl_seconds = ttl_seconds
        self._clock: Callable[[], float] = clock or time.monotonic
        self._lock = threading.Lock()
        self._entry: _CacheEntry | None = None

    def get_or_fetch(self, fetcher: StatusFetcher) -> tuple[StatusReport, bool, float]:
        """Return ``(report, cached, cache_age_seconds)``, refreshing on miss/expiry."""
        with self._lock:
            now = self._clock()
            if self._entry is not None:
                age = max(0.0, now - self._entry.stored_at)
                if age < self._ttl_seconds:
                    return self._entry.report, True, round(age, 3)

            report = fetcher()
            self._entry = _CacheEntry(report=report, stored_at=self._clock())
            return report, False, 0.0


@status_bp.get("/")
def index() -> str:
    """Serve the single-page GitHub Status HTML interface."""
    return render_template("index.html")


@status_bp.get("/api/status")
def api_status() -> tuple[Response, int]:
    """Return normalized GitHub service status JSON, honoring the TTL cache."""
    cache: StatusCache = current_app.extensions["status_cache"]
    fetcher: StatusFetcher = current_app.extensions.get("status_fetcher", fetch_status)

    try:
        report, cached, cache_age_seconds = cache.get_or_fetch(fetcher)
    except StatusTimeoutError as exc:
        current_app.logger.warning("Upstream status timeout: %s", exc)
        return (
            jsonify(
                {
                    "error": ERROR_UPSTREAM_TIMEOUT,
                    "detail": "GitHub Status did not respond within the timeout window.",
                }
            ),
            504,
        )
    except StatusUpstreamError as exc:
        current_app.logger.warning("Upstream status error: %s", exc)
        return (
            jsonify(
                {
                    "error": ERROR_UPSTREAM_FAILURE,
                    "detail": "Could not fetch valid status data from GitHub Status.",
                }
            ),
            502,
        )
    except Exception:
        # Log full traceback server-side while returning a safe, generic error to clients.
        current_app.logger.exception("Unexpected error fetching GitHub status")
        return (
            jsonify(
                {
                    "error": ERROR_UPSTREAM_FAILURE,
                    "detail": "An unexpected server error occurred while retrieving status.",
                }
            ),
            502,
        )

    body: dict[str, Any] = report.to_dict()
    body["cached"] = cached
    body["cache_age_seconds"] = cache_age_seconds
    return jsonify(body), 200
