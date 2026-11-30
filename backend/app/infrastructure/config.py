from urllib.parse import urlsplit

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    environment: str = "development"
    database_url: str = "sqlite:///./verde.db"
    jwt_secret: str = "change-this-development-secret-before-deploying"
    reset_secret: str = "change-this-reset-secret-before-deploying"
    storage_path: str = "./data"
    storage_endpoint: str = ""
    storage_region: str = "us-east-1"
    storage_access_key: str = ""
    storage_secret_key: str = ""
    storage_bucket: str = ""
    resend_api_key: str = ""
    email_from: str = ""
    frontend_url: str = "http://localhost:5173"
    cors_origins: str = "http://localhost:5173"
    admin_emails: str = ""

    model_config = SettingsConfigDict(env_file=".env", env_prefix="VERDE_")

    @model_validator(mode="after")
    def validate_production_configuration(self):
        if self.environment.lower() != "production":
            return self
        if self.database_url.startswith("sqlite"):
            raise ValueError("Production requires a persistent PostgreSQL database.")
        if len(self.jwt_secret) < 32 or self.jwt_secret.startswith("change-this"):
            raise ValueError("VERDE_JWT_SECRET must be a strong, unique secret.")
        if len(self.reset_secret) < 32 or self.reset_secret.startswith("change-this"):
            raise ValueError("VERDE_RESET_SECRET must be a strong, unique secret.")
        if not all((self.storage_endpoint, self.storage_access_key, self.storage_secret_key, self.storage_bucket)):
            raise ValueError("Production requires an S3-compatible object storage configuration.")
        if not all((self.resend_api_key, self.email_from, self.frontend_url)):
            raise ValueError("Production requires a configured transactional email provider.")
        if (
            self.frontend_url.startswith("http://localhost")
            or not self.frontend_url.startswith("https://")
        ):
            raise ValueError("Production requires the public frontend URL and CORS origin.")
        origins = self.cors_origin_allowlist
        if not origins or any("*" in origin for origin in origins):
            raise ValueError("Production requires explicit CORS origins.")
        for origin in origins:
            parsed_origin = urlsplit(origin)
            if (
                parsed_origin.scheme != "https"
                or not parsed_origin.netloc
                or parsed_origin.path
                or parsed_origin.query
                or parsed_origin.fragment
            ):
                raise ValueError("Production CORS origins must be HTTPS origins.")
        if not self.admin_email_allowlist:
            raise ValueError("Production requires at least one VERDE_ADMIN_EMAILS address.")
        return self

    @property
    def cors_origin_allowlist(self) -> tuple[str, ...]:
        return tuple(
            origin.strip().rstrip("/")
            for origin in self.cors_origins.split(",")
            if origin.strip()
        )

    @property
    def admin_email_allowlist(self) -> frozenset[str]:
        return frozenset(
            email.strip().lower()
            for email in self.admin_emails.split(",")
            if email.strip()
        )


settings = Settings()
