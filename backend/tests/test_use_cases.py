from io import BytesIO
from uuid import uuid4

import pytest
from PIL import Image

from app.application.admin_use_cases import AdminAuthorization
from app.application.use_cases import (
    CreateClientUseCase,
    CreateReportUseCase,
    DeleteReportPhotoUseCase,
    GenerateReportPdfUseCase,
    ReopenReportUseCase,
    UploadReportPhotoUseCase,
)
from app.domain.entities import Client, PhotoStage, ReportPhoto, ServiceReport, User
from app.domain.errors import NotFoundError, ValidationError
from app.infrastructure.media import PillowImageProcessor


class FakeClients:
    def __init__(self, client):
        self.client = client

    def get_client_owned(self, client_id, user_id):
        if self.client.id == client_id and self.client.user_id == user_id:
            return self.client
        return None


class FakeReports:
    def __init__(self):
        self.saved = []

    def add_report(self, report):
        self.saved.append(report)

    def get_report_owned(self, report_id, user_id):
        return self.report if self.report.id == report_id and self.report.user_id == user_id else None

    def save_report(self, report):
        self.saved.append(report)


class FakeStorage:
    def __init__(self):
        self.deleted = []

    def read(self, key):
        return b"photo"

    def delete(self, key):
        self.deleted.append(key)


class FakePhotos:
    def __init__(self):
        self.deleted = []

    def delete_photo(self, photo_id):
        self.deleted.append(photo_id)


class FakePdfGenerator:
    def generate(self, report, client, read_photo):
        assert read_photo(report.photos[0].storage_key) == b"photo"
        return b"%PDF-test"


class FakeUnitOfWork:
    def __init__(self):
        self.committed = False

    def commit(self):
        self.committed = True

    def rollback(self):
        raise AssertionError("Unexpected rollback")


def test_create_report_persists_a_draft_for_an_owned_client():
    user_id = uuid4()
    client = Client(uuid4(), user_id, "Jardim da Ana")
    reports = FakeReports()

    report = CreateReportUseCase(FakeClients(client), reports).execute(
        user_id, client.id, "Manutenção mensal", "Poda e limpeza"
    )

    assert reports.saved == [report]
    assert report.status.value == "draft"


def test_create_report_rejects_another_users_client():
    client = Client(uuid4(), uuid4(), "Cliente privado")

    with pytest.raises(NotFoundError):
        CreateReportUseCase(FakeClients(client), FakeReports()).execute(
            uuid4(), client.id, "Serviço", ""
        )


def test_completed_report_can_generate_the_pdf_again():
    user_id = uuid4()
    client = Client(uuid4(), user_id, "Jardim da Ana")
    report = ServiceReport.create(user_id, client.id, "Manutenção mensal", "")
    report.add_photo(
        ReportPhoto(uuid4(), report.id, 1, PhotoStage.BEFORE, "before.jpg"), user_id
    )
    report.add_photo(
        ReportPhoto(uuid4(), report.id, 1, PhotoStage.AFTER, "after.jpg"), user_id
    )
    report.complete(user_id)
    reports = FakeReports()
    reports.report = report
    uow = FakeUnitOfWork()

    pdf = GenerateReportPdfUseCase(
        reports,
        FakeClients(client),
        FakeStorage(),
        FakePdfGenerator(),
        uow,
    ).execute(user_id, report.id)

    assert pdf == b"%PDF-test"
    assert uow.committed


def test_reopen_report_returns_completed_report_to_draft():
    user_id = uuid4()
    report = ServiceReport.create(user_id, uuid4(), "Serviço", "")
    report.add_photo(
        ReportPhoto(uuid4(), report.id, 1, PhotoStage.BEFORE, "before.jpg"), user_id
    )
    report.add_photo(
        ReportPhoto(uuid4(), report.id, 1, PhotoStage.AFTER, "after.jpg"), user_id
    )
    report.complete(user_id)
    reports = FakeReports()
    reports.report = report
    uow = FakeUnitOfWork()

    reopened = ReopenReportUseCase(reports, uow).execute(user_id, report.id)

    assert reopened.status.value == "draft"
    assert reopened.completed_at is None
    assert reports.saved[-1] is report
    assert uow.committed


def test_delete_report_photo_removes_record_and_storage_file():
    user_id = uuid4()
    report = ServiceReport.create(user_id, uuid4(), "Serviço", "")
    photo = ReportPhoto(uuid4(), report.id, 1, PhotoStage.BEFORE, "photos/before.jpg")
    report.add_photo(photo, user_id)
    reports = FakeReports()
    reports.report = report
    photos = FakePhotos()
    storage = FakeStorage()
    uow = FakeUnitOfWork()

    DeleteReportPhotoUseCase(reports, photos, storage, uow).execute(
        user_id, report.id, photo.id
    )

    assert report.photos == []
    assert photos.deleted == [photo.id]
    assert storage.deleted == [photo.storage_key]
    assert uow.committed


def test_create_client_normalizes_blank_phone_to_none():
    class RecordingClients:
        def __init__(self):
            self.added = []

        def add_client(self, client):
            self.added.append(client)

    clients = RecordingClients()
    created = CreateClientUseCase(clients).execute(uuid4(), " Ana ", "   ")
    assert created.name == "Ana"
    assert created.phone is None


def test_pillow_processor_handles_transparent_png_and_rejects_corrupt_bytes():
    png = BytesIO()
    Image.new("RGBA", (20, 20), (0, 128, 0, 0)).save(png, format="PNG")
    processed = PillowImageProcessor().process(BytesIO(png.getvalue()))
    with Image.open(BytesIO(processed)) as result:
        assert result.format == "JPEG"
        assert result.getpixel((0, 0)) == (255, 255, 255)

    with pytest.raises(ValidationError):
        PillowImageProcessor().process(BytesIO(b"\x89PNG\r\n\x1a\ncorrupt"))


def test_admin_authorization_normalizes_mixed_case_allowlist():
    user_id = uuid4()

    class SingleUserRepo:
        def get(self, uid):
            return User(user_id, "admin@example.com", "hash") if uid == user_id else None

    auth = AdminAuthorization(SingleUserRepo(), frozenset({"Admin@Example.COM"}))
    assert auth.is_admin(user_id) is True


def test_gallery_out_of_order_upload_resizes_and_pairs_after_reopen():
    user_id = uuid4()
    client = Client(uuid4(), user_id, "Cliente Galeria")
    report = ServiceReport.create(user_id, client.id, "Paisagismo", "Galeria")
    reports = FakeReports()
    reports.report = report

    class MemoryPhotos:
        def __init__(self):
            self.items = {}

        def add_photo(self, photo):
            self.items[photo.id] = photo

        def delete_photo(self, photo_id):
            self.items.pop(photo_id, None)

    class MemoryStorage:
        def __init__(self):
            self.items = {}

        def save(self, key, content):
            self.items[key] = content

        def read(self, key):
            return self.items[key]

        def delete(self, key):
            self.items.pop(key, None)

    photos = MemoryPhotos()
    storage = MemoryStorage()
    uow = FakeUnitOfWork()
    upload = UploadReportPhotoUseCase(
        reports, photos, storage, PillowImageProcessor(), uow
    )

    def image_bytes(size: tuple[int, int], fmt: str = "JPEG") -> BytesIO:
        buf = BytesIO()
        Image.new("RGB", size, "green").save(buf, format=fmt)
        buf.seek(0)
        return buf

    # Upload out of order: pair 2 after, pair 1 after, pair 1 before, pair 2 before
    upload.execute(user_id, report.id, 2, PhotoStage.AFTER, image_bytes((2000, 1000)))
    upload.execute(user_id, report.id, 1, PhotoStage.AFTER, image_bytes((1000, 2000), "PNG"))
    upload.execute(user_id, report.id, 1, PhotoStage.BEFORE, image_bytes((800, 600)))
    upload.execute(user_id, report.id, 2, PhotoStage.BEFORE, image_bytes((600, 800)))

    assert [pair.pair_index for pair in report.pairs] == [1, 2]
    assert all(pair.is_complete for pair in report.pairs)
    for key, raw in storage.items.items():
        with Image.open(BytesIO(raw)) as saved:
            assert saved.format == "JPEG"
            assert max(saved.size) <= 1280

    report.complete(user_id)
    ReopenReportUseCase(reports, uow).execute(user_id, report.id)
    replaced = upload.execute(
        user_id,
        report.id,
        1,
        PhotoStage.BEFORE,
        image_bytes((1600, 900)),
        caption="Substituída da galeria",
        replace_existing=True,
    )
    assert report.pairs[0].before == replaced
    assert replaced.caption == "Substituída da galeria"
