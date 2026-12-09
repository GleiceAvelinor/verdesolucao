from typing import Iterator
from uuid import UUID

from app.application.admin_dtos import AdminDashboard, AdminReportRow
from app.application.ports import AdminReportRepository, UserRepository
from app.domain.entities import User
from app.domain.errors import ForbiddenError, NotFoundError


class AdminAuthorization:
    def __init__(self, users: UserRepository, admin_emails: frozenset[str]):
        self.users = users
        self.admin_emails = frozenset(email.strip().lower() for email in admin_emails if email.strip())

    def is_admin(self, user_id: UUID) -> bool:
        user = self.users.get(user_id)
        return user is not None and user.email.lower() in self.admin_emails

    def ensure_admin(self, user_id: UUID) -> None:
        if not self.is_admin(user_id):
            raise ForbiddenError("Acesso restrito a administradores.")


class GetAdminDashboardUseCase:
    def __init__(
        self,
        users: UserRepository,
        admin_reports: AdminReportRepository,
        admin_emails: frozenset[str],
    ):
        self.authorization = AdminAuthorization(users, admin_emails)
        self.admin_reports = admin_reports

    def execute(
        self,
        actor_id: UUID,
        user_id: UUID | None,
        client_id: UUID | None,
        page: int,
        page_size: int,
    ) -> AdminDashboard:
        self.authorization.ensure_admin(actor_id)
        return self.admin_reports.get_admin_dashboard(user_id, client_id, page, page_size)


class ExportAdminReportsUseCase:
    def __init__(
        self,
        users: UserRepository,
        admin_reports: AdminReportRepository,
        admin_emails: frozenset[str],
    ):
        self.authorization = AdminAuthorization(users, admin_emails)
        self.admin_reports = admin_reports

    def execute(
        self, actor_id: UUID, user_id: UUID | None, client_id: UUID | None
    ) -> Iterator[AdminReportRow]:
        self.authorization.ensure_admin(actor_id)
        return self.admin_reports.stream_admin_reports(user_id, client_id)


class ApproveUserUseCase:
    def __init__(self, users: UserRepository, admin_emails: frozenset[str]):
        self.users = users
        self.authorization = AdminAuthorization(users, admin_emails)

    def execute(self, actor_id: UUID, target_user_id: UUID) -> User:
        self.authorization.ensure_admin(actor_id)
        user = self.users.get(target_user_id)
        if user is None:
            raise NotFoundError("Conta não encontrada.")
        if user.is_approved:
            return user
        approved_user = User(
            user.id,
            user.email,
            user.password_hash,
            is_approved=True,
        )
        self.users.add(approved_user)
        return approved_user
