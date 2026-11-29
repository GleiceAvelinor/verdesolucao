from uuid import uuid4

from app.application.use_cases import ResetPasswordUseCase
from app.domain.entities import User


class FakeUsers:
    def __init__(self, user: User):
        self.user = user

    def get(self, user_id):
        return self.user if self.user.id == user_id else None

    def add(self, user):
        self.user = user


class FakePasswords:
    def hash(self, password: str) -> str:
        return f"hashed:{password}"


class FakeResetTokens:
    def __init__(self, user_id):
        self.user_id = user_id

    def resolve_reset(self, token: str):
        return self.user_id if token == "valid-token" else None


def test_resetting_password_does_not_authorize_a_pending_account():
    pending_user = User(uuid4(), "pending@example.com", "old-hash", is_approved=False)
    users = FakeUsers(pending_user)

    ResetPasswordUseCase(
        users,
        FakePasswords(),
        FakeResetTokens(pending_user.id),
    ).execute("valid-token", "new-password")

    assert users.user.password_hash == "hashed:new-password"
    assert users.user.is_approved is False
