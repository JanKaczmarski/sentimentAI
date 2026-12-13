"""Unit tests for Prometheus HTTP observability middleware."""

from fastapi.testclient import TestClient

from sentiment_system.bootstrap.container import ApplicationContainer
from sentiment_system.bootstrap.main import create_app


def test_metrics_endpoint_records_http_requests_and_route_templates() -> None:
    app = create_app(container=ApplicationContainer())
    client = TestClient(app)

    health = client.get("/health")
    missing = client.get("/companies/META/prediction")
    metrics = client.get("/metrics")

    assert health.status_code == 200
    assert missing.status_code in {401, 404, 422, 503}
    assert metrics.status_code == 200
    body = metrics.text
    assert 'sentiment_http_requests_total{method="GET",route="/health",status="200"}' in body
    expected_prediction_metric = (
        f'sentiment_http_requests_total{{method="GET",'
        f'route="/companies/{{company}}/prediction",status="{missing.status_code}"}}'
    )
    assert expected_prediction_metric in body
    assert "sentiment_http_request_duration_seconds_bucket" in body
    assert "sentiment_http_requests_in_flight" in body
    assert 'route="/metrics"' not in body
