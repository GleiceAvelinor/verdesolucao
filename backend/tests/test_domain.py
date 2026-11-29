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
