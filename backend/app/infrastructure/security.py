from datetime import datetime, timedelta, timezone
from uuid import UUID

import jwt
from argon2 import PasswordHasher as Argon2Hasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.application.ports import AccessTokenGateway, PasswordHasher, ResetTokenGateway
from app.infrastructure.config import settings


class Argon2PasswordHasher(PasswordHasher):
    def __init__(self):
        self.hasher = Argon2Hasher()

    def hash(self, password: str) -> str:
        return self.hasher.hash(password)

    def verify(self, encoded: str, password: str) -> bool:
        try:
            return self.hasher.verify(encoded, password)
        except (VerifyMismatchError, InvalidHashError):
            return False


class JwtTokenGateway(AccessTokenGateway, ResetTokenGateway):
    def issue_reset(self, user_id: UUID) -> str:
        return jwt.encode(
            {
                "sub": str(user_id),
                "purpose": "password_reset",
                "exp": datetime.now(timezone.utc) + timedelta(minutes=20),
            },
            settings.reset_secret,
            algorithm="HS256",
        )

    def resolve_reset(self, token: str) -> UUID | None:
        try:
            claims = jwt.decode(token, settings.reset_secret, algorithms=["HS256"])
            if claims.get("purpose") != "password_reset":
                return None
            return UUID(claims["sub"])
        except (jwt.PyJWTError, ValueError, KeyError):
            return None

    def issue_access(self, user_id: UUID) -> str:
        return jwt.encode(
            {
                "sub": str(user_id),
                "purpose": "access",
                "exp": datetime.now(timezone.utc) + timedelta(hours=12),
            },
            settings.jwt_secret,
            algorithm="HS256",
        )

    def resolve_access(self, token: str) -> UUID | None:
        try:
            claims = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
            if claims.get("purpose") != "access":
                return None
            return UUID(claims["sub"])
        except (jwt.PyJWTError, ValueError, KeyError):
            return None


security = Argon2PasswordHasher()
tokens = JwtTokenGateway()
