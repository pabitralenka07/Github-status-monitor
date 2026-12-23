"""Flask application factory for GitHub Status."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from flask import Flask, Response

from app.config import CACHE_TTL_SECONDS, SECURITY_HEADERS
from app.routes import StatusCache, StatusFetcher, status_bp
from app.status_client import fetch_status


def create_app(
    test_config: Mapping[str, Any] | None = None,
    *,
    clock: Callable[[], float] | None = None,
    fetcher: StatusFetcher | None = None,
) -> Flask:
    """Create and configure the Flask application instance."""
    app = Flask(__name__)
    app.config.from_mapping(
        CACHE_TTL_SECONDS=CACHE_TTL_SECONDS,
    )
    if test_config is not None:
        app.config.from_mapping(test_config)

    ttl_seconds = float(app.config["CACHE_TTL_SECONDS"])
    app.extensions["status_cache"] = StatusCache(ttl_seconds=ttl_seconds, clock=clock)
    app.extensions["status_fetcher"] = fetcher or fetch_status

    app.register_blueprint(status_bp)

    @app.after_request
    def apply_security_headers(response: Response) -> Response:
        """Attach defensive security headers to every HTTP response."""
        for header_name, header_value in SECURITY_HEADERS.items():
            response.headers.setdefault(header_name, header_value)
        return response

    return app
