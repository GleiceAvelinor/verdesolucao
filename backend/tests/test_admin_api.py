import csv
from io import BytesIO, StringIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image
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
    assert "access_token" not in response.json()
    return response.json()["message"]


def login(client: TestClient, email: str) -> str:
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": "secure-password"},
    )
    assert response.status_code == 200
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
    admin_registration = register(admin_client, "admin@example.com")
    assert "liberada" in admin_registration
    admin_token = login(admin_client, "admin@example.com")
    provider_registration = register(admin_client, "provider@example.com")
    assert "aguarde" in provider_registration.casefold()

    pending_login = admin_client.post(
        "/api/auth/login",
        json={"email": "provider@example.com", "password": "secure-password"},
    )
    assert pending_login.status_code == 403
    assert "aprovação" in pending_login.json()["detail"]

    headers = {"Authorization": f"Bearer {admin_token}"}
    pending_overview = admin_client.get("/api/admin/overview", headers=headers).json()
    assert pending_overview["stats"]["pending_users"] == 1
    provider_id = next(
        user["id"]
        for user in pending_overview["users"]
        if user["email"] == "provider@example.com"
    )
    approval = admin_client.post(
        f"/api/admin/users/{provider_id}/approve",
        headers=headers,
    )
    assert approval.status_code == 200
    assert approval.json()["is_approved"] is True
    provider_token = login(admin_client, "provider@example.com")

    client_id = create_report(admin_client, provider_token, "=2+2", "=1+1")
    create_report(admin_client, admin_token, "Cliente comum", "Poda")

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
    assert all(user["is_approved"] for user in data["users"])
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
    register(admin_client, "admin@example.com")
    admin_token = login(admin_client, "admin@example.com")
    register(admin_client, "provider@example.com")
    users = admin_client.get(
        "/api/admin/overview",
        headers={"Authorization": f"Bearer {admin_token}"},
    ).json()["users"]
    provider_id = next(
        user["id"] for user in users if user["email"] == "provider@example.com"
    )
    admin_client.post(
        f"/api/admin/users/{provider_id}/approve",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    token = login(admin_client, "provider@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    assert admin_client.get("/api/admin/overview", headers=headers).status_code == 403
    assert admin_client.get("/api/admin/reports.csv", headers=headers).status_code == 403
    assert admin_client.post(
        f"/api/admin/users/{provider_id}/approve",
        headers=headers,
    ).status_code == 403


def test_cors_preflight_allows_photo_deletion_without_credentials(
    admin_client,
):
    allowed_origin = api_module.settings.cors_origin_allowlist[0]

    response = admin_client.options(
        "/api/reports/00000000-0000-0000-0000-000000000001/photos/"
        "00000000-0000-0000-0000-000000000002",
        headers={
            "Origin": allowed_origin,
            "Access-Control-Request-Method": "DELETE",
            "Access-Control-Request-Headers": "authorization",
        },
    )

    assert response.status_code == 200
    assert response.headers["Access-Control-Allow-Origin"] == allowed_origin
    assert "Access-Control-Allow-Credentials" not in response.headers
    assert response.headers["Access-Control-Allow-Methods"] == (
        "GET, POST, PATCH, DELETE"
    )


def test_api_response_has_security_headers_and_is_not_cached(admin_client):
    response = admin_client.get("/api/health")

    assert response.status_code == 200
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Cache-Control"] == "no-store"


def test_report_location_and_photo_captions_round_trip_and_can_be_edited(
    admin_client, monkeypatch
):
    class MemoryStorage:
        def __init__(self):
            self.items = {}

        def save(self, key, content):
            self.items[key] = content

        def read(self, key):
            return self.items[key]

        def delete(self, key):
            self.items.pop(key, None)

    storage = MemoryStorage()
    monkeypatch.setattr(api_module, "storage", storage)
    register(admin_client, "admin@example.com")
    token = login(admin_client, "admin@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    client_response = admin_client.post(
        "/api/clients",
        headers=headers,
        json={"name": "Jardim da Ana"},
    )
    assert client_response.status_code == 201

    create_response = admin_client.post(
        "/api/reports",
        headers=headers,
        json={
            "client_id": client_response.json()["id"],
            "title": "Manutenção",
            "description": "Poda e limpeza",
            "location_label": "  Jardim frontal  ",
        },
    )
    assert create_response.status_code == 201
    report_id = create_response.json()["id"]
    assert create_response.json()["location_label"] == "Jardim frontal"

    image = BytesIO()
    Image.new("RGB", (20, 20), "green").save(image, format="JPEG")
    upload_response = admin_client.post(
        f"/api/reports/{report_id}/photos",
        headers=headers,
        data={
            "pair_index": "1",
            "stage": "before",
            "caption": "Entrada antes",
        },
        files={"file": ("entrada.jpg", image.getvalue(), "image/jpeg")},
    )
    assert upload_response.status_code == 201
    photo_id = upload_response.json()["id"]
    assert upload_response.json()["caption"] == "Entrada antes"

    update_response = admin_client.patch(
        f"/api/reports/{report_id}",
        headers=headers,
        json={
            "location_label": "Canteiro lateral",
            "photos": [{"id": photo_id, "caption": "Canteiro lateral antes da poda"}],
        },
    )
    assert update_response.status_code == 200
    updated = update_response.json()
    assert updated["location_label"] == "Canteiro lateral"
    assert updated["pairs"][0]["before"] == {
        "id": photo_id,
        "caption": "Canteiro lateral antes da poda",
    }

    detail_response = admin_client.get(
        f"/api/reports/{report_id}",
        headers=headers,
    )
    assert detail_response.status_code == 200
    assert detail_response.json()["pairs"][0]["before"]["caption"] == (
        "Canteiro lateral antes da poda"
    )
    schemas = admin_client.get("/openapi.json").json()["components"]["schemas"]
    assert "location_label" in schemas["ReportOutput"]["properties"]
    assert "caption" in schemas["ReportPhotoOutput"]["properties"]


def test_completed_report_can_be_reopened_corrected_and_regenerated(
    admin_client, monkeypatch
):
    class MemoryStorage:
        def __init__(self):
            self.items = {}

        def save(self, key, content):
            self.items[key] = content

        def read(self, key):
            return self.items[key]

        def delete(self, key):
            self.items.pop(key, None)

    storage = MemoryStorage()
    monkeypatch.setattr(api_module, "storage", storage)
    register(admin_client, "admin@example.com")
    token = login(admin_client, "admin@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    client_response = admin_client.post(
        "/api/clients",
        headers=headers,
        json={"name": "Jardim da Ana"},
    )
    report_response = admin_client.post(
        "/api/reports",
        headers=headers,
        json={
            "client_id": client_response.json()["id"],
            "title": "Poda",
            "description": "Descrição inicial",
        },
    )
    report_id = report_response.json()["id"]

    def image_bytes(color: str) -> bytes:
        image = BytesIO()
        Image.new("RGB", (20, 20), color).save(image, format="JPEG")
        return image.getvalue()

    photo_ids = {}
    for stage in ("before", "after"):
        response = admin_client.post(
            f"/api/reports/{report_id}/photos",
            headers=headers,
            data={"pair_index": "1", "stage": stage},
            files={"file": (f"{stage}.jpg", image_bytes("green"), "image/jpeg")},
        )
        assert response.status_code == 201
        photo_ids[stage] = response.json()["id"]

    first_pdf = admin_client.post(f"/api/reports/{report_id}/pdf", headers=headers)
    assert first_pdf.status_code == 200
    assert first_pdf.content.startswith(b"%PDF-")
    completed = admin_client.get(
        f"/api/reports/{report_id}", headers=headers
    ).json()
    assert completed["status"] == "completed"
    assert completed["completed_at"] is not None

    reopened = admin_client.post(
        f"/api/reports/{report_id}/reopen", headers=headers
    )
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "draft"
    assert reopened.json()["completed_at"] is None

    update_response = admin_client.patch(
        f"/api/reports/{report_id}",
        headers=headers,
        json={
            "title": "Poda corrigida",
            "description": "Descrição atualizada",
            "location_label": "Jardim frontal",
            "photos": [
                {"id": photo_ids["before"], "caption": "Antes corrigido"},
                {"id": photo_ids["after"], "caption": "Depois corrigido"},
            ],
        },
    )
    assert update_response.status_code == 200

    old_storage_keys = set(storage.items)
    replacement = admin_client.post(
        f"/api/reports/{report_id}/photos",
        headers=headers,
        data={
            "pair_index": "1",
            "stage": "before",
            "caption": "Foto antes substituída",
            "replace_existing": "true",
        },
        files={"file": ("before-new.jpg", image_bytes("blue"), "image/jpeg")},
    )
    assert replacement.status_code == 201
    assert replacement.json()["id"] != photo_ids["before"]
    assert replacement.json()["caption"] == "Foto antes substituída"
    assert len(storage.items) == 2
    assert len(old_storage_keys.intersection(storage.items)) == 1

    updated_pdf = admin_client.post(f"/api/reports/{report_id}/pdf", headers=headers)
    assert updated_pdf.status_code == 200
    assert updated_pdf.content.startswith(b"%PDF-")
    updated = admin_client.get(
        f"/api/reports/{report_id}", headers=headers
    ).json()
    assert updated["title"] == "Poda corrigida"
    assert updated["description"] == "Descrição atualizada"
    assert updated["location_label"] == "Jardim frontal"
    assert updated["status"] == "completed"
    assert updated["completed_at"] is not None
    assert updated["pairs"][0]["before"]["id"] == replacement.json()["id"]


def test_report_photo_can_be_deleted_only_while_editing(admin_client, monkeypatch):
    class MemoryStorage:
        def __init__(self):
            self.items = {}

        def save(self, key, content):
            self.items[key] = content

        def read(self, key):
            return self.items[key]

        def delete(self, key):
            self.items.pop(key, None)

    storage = MemoryStorage()
    monkeypatch.setattr(api_module, "storage", storage)
    register(admin_client, "admin@example.com")
    token = login(admin_client, "admin@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    client_response = admin_client.post(
        "/api/clients",
        headers=headers,
        json={"name": "Jardim da Ana"},
    )
    report_response = admin_client.post(
        "/api/reports",
        headers=headers,
        json={
            "client_id": client_response.json()["id"],
            "title": "Manutenção",
            "description": "",
        },
    )
    report_id = report_response.json()["id"]
    image = BytesIO()
    Image.new("RGB", (20, 20), "green").save(image, format="JPEG")

    photo_ids = {}
    for stage in ("before", "after"):
        response = admin_client.post(
            f"/api/reports/{report_id}/photos",
            headers=headers,
            data={"pair_index": "1", "stage": stage},
            files={"file": (f"{stage}.jpg", image.getvalue(), "image/jpeg")},
        )
        assert response.status_code == 201
        photo_ids[stage] = response.json()["id"]

    complete_response = admin_client.post(
        f"/api/reports/{report_id}/pdf",
        headers=headers,
    )
    assert complete_response.status_code == 200
    blocked_delete = admin_client.delete(
        f"/api/reports/{report_id}/photos/{photo_ids['before']}",
        headers=headers,
    )
    assert blocked_delete.status_code == 409
    assert len(storage.items) == 2

    reopened = admin_client.post(
        f"/api/reports/{report_id}/reopen",
        headers=headers,
    )
    assert reopened.status_code == 200
    deleted = admin_client.delete(
        f"/api/reports/{report_id}/photos/{photo_ids['before']}",
        headers=headers,
    )
    assert deleted.status_code == 204
    assert len(storage.items) == 1

    updated = admin_client.get(
        f"/api/reports/{report_id}",
        headers=headers,
    ).json()
    assert updated["status"] == "draft"
    assert updated["pairs"][0]["before"] is None
    assert updated["pairs"][0]["after"]["id"] == photo_ids["after"]
    assert updated["pairs"][0]["complete"] is False

    missing = admin_client.delete(
        f"/api/reports/{report_id}/photos/{photo_ids['before']}",
        headers=headers,
    )
    assert missing.status_code == 404


def test_patch_report_omitting_location_label_preserves_existing_value(admin_client):
    register(admin_client, "admin@example.com")
    token = login(admin_client, "admin@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    client_response = admin_client.post(
        "/api/clients",
        headers=headers,
        json={"name": "Cliente Teste", "phone": "   "},
    )
    assert client_response.status_code == 201
    assert client_response.json()["phone"] is None

    report_response = admin_client.post(
        "/api/reports",
        headers=headers,
        json={
            "client_id": client_response.json()["id"],
            "title": "Poda",
            "description": "Inicial",
            "location_label": "Área da piscina",
        },
    )
    assert report_response.status_code == 201
    report_id = report_response.json()["id"]

    partial_update = admin_client.patch(
        f"/api/reports/{report_id}",
        headers=headers,
        json={"title": "Poda atualizada"},
    )
    assert partial_update.status_code == 200
    assert partial_update.json()["title"] == "Poda atualizada"
    assert partial_update.json()["location_label"] == "Área da piscina"

    clear_location = admin_client.patch(
        f"/api/reports/{report_id}",
        headers=headers,
        json={"location_label": None},
    )
    assert clear_location.status_code == 200
    assert clear_location.json()["location_label"] is None


def test_generate_pdf_returns_404_when_photo_file_is_missing(admin_client, monkeypatch):
    class MissingFileStorage:
        def save(self, key, content):
            pass

        def read(self, key):
            raise FileNotFoundError(key)

        def delete(self, key):
            pass

    monkeypatch.setattr(api_module, "storage", MissingFileStorage())
    register(admin_client, "admin@example.com")
    token = login(admin_client, "admin@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    client_id = admin_client.post(
        "/api/clients", headers=headers, json={"name": "Cliente"}
    ).json()["id"]
    report_id = admin_client.post(
        "/api/reports",
        headers=headers,
        json={"client_id": client_id, "title": "Poda", "description": ""},
    ).json()["id"]
    image = BytesIO()
    Image.new("RGB", (20, 20), "green").save(image, format="JPEG")
    for stage in ("before", "after"):
        res = admin_client.post(
            f"/api/reports/{report_id}/photos",
            headers=headers,
            data={"pair_index": "1", "stage": stage},
            files={"file": (f"{stage}.jpg", image.getvalue(), "image/jpeg")},
        )
        assert res.status_code == 201

    pdf_response = admin_client.post(f"/api/reports/{report_id}/pdf", headers=headers)
    assert pdf_response.status_code == 404
    assert pdf_response.json()["detail"] == "Arquivo de foto não encontrado."


def test_forgot_password_falls_back_to_console_when_email_from_is_missing(
    admin_client, monkeypatch
):
    register(admin_client, "admin@example.com")
    monkeypatch.setattr(api_module.settings, "resend_api_key", "re_dummy_key")
    monkeypatch.setattr(api_module.settings, "email_from", "")

    response = admin_client.post(
        "/api/auth/forgot",
        json={"email": "admin@example.com"},
    )
    assert response.status_code == 200


def test_unhandled_storage_error_preserves_cors_headers(admin_client, monkeypatch):
    class BrokenStorage:
        def save(self, key, content):
            raise RuntimeError("S3 failure")

        def read(self, key):
            raise RuntimeError("S3 failure")

        def delete(self, key):
            pass

    monkeypatch.setattr(api_module, "storage", BrokenStorage())
    register(admin_client, "admin@example.com")
    token = login(admin_client, "admin@example.com")
    headers = {
        "Authorization": f"Bearer {token}",
        "Origin": api_module.settings.cors_origin_allowlist[0],
    }
    client_id = admin_client.post(
        "/api/clients", headers=headers, json={"name": "Cliente"}
    ).json()["id"]
    report_id = admin_client.post(
        "/api/reports",
        headers=headers,
        json={"client_id": client_id, "title": "Poda", "description": ""},
    ).json()["id"]
    image = BytesIO()
    Image.new("RGB", (20, 20), "green").save(image, format="JPEG")

    response = admin_client.post(
        f"/api/reports/{report_id}/photos",
        headers=headers,
        data={"pair_index": "1", "stage": "before"},
        files={"file": ("before.jpg", image.getvalue(), "image/jpeg")},
    )
    assert response.status_code == 500
    assert response.headers["Access-Control-Allow-Origin"] == (
        api_module.settings.cors_origin_allowlist[0]
    )
    assert response.json()["detail"] == "Erro interno no servidor ao processar a solicitação."
