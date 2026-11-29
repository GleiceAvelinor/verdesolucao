import pytest
from pydantic import ValidationError

from app.infrastructure.config import Settings


def test_production_rejects_ephemeral_defaults():
    with pytest.raises(ValidationError):
        Settings(environment="production")
