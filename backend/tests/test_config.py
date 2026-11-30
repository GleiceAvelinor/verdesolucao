import pytest
from pydantic import ValidationError

from app.infrastructure.config import Settings


def test_production_rejects_ephemeral_defaults():
    with pytest.raises(ValidationError):
        Settings(environment="production")


def production_settings(**overrides) -> Settings:
    values = {
        "environment": "production",
        "database_url": "postgresql://user:password@db.example/verde",
        "jwt_secret": "jwt-secret-that-is-long-and-unique",
        "reset_secret": "reset-secret-that-is-long-and-unique",
        "storage_endpoint": "https://storage.example",
        "storage_access_key": "access-key",
        "storage_secret_key": "storage-secret",
        "storage_bucket": "reports",
        "resend_api_key": "resend-key",
        "email_from": "reports@example.com",
        "frontend_url": "https://app.example.com",
        "cors_origins": "https://app.example.com",
        "admin_emails": "admin@example.com",
    }
    values.update(overrides)
    return Settings(**values)


def test_production_rejects_wildcard_cors_origins():
    with pytest.raises(ValidationError, match="explicit CORS origins"):
        production_settings(cors_origins="https://*.example.com")


def test_production_rejects_non_https_cors_origins():
    with pytest.raises(ValidationError, match="HTTPS origins"):
        production_settings(cors_origins="http://app.example.com")


def test_cors_origins_are_trimmed_and_trailing_slashes_removed():
    settings = Settings(
        cors_origins=" https://app.example.com/ , https://admin.example.com "
    )

    assert settings.cors_origin_allowlist == (
        "https://app.example.com",
        "https://admin.example.com",
    )
