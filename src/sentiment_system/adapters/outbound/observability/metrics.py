"""Prometheus metrics adapter for HTTP runtime, latency, and service observability."""

from collections.abc import Awaitable, Callable
from time import perf_counter

from prometheus_client import Counter, Gauge, Histogram
from starlette.requests import Request
from starlette.responses import Response

HTTP_REQUESTS_TOTAL = Counter(
    "sentiment_http_requests_total",
    "Total HTTP requests handled by the SentimentAI API.",
    ("method", "route", "status"),
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "sentiment_http_request_duration_seconds",
    "HTTP request duration in seconds by method and route template.",
    ("method", "route"),
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 15.0, 60.0),
)

HTTP_REQUESTS_IN_FLIGHT = Gauge(
    "sentiment_http_requests_in_flight",
    "Number of HTTP requests currently being processed.",
)


def _route_label(request: Request) -> str:
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    if isinstance(path, str) and path:
        return path
    raw_path = request.url.path
    if raw_path.startswith("/ui"):
        return "/ui"
    return raw_path


async def observe_http_requests(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """Record request count, latency histogram, and in-flight gauge for API routes."""
    raw_path = request.url.path
    if raw_path.startswith("/metrics"):
        return await call_next(request)

    method = request.method
    started = perf_counter()
    status_code = 500
    HTTP_REQUESTS_IN_FLIGHT.inc()
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        elapsed = perf_counter() - started
        route = _route_label(request)
        HTTP_REQUESTS_IN_FLIGHT.dec()
        HTTP_REQUESTS_TOTAL.labels(method=method, route=route, status=str(status_code)).inc()
        HTTP_REQUEST_DURATION_SECONDS.labels(method=method, route=route).observe(elapsed)
