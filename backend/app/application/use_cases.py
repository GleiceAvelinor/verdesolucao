from __future__ import annotations

from typing import BinaryIO
from uuid import UUID, uuid4

from app.application.ports import (
    AccessTokenGateway,
    ClientRepository,
    ImageProcessor,
    NotificationGateway,
    PasswordHasher,
    PdfGenerator,
    PhotoRepository,
    ReportRepository,
    ResetTokenGateway,
    StorageGateway,
    UnitOfWork,
    UserRepository,
)
from app.domain.entities import Client, PhotoStage, ReportPhoto, ReportStatus, ServiceReport, User
from app.domain.errors import AuthenticationError, ForbiddenError, NotFoundError, ValidationError


class RegisterUserUseCase:
    def __init__(
        self,
        users: UserRepository,
        passwords: PasswordHasher,
        auto_approved_emails: frozenset[str] = frozenset(),
    ):
        self.users = users
        self.passwords = passwords
        self.auto_approved_emails = frozenset(email.lower() for email in auto_approved_emails)

    def execute(self, email: str, password: str) -> User:
        email = email.strip().lower()
        if len(password) < 8:
            raise ValidationError("A senha deve ter ao menos 8 caracteres.")
        if self.users.get_by_email(email):
            raise ValidationError("Não foi possível criar a conta com esses dados.")
        user = User(
            uuid4(),
            email,
            self.passwords.hash(password),
            is_approved=email in self.auto_approved_emails,
        )
        self.users.add(user)
        return user


class AuthenticateUserUseCase:
    def __init__(self, users: UserRepository, passwords: PasswordHasher):
        self.users = users
        self.passwords = passwords

    def execute(self, email: str, password: str) -> User:
        user = self.users.get_by_email(email.strip().lower())
        valid = user is not None and self.passwords.verify(user.password_hash, password)
        if not valid or user is None:
            raise AuthenticationError("E-mail ou senha inválidos.")
        if not user.is_approved:
            raise ForbiddenError("Sua conta aguarda aprovação do administrador.")
        return user


class ForgotLoginUseCase:
    def __init__(
        self,
        users: UserRepository,
        notifications: NotificationGateway,
        reset_tokens: ResetTokenGateway,
    ):
        self.users = users
        self.notifications = notifications
        self.reset_tokens = reset_tokens

    def execute(self, email: str) -> None:
        user = self.users.get_by_email(email.strip().lower())
        if user is None:
            return
        token = self.reset_tokens.issue_reset(user.id)
        self.notifications.send_password_reset(user.email, token)


class ResetPasswordUseCase:
    def __init__(
        self, users: UserRepository, passwords: PasswordHasher, reset_tokens: ResetTokenGateway
    ):
        self.users = users
        self.passwords = passwords
        self.reset_tokens = reset_tokens

    def execute(self, token: str, password: str) -> None:
        if len(password) < 8:
            raise ValidationError("A senha deve ter ao menos 8 caracteres.")
        user_id = self.reset_tokens.resolve_reset(token)
        if user_id is None:
            raise ValidationError("Link de recuperação inválido ou expirado.")
        user = self.users.get(user_id)
        if user is None:
            raise ValidationError("Link de recuperação inválido ou expirado.")
        self.users.add(
            User(
                user.id,
                user.email,
                self.passwords.hash(password),
                is_approved=user.is_approved,
            )
        )


_UNSET = object()


class CreateClientUseCase:
    def __init__(self, clients: ClientRepository):
        self.clients = clients

    def execute(self, user_id: UUID, name: str, phone: str | None = None) -> Client:
        name = name.strip()
        if not name or len(name) > 120:
            raise ValidationError("O nome deve ter entre 1 e 120 caracteres.")
        normalized_phone = (phone or "").strip() or None
        if normalized_phone is not None and len(normalized_phone) > 40:
            raise ValidationError("O telefone deve ter no máximo 40 caracteres.")
        client = Client(uuid4(), user_id, name, normalized_phone)
        self.clients.add_client(client)
        return client


class ListClientsUseCase:
    def __init__(self, clients: ClientRepository):
        self.clients = clients

    def execute(self, user_id: UUID) -> list[Client]:
        return self.clients.list_clients_owned(user_id)


class CreateReportUseCase:
    def __init__(self, clients: ClientRepository, reports: ReportRepository):
        self.clients = clients
        self.reports = reports

    def execute(
        self,
        user_id: UUID,
        client_id: UUID,
        title: str,
        description: str,
        location_label: str | None = None,
    ) -> ServiceReport:
        if self.clients.get_client_owned(client_id, user_id) is None:
            raise NotFoundError("Cliente não encontrado.")
        report = ServiceReport.create(
            user_id, client_id, title, description, location_label
        )
        self.reports.add_report(report)
        return report


class UpdateReportDetailsUseCase:
    def __init__(
        self,
        reports: ReportRepository,
        photos: PhotoRepository,
        uow: UnitOfWork,
    ):
        self.reports = reports
        self.photos = photos
        self.uow = uow

    def execute(
        self,
        user_id: UUID,
        report_id: UUID,
        title: str | None,
        description: str | None,
        location_label: str | None | object = _UNSET,
        photo_captions: list[tuple[UUID, str | None]] = (),
    ) -> ServiceReport:
        report = self.reports.get_report_owned(report_id, user_id)
        if report is None:
            raise NotFoundError("Relatório não encontrado.")
        report.update_details(user_id, title, description)
        if location_label is not _UNSET:
            report.update_location_label(user_id, location_label)  # type: ignore[arg-type]
        updated_photos = [
            report.update_photo_caption(user_id, photo_id, caption)
            for photo_id, caption in photo_captions
        ]
        self.reports.save_report(report)
        for photo in updated_photos:
            self.photos.save_photo(photo)
        self.uow.commit()
        return report


class ReopenReportUseCase:
    def __init__(self, reports: ReportRepository, uow: UnitOfWork):
        self.reports = reports
        self.uow = uow

    def execute(self, user_id: UUID, report_id: UUID) -> ServiceReport:
        report = self.reports.get_report_owned(report_id, user_id)
        if report is None:
            raise NotFoundError("Relatório não encontrado.")
        report.reopen(user_id)
        self.reports.save_report(report)
        self.uow.commit()
        return report


class ListReportsUseCase:
    def __init__(self, reports: ReportRepository):
        self.reports = reports

    def execute(self, user_id: UUID) -> list[ServiceReport]:
        return self.reports.list_reports_owned(user_id)


class GetReportDetailsUseCase:
    def __init__(self, reports: ReportRepository):
        self.reports = reports

    def execute(self, user_id: UUID, report_id: UUID) -> ServiceReport:
        report = self.reports.get_report_owned(report_id, user_id)
        if report is None:
            raise NotFoundError("Relatório não encontrado.")
        return report


class UploadReportPhotoUseCase:
    def __init__(
        self,
        reports: ReportRepository,
        photos: PhotoRepository,
        storage: StorageGateway,
        image_processor: ImageProcessor,
        uow: UnitOfWork,
    ):
        self.reports = reports
        self.photos = photos
        self.storage = storage
        self.image_processor = image_processor
        self.uow = uow

    def execute(
        self,
        user_id: UUID,
        report_id: UUID,
        pair_index: int,
        stage: PhotoStage,
        source: BinaryIO,
        caption: str | None = None,
        replace_existing: bool = False,
    ) -> ReportPhoto:
        report = self.reports.get_report_owned(report_id, user_id)
        if report is None:
            raise NotFoundError("Relatório não encontrado.")
        photo = ReportPhoto(
            uuid4(),
            report.id,
            pair_index,
            stage,
            f"photos/{uuid4()}.jpg",
            caption=(caption or "").strip() or None,
        )
        replaced_photo = (
            report.replace_photo(photo, user_id)
            if replace_existing
            else None
        )
        if not replace_existing:
            report.add_photo(photo, user_id)
        content = self.image_processor.process(source)
        saved_in_storage = False
        try:
            self.storage.save(photo.storage_key, content)
            saved_in_storage = True
            if replaced_photo:
                self.photos.delete_photo(replaced_photo.id)
            self.photos.add_photo(photo)
            self.reports.save_report(report)
            self.uow.commit()
        except Exception:
            self.uow.rollback()
            if saved_in_storage:
                try:
                    self.storage.delete(photo.storage_key)
                except Exception:
                    pass
            raise
        if replaced_photo:
            self.storage.delete(replaced_photo.storage_key)
        return photo


class DeleteReportPhotoUseCase:
    def __init__(
        self,
        reports: ReportRepository,
        photos: PhotoRepository,
        storage: StorageGateway,
        uow: UnitOfWork,
    ):
        self.reports = reports
        self.photos = photos
        self.storage = storage
        self.uow = uow

    def execute(self, user_id: UUID, report_id: UUID, photo_id: UUID) -> None:
        report = self.reports.get_report_owned(report_id, user_id)
        if report is None:
            raise NotFoundError("Relatório não encontrado.")
        photo = report.remove_photo(photo_id, user_id)
        try:
            self.photos.delete_photo(photo.id)
            self.uow.commit()
        except Exception:
            self.uow.rollback()
            raise
        self.storage.delete(photo.storage_key)


class GenerateReportPdfUseCase:
    def __init__(
        self,
        reports: ReportRepository,
        clients: ClientRepository,
        storage: StorageGateway,
        pdf_generator: PdfGenerator,
        uow: UnitOfWork,
    ):
        self.reports = reports
        self.clients = clients
        self.storage = storage
        self.pdf_generator = pdf_generator
        self.uow = uow

    def execute(self, user_id: UUID, report_id: UUID) -> bytes:
        report = self.reports.get_report_owned(report_id, user_id)
        if report is None:
            raise NotFoundError("Relatório não encontrado.")
        client = self.clients.get_client_owned(report.client_id, user_id)
        if client is None:
            raise NotFoundError("Cliente não encontrado.")
        report.assert_owned_by(user_id)
        if report.status is ReportStatus.DRAFT:
            report.complete(user_id)
        pdf = self.pdf_generator.generate(report, client, self.storage.read)
        try:
            self.reports.save_report(report)
            self.uow.commit()
        except Exception:
            self.uow.rollback()
            raise
        return pdf
