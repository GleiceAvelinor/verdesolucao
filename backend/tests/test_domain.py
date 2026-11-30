from uuid import uuid4

import pytest

from app.domain.entities import PhotoStage, ReportPhoto, ServiceReport
from app.domain.errors import ForbiddenError, InvalidStateError


def test_report_requires_at_least_one_complete_pair_to_complete():
    user_id, client_id = uuid4(), uuid4()
    report = ServiceReport.create(user_id, client_id, "Poda", "")
    report.add_photo(
        ReportPhoto(uuid4(), report.id, 1, PhotoStage.BEFORE, "before.jpg"), user_id
    )
    with pytest.raises(InvalidStateError):
        report.complete(user_id)
    report.add_photo(
        ReportPhoto(uuid4(), report.id, 1, PhotoStage.AFTER, "after.jpg"), user_id
    )
    report.complete(user_id)
    assert report.status.value == "completed"


def test_report_is_private_to_its_owner():
    report = ServiceReport.create(uuid4(), uuid4(), "Poda", "")
    with pytest.raises(ForbiddenError):
        report.complete(uuid4())


def test_completed_report_can_be_reopened_and_corrected():
    user_id = uuid4()
    report = ServiceReport.create(user_id, uuid4(), "Poda", "Descrição")
    before = ReportPhoto(uuid4(), report.id, 1, PhotoStage.BEFORE, "before.jpg")
    report.add_photo(before, user_id)
    report.add_photo(
        ReportPhoto(uuid4(), report.id, 1, PhotoStage.AFTER, "after.jpg"), user_id
    )
    report.complete(user_id)
    with pytest.raises(InvalidStateError):
        report.update_details(user_id, "Poda corrigida", "Descrição atualizada")

    report.reopen(user_id)
    report.update_details(user_id, "Poda corrigida", "Descrição atualizada")
    report.update_location_label(user_id, "Jardim frontal")
    replacement = ReportPhoto(uuid4(), report.id, 1, PhotoStage.BEFORE, "new-before.jpg")
    replaced = report.replace_photo(replacement, user_id)

    assert replaced == before
    assert report.status.value == "draft"
    assert report.completed_at is None
    assert report.title == "Poda corrigida"
    assert report.description == "Descrição atualizada"
    assert report.location_label == "Jardim frontal"
    assert report.pairs[0].before == replacement


def test_only_owner_can_reopen_completed_report():
    user_id = uuid4()
    report = ServiceReport.create(user_id, uuid4(), "Poda", "")
    report.add_photo(
        ReportPhoto(uuid4(), report.id, 1, PhotoStage.BEFORE, "before.jpg"), user_id
    )
    report.add_photo(
        ReportPhoto(uuid4(), report.id, 1, PhotoStage.AFTER, "after.jpg"), user_id
    )
    report.complete(user_id)

    with pytest.raises(ForbiddenError):
        report.reopen(uuid4())
