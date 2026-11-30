from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.adapters.security import SecurityHeadersMiddleware


def create_client(*, enforce_https: bool) -> TestClient:
    app = FastAPI()

    @app.get("/api/private")
    def private():
        return {"ok": True}

    @app.get("/health")
    def health():
        return {"ok": True}

    return TestClient(
        SecurityHeadersMiddleware(app, enforce_https=enforce_https)
    )


def test_api_responses_include_security_headers_and_disable_caching():
    response = create_client(enforce_https=False).get("/api/private")

    assert response.status_code == 200
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert response.headers["Permissions-Policy"] == (
        "camera=(), microphone=(), geolocation=()"
    )
    assert response.headers["Cache-Control"] == "no-store"
    assert "Strict-Transport-Security" not in response.headers


def test_hsts_is_enabled_for_production_responses():
    response = create_client(enforce_https=True).get("/health")

    assert response.headers["Strict-Transport-Security"] == (
        "max-age=31536000; includeSubDomains"
    )
