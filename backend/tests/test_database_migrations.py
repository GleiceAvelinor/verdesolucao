from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.infrastructure.database import initialize_database
from app.infrastructure.models import UserModel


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

        initialize_database(engine)

        with Session(engine) as session:
            existing_user = session.get(UserModel, user_id)
            assert existing_user is not None
            assert existing_user.is_approved is True
    finally:
        engine.dispose()
