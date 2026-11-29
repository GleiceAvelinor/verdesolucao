import csv
from io import StringIO

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.adapters import api as api_module
from app.infrastructure.database import Base


@pytest.fixture
def admin_client(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    test_sessions = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_session():
        session = test_sessions()
        try:
            yield session
        finally:
            session.close()

    monkeypatch.setattr(api_module.settings, "admin_emails", "admin@example.com")
    api_module.app.dependency_overrides[api_module.get_session] = override_session
    with TestClient(api_module.app) as client:
        yield client
    api_module.app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def register(client: TestClient, email: str) -> str:
    response = client.post(
        "/api/auth/register",
        json={"email": email, "password": "secure-password"},
    )
    assert response.status_code == 201
    return response.json()["access_token"]


def create_report(client: TestClient, token: str, client_name: str, title: str) -> str:
    headers = {"Authorization": f"Bearer {token}"}
    client_response = client.post(
        "/api/clients",
        headers=headers,
        json={"name": client_name, "phone": "555-0100"},
    )
    assert client_response.status_code == 201
    response = client.post(
        "/api/reports",
        headers=headers,
        json={
            "client_id": client_response.json()["id"],
            "title": title,
            "description": "Serviço de manutenção",
        },
    )
    assert response.status_code == 201
    return client_response.json()["id"]


def test_admin_can_filter_reports_and_export_safe_csv(admin_client):
    admin_token = register(admin_client, "admin@example.com")
    provider_token = register(admin_client, "provider@example.com")
    client_id = create_report(
        admin_client, provider_token, "=2+2", "=1+1"
    )
    create_report(admin_client, admin_token, "Cliente comum", "Poda")

    headers = {"Authorization": f"Bearer {admin_token}"}
    provider_id = admin_client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {provider_token}"},
    ).json()["id"]
    provider_response = admin_client.get(
        "/api/admin/overview",
        headers=headers,
        params={"user_id": provider_id},
    )
    assert provider_response.status_code == 200
    assert provider_response.json()["total_reports"] == 1

    response = admin_client.get(
        "/api/admin/overview",
        headers=headers,
        params={"client_id": client_id},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["total_reports"] == 1
    assert len(data["users"]) == 2
    assert len(data["clients"]) == 2
    assert data["reports"][0]["client_id"] == client_id
    assert data["reports"][0]["title"] == "=1+1"
    assert "storage_key" not in response.text

    csv_response = admin_client.get(
        "/api/admin/reports.csv",
        headers=headers,
        params={"client_id": client_id},
    )
    assert csv_response.status_code == 200
    rows = list(csv.reader(StringIO(csv_response.content.decode("utf-8-sig"))))
    assert rows[1][2] == "'=2+2"
    assert rows[1][4] == "'=1+1"
    assert "storage_key" not in csv_response.text


def test_non_admin_cannot_access_admin_overview_or_csv(admin_client):
    token = register(admin_client, "provider@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    assert admin_client.get("/api/admin/overview", headers=headers).status_code == 403
    assert admin_client.get("/api/admin/reports.csv", headers=headers).status_code == 403
