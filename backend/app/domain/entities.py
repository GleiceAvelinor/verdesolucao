from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from uuid import UUID, uuid4

from app.domain.errors import ForbiddenError, InvalidStateError, ValidationError


class PhotoStage(StrEnum):
    BEFORE = "before"
    AFTER = "after"


class ReportStatus(StrEnum):
    DRAFT = "draft"
    COMPLETED = "completed"


@dataclass(frozen=True)
class User:
    id: UUID
    email: str
    password_hash: str
    is_approved: bool = True


@dataclass(frozen=True)
class Client:
    id: UUID
    user_id: UUID
    name: str
    phone: str | None = None


@dataclass(frozen=True)
class ReportPhoto:
    id: UUID
    report_id: UUID
    pair_index: int
    stage: PhotoStage
    storage_key: str
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass(frozen=True)
class ReportPair:
    pair_index: int
    before: ReportPhoto | None
    after: ReportPhoto | None

    @property
    def is_complete(self) -> bool:
        return self.before is not None and self.after is not None


@dataclass
class ServiceReport:
    id: UUID
    user_id: UUID
    client_id: UUID
    title: str
    description: str
    status: ReportStatus = ReportStatus.DRAFT
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: datetime | None = None
    photos: list[ReportPhoto] = field(default_factory=list)

    @classmethod
    def create(
        cls, user_id: UUID, client_id: UUID, title: str, description: str
    ) -> ServiceReport:
        title = title.strip()
        description = description.strip()
        if not title:
            raise ValidationError("O título do serviço é obrigatório.")
        if len(title) > 120:
            raise ValidationError("O título deve ter no máximo 120 caracteres.")
        if len(description) > 2000:
            raise ValidationError("A descrição deve ter no máximo 2000 caracteres.")
        return cls(uuid4(), user_id, client_id, title, description)

    def assert_owned_by(self, user_id: UUID) -> None:
        if self.user_id != user_id:
            raise ForbiddenError("Você não tem acesso a este relatório.")

    def add_photo(self, photo: ReportPhoto, user_id: UUID) -> None:
        self.assert_owned_by(user_id)
        if self.status is not ReportStatus.DRAFT:
            raise InvalidStateError("Não é possível alterar um relatório concluído.")
        if photo.report_id != self.id:
            raise ValidationError("A foto não pertence a este relatório.")
        if photo.pair_index < 1:
            raise ValidationError("O índice do par deve ser maior que zero.")
        if any(
            item.pair_index == photo.pair_index and item.stage == photo.stage
            for item in self.photos
        ):
            raise ValidationError("Esta etapa do par já possui uma foto.")
        self.photos.append(photo)

    @property
    def pairs(self) -> list[ReportPair]:
        indices = sorted({photo.pair_index for photo in self.photos})
        return [
            ReportPair(
                pair_index=index,
                before=next(
                    (p for p in self.photos if p.pair_index == index and p.stage == PhotoStage.BEFORE),
                    None,
                ),
                after=next(
                    (p for p in self.photos if p.pair_index == index and p.stage == PhotoStage.AFTER),
                    None,
                ),
            )
            for index in indices
        ]

    def complete(self, user_id: UUID) -> None:
        self.assert_owned_by(user_id)
        if self.status is not ReportStatus.DRAFT:
            raise InvalidStateError("O relatório já foi concluído.")
        if not any(pair.is_complete for pair in self.pairs):
            raise InvalidStateError(
                "Adicione ao menos um par completo de fotos Antes e Depois para gerar o PDF."
            )
        self.status = ReportStatus.COMPLETED
        self.completed_at = datetime.now(timezone.utc)
