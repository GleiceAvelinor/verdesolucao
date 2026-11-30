from uuid import uuid4

import pytest

from app.application.use_cases import (
    CreateReportUseCase,
    GenerateReportPdfUseCase,
    ReopenReportUseCase,
)
from app.domain.entities import Client, PhotoStage, ReportPhoto, ServiceReport
from app.domain.errors import NotFoundError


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
    def read(self, key):
        return b"photo"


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
