from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from enum import StrEnum
from uuid import UUID, uuid4

from app.domain.errors import (
    ForbiddenError,
    InvalidStateError,
    NotFoundError,
    ValidationError,
)


class PhotoStage(StrEnum):
    BEFORE = "before"
    AFTER = "after"


class ReportStatus(StrEnum):
    DRAFT = "draft"
    COMPLETED = "completed"


def _normalize_report_details(title: str, description: str) -> tuple[str, str]:
    title = title.strip()
    description = description.strip()
    if not title:
        raise ValidationError("O título do serviço é obrigatório.")
    if len(title) > 120:
        raise ValidationError("O título deve ter no máximo 120 caracteres.")
    if len(description) > 2000:
        raise ValidationError("A descrição deve ter no máximo 2000 caracteres.")
    return title, description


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
    caption: str | None = None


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
    location_label: str | None = None

    @classmethod
    def create(
        cls,
        user_id: UUID,
        client_id: UUID,
        title: str,
        description: str,
        location_label: str | None = None,
    ) -> ServiceReport:
        title, description = _normalize_report_details(title, description)
        location_label = (location_label or "").strip() or None
        if location_label is not None and len(location_label) > 160:
            raise ValidationError("O local deve ter no máximo 160 caracteres.")
        return cls(
            uuid4(),
            user_id,
            client_id,
            title,
            description,
            location_label=location_label,
        )

    def assert_owned_by(self, user_id: UUID) -> None:
        if self.user_id != user_id:
            raise ForbiddenError("Você não tem acesso a este relatório.")

    def add_photo(self, photo: ReportPhoto, user_id: UUID) -> None:
        self._assert_editable(user_id)
        self._validate_photo(photo)
        if any(
            item.pair_index == photo.pair_index and item.stage == photo.stage
            for item in self.photos
        ):
            raise ValidationError("Esta etapa do par já possui uma foto.")
        self.photos.append(photo)

    def replace_photo(self, photo: ReportPhoto, user_id: UUID) -> ReportPhoto:
        self._assert_editable(user_id)
        self._validate_photo(photo)
        for index, existing in enumerate(self.photos):
            if existing.pair_index == photo.pair_index and existing.stage == photo.stage:
                self.photos[index] = photo
                return existing
        raise ValidationError("Não existe uma foto nesta etapa para substituir.")

    def remove_photo(self, photo_id: UUID, user_id: UUID) -> ReportPhoto:
        self._assert_editable(user_id)
        for index, photo in enumerate(self.photos):
            if photo.id == photo_id:
                return self.photos.pop(index)
        raise NotFoundError("Foto não encontrada neste relatório.")

    def update_details(
        self,
        user_id: UUID,
        title: str | None,
        description: str | None,
    ) -> None:
        self._assert_editable(user_id)
        normalized_title = self.title if title is None else title.strip()
        normalized_description = (
            self.description if description is None else description.strip()
        )
        self.title, self.description = _normalize_report_details(
            normalized_title, normalized_description
        )

    def reopen(self, user_id: UUID) -> None:
        self.assert_owned_by(user_id)
        if self.status is not ReportStatus.COMPLETED:
            raise InvalidStateError("Somente relatórios concluídos podem ser reabertos.")
        self.status = ReportStatus.DRAFT
        self.completed_at = None

    def _assert_editable(self, user_id: UUID) -> None:
        self.assert_owned_by(user_id)
        if self.status is not ReportStatus.DRAFT:
            raise InvalidStateError("Reabra o relatório antes de alterá-lo.")

    def _validate_photo(self, photo: ReportPhoto) -> None:
        if photo.report_id != self.id:
            raise ValidationError("A foto não pertence a este relatório.")
        if photo.pair_index < 1:
            raise ValidationError("O índice do par deve ser maior que zero.")
        if photo.caption is not None and len(photo.caption) > 240:
            raise ValidationError("A legenda deve ter no máximo 240 caracteres.")

    def update_location_label(self, user_id: UUID, location_label: str | None) -> None:
        self._assert_editable(user_id)
        normalized = (location_label or "").strip() or None
        if normalized is not None and len(normalized) > 160:
            raise ValidationError("O local deve ter no máximo 160 caracteres.")
        self.location_label = normalized

    def update_photo_caption(
        self, user_id: UUID, photo_id: UUID, caption: str | None
    ) -> ReportPhoto:
        self._assert_editable(user_id)
        normalized = (caption or "").strip() or None
        if normalized is not None and len(normalized) > 240:
            raise ValidationError("A legenda deve ter no máximo 240 caracteres.")
        for index, photo in enumerate(self.photos):
            if photo.id == photo_id:
                updated_photo = replace(photo, caption=normalized)
                self.photos[index] = updated_photo
                return updated_photo
        raise ValidationError("A foto não pertence a este relatório.")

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
