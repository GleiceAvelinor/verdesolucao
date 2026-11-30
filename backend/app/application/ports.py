from __future__ import annotations

from abc import ABC, abstractmethod
from typing import BinaryIO, Callable, Iterator
from uuid import UUID

from app.application.admin_dtos import AdminDashboard, AdminReportRow
from app.domain.entities import Client, ReportPhoto, ServiceReport, User


class UserRepository(ABC):
    @abstractmethod
    def get_by_email(self, email: str) -> User | None: ...

    @abstractmethod
    def get(self, user_id: UUID) -> User | None: ...

    @abstractmethod
    def add(self, user: User) -> None: ...


class ClientRepository(ABC):
    @abstractmethod
    def add_client(self, client: Client) -> None: ...

    @abstractmethod
    def get_client_owned(self, client_id: UUID, user_id: UUID) -> Client | None: ...

    @abstractmethod
    def list_clients_owned(self, user_id: UUID) -> list[Client]: ...


class ReportRepository(ABC):
    @abstractmethod
    def add_report(self, report: ServiceReport) -> None: ...

    @abstractmethod
    def get_report_owned(self, report_id: UUID, user_id: UUID) -> ServiceReport | None: ...

    @abstractmethod
    def list_reports_owned(self, user_id: UUID) -> list[ServiceReport]: ...

    @abstractmethod
    def save_report(self, report: ServiceReport) -> None: ...


class AdminReportRepository(ABC):
    @abstractmethod
    def get_admin_dashboard(
        self,
        user_id: UUID | None,
        client_id: UUID | None,
        page: int,
        page_size: int,
    ) -> AdminDashboard: ...

    @abstractmethod
    def stream_admin_reports(
        self, user_id: UUID | None, client_id: UUID | None
    ) -> Iterator[AdminReportRow]: ...


class PhotoRepository(ABC):
    @abstractmethod
    def add_photo(self, photo: ReportPhoto) -> None: ...

    @abstractmethod
    def delete_photo(self, photo_id: UUID) -> None: ...

    @abstractmethod
    def save_photo(self, photo: ReportPhoto) -> None: ...


class StorageGateway(ABC):
    @abstractmethod
    def save(self, key: str, content: bytes) -> None: ...

    @abstractmethod
    def read(self, key: str) -> bytes: ...

    @abstractmethod
    def delete(self, key: str) -> None: ...


class ImageProcessor(ABC):
    @abstractmethod
    def process(self, source: BinaryIO) -> bytes: ...


class PdfGenerator(ABC):
    @abstractmethod
    def generate(
        self, report: ServiceReport, client: Client, read_photo: Callable[[str], bytes]
    ) -> bytes: ...


class NotificationGateway(ABC):
    @abstractmethod
    def send_password_reset(self, email: str, token: str) -> None: ...


class PasswordHasher(ABC):
    @abstractmethod
    def hash(self, password: str) -> str: ...

    @abstractmethod
    def verify(self, encoded: str, password: str) -> bool: ...


class ResetTokenGateway(ABC):
    @abstractmethod
    def issue_reset(self, user_id: UUID) -> str: ...

    @abstractmethod
    def resolve_reset(self, token: str) -> UUID | None: ...


class AccessTokenGateway(ABC):
    @abstractmethod
    def issue_access(self, user_id: UUID) -> str: ...

    @abstractmethod
    def resolve_access(self, token: str) -> UUID | None: ...


class UnitOfWork(ABC):
    reports: ReportRepository
    photos: PhotoRepository

    @abstractmethod
    def commit(self) -> None: ...

    @abstractmethod
    def rollback(self) -> None: ...
