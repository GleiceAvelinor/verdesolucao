from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session

from app.infrastructure.database import initialize_database
from app.infrastructure.models import PhotoModel, ReportModel, UserModel


def test_existing_accounts_remain_approved_after_approval_column_migration():
    engine = create_engine("sqlite://")
    user_id = "1c0cfa2d-3eab-4e29-955e-ccbfd8081ead"
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "CREATE TABLE users ("
                    "id VARCHAR(36) PRIMARY KEY, "
                    "email VARCHAR(320) NOT NULL UNIQUE, "
                    "password_hash VARCHAR(255) NOT NULL)"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO users (id, email, password_hash) "
                    "VALUES (:id, :email, :password_hash)"
                ),
                {
                    "id": user_id,
                    "email": "existing@example.com",
                    "password_hash": "hash",
                },
            )
            connection.execute(
                text(
                    "CREATE TABLE reports ("
                    "id VARCHAR(36) PRIMARY KEY, user_id VARCHAR(36), "
                    "client_id VARCHAR(36), title VARCHAR(120), description TEXT, "
                    "status VARCHAR(20), created_at DATETIME, completed_at DATETIME)"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO reports "
                    "(id, user_id, client_id, title, description, status, created_at) "
                    "VALUES ('report-id', :user_id, 'client-id', 'Title', '', 'draft', "
                    "'2026-01-01 00:00:00')"
                ),
                {"user_id": user_id},
            )
            connection.execute(
                text(
                    "CREATE TABLE photos ("
                    "id VARCHAR(36) PRIMARY KEY, report_id VARCHAR(36), "
                    "pair_index INTEGER, stage VARCHAR(10), storage_key VARCHAR(500), "
                    "created_at DATETIME)"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO photos "
                    "(id, report_id, pair_index, stage, storage_key, created_at) "
                    "VALUES ('photo-id', 'report-id', 1, 'before', 'before.jpg', "
                    "'2026-01-01 00:00:00')"
                )
            )

        initialize_database(engine)

        with Session(engine) as session:
            existing_user = session.get(UserModel, user_id)
            assert existing_user is not None
            assert existing_user.is_approved is True
            existing_report = session.get(ReportModel, "report-id")
            existing_photo = session.get(PhotoModel, "photo-id")
            assert existing_report is not None
            assert existing_report.location_label is None
            assert existing_photo is not None
            assert existing_photo.caption is None
        assert "location_label" in {
            column["name"] for column in inspect(engine).get_columns("reports")
        }
        assert "caption" in {
            column["name"] for column in inspect(engine).get_columns("photos")
        }
    finally:
        engine.dispose()
