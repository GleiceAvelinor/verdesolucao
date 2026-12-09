from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.application.admin_dtos import (
    AdminClientRow,
    AdminDashboard,
    AdminReportRow,
    AdminStats,
    AdminUserRow,
)
from app.domain.entities import Client, PhotoStage, ReportPhoto, ReportStatus, ServiceReport, User
from app.infrastructure.models import ClientModel, PhotoModel, ReportModel, UserModel


def to_user(model: UserModel) -> User:
    return User(
        UUID(model.id),
        model.email,
        model.password_hash,
        is_approved=model.is_approved,
    )


def to_client(model: ClientModel) -> Client:
    return Client(UUID(model.id), UUID(model.user_id), model.name, model.phone)


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _ensure_optional_utc(value: datetime | None) -> datetime | None:
    return _ensure_utc(value) if value is not None else None


def to_report(model: ReportModel) -> ServiceReport:
    return ServiceReport(
        id=UUID(model.id),
        user_id=UUID(model.user_id),
        client_id=UUID(model.client_id),
        title=model.title,
        description=model.description,
        status=ReportStatus(model.status),
        created_at=_ensure_utc(model.created_at),
        completed_at=_ensure_optional_utc(model.completed_at),
        location_label=model.location_label,
        photos=[
            ReportPhoto(
                UUID(photo.id),
                UUID(photo.report_id),
                photo.pair_index,
                PhotoStage(photo.stage),
                photo.storage_key,
                _ensure_utc(photo.created_at),
                photo.caption,
            )
            for photo in model.photos
        ],
    )


class Repositories:
    def __init__(self, session: Session):
        self.session = session

    def get_by_email(self, email: str) -> User | None:
        model = self.session.scalar(select(UserModel).where(UserModel.email == email))
        return to_user(model) if model else None

    def get(self, user_id: UUID) -> User | None:
        model = self.session.get(UserModel, str(user_id))
        return to_user(model) if model else None

    def add(self, user: User) -> None:
        model = self.session.get(UserModel, str(user.id))
        if model is None:
            self.session.add(
                UserModel(
                    id=str(user.id),
                    email=user.email,
                    password_hash=user.password_hash,
                    is_approved=user.is_approved,
                )
            )
        else:
            model.password_hash = user.password_hash
            model.is_approved = user.is_approved
        self.session.flush()

    def add_client(self, client: Client) -> None:
        self.session.add(
            ClientModel(
                id=str(client.id),
                user_id=str(client.user_id),
                name=client.name,
                phone=client.phone,
            )
        )
        self.session.flush()

    def get_client_owned(self, client_id: UUID, user_id: UUID) -> Client | None:
        model = self.session.scalar(
            select(ClientModel).where(
                ClientModel.id == str(client_id), ClientModel.user_id == str(user_id)
            )
        )
        return to_client(model) if model else None

    def list_clients_owned(self, user_id: UUID) -> list[Client]:
        models = self.session.scalars(
            select(ClientModel).where(ClientModel.user_id == str(user_id)).order_by(ClientModel.name)
        ).all()
        return [to_client(model) for model in models]

    def add_report(self, report: ServiceReport) -> None:
        self.session.add(
            ReportModel(
                id=str(report.id),
                user_id=str(report.user_id),
                client_id=str(report.client_id),
                title=report.title,
                description=report.description,
                status=report.status.value,
                created_at=report.created_at,
                completed_at=report.completed_at,
                location_label=report.location_label,
            )
        )
        self.session.flush()

    def get_report_owned(self, report_id: UUID, user_id: UUID) -> ServiceReport | None:
        model = self.session.scalar(
            select(ReportModel)
            .options(selectinload(ReportModel.photos))
            .where(ReportModel.id == str(report_id), ReportModel.user_id == str(user_id))
        )
        return to_report(model) if model else None

    def list_reports_owned(self, user_id: UUID) -> list[ServiceReport]:
        models = self.session.scalars(
            select(ReportModel)
            .options(selectinload(ReportModel.photos))
            .where(ReportModel.user_id == str(user_id))
            .order_by(ReportModel.created_at.desc())
        ).all()
        return [to_report(model) for model in models]

    def add_photo(self, photo: ReportPhoto) -> None:
        self.session.add(
            PhotoModel(
                id=str(photo.id),
                report_id=str(photo.report_id),
                pair_index=photo.pair_index,
                stage=photo.stage.value,
                storage_key=photo.storage_key,
                caption=photo.caption,
                created_at=photo.created_at,
            )
        )
        self.session.flush()

    def save_photo(self, photo: ReportPhoto) -> None:
        model = self.session.get(PhotoModel, str(photo.id))
        if model is None:
            raise RuntimeError("Photo disappeared during update.")
        model.caption = photo.caption

    def delete_photo(self, photo_id: UUID) -> None:
        model = self.session.get(PhotoModel, str(photo_id))
        if model is None:
            raise RuntimeError("Photo disappeared before deletion.")
        self.session.delete(model)

    def save_report(self, report: ServiceReport) -> None:
        model = self.session.get(ReportModel, str(report.id))
        if model is None:
            raise RuntimeError("Report disappeared during update.")
        model.title = report.title
        model.description = report.description
        model.location_label = report.location_label
        model.status = report.status.value
        model.completed_at = report.completed_at

    def commit(self) -> None:
        self.session.commit()

    def rollback(self) -> None:
        self.session.rollback()

    def get_admin_dashboard(
        self,
        user_id: UUID | None,
        client_id: UUID | None,
        page: int,
        page_size: int,
    ) -> AdminDashboard:
        report_filters = self._admin_report_filters(user_id, client_id)
        total_users = self.session.scalar(select(func.count(UserModel.id))) or 0
        stats = AdminStats(
            users=total_users or 0,
            pending_users=self.session.scalar(
                select(func.count(UserModel.id)).where(UserModel.is_approved.is_(False))
            )
            or 0,
            clients=self.session.scalar(select(func.count(ClientModel.id))) or 0,
            reports=self.session.scalar(select(func.count(ReportModel.id))) or 0,
            drafts=self.session.scalar(
                select(func.count(ReportModel.id)).where(ReportModel.status == "draft")
            )
            or 0,
            completed=self.session.scalar(
                select(func.count(ReportModel.id)).where(ReportModel.status == "completed")
            )
            or 0,
        )

        client_counts = (
            select(ClientModel.user_id, func.count(ClientModel.id).label("client_count"))
            .group_by(ClientModel.user_id)
            .subquery()
        )
        report_counts = (
            select(ReportModel.user_id, func.count(ReportModel.id).label("report_count"))
            .group_by(ReportModel.user_id)
            .subquery()
        )
        user_rows = self.session.execute(
            select(
                UserModel.id,
                UserModel.email,
                UserModel.is_approved,
                func.coalesce(client_counts.c.client_count, 0),
                func.coalesce(report_counts.c.report_count, 0),
            )
            .outerjoin(client_counts, client_counts.c.user_id == UserModel.id)
            .outerjoin(report_counts, report_counts.c.user_id == UserModel.id)
            .order_by(UserModel.email)
        ).all()
        users = [
            AdminUserRow(UUID(row[0]), row[1], row[2], row[3], row[4])
            for row in user_rows
        ]

        client_rows = self.session.execute(
            select(
                ClientModel.id,
                ClientModel.user_id,
                UserModel.email,
                ClientModel.name,
                ClientModel.phone,
                func.count(ReportModel.id),
            )
            .join(UserModel, UserModel.id == ClientModel.user_id)
            .outerjoin(ReportModel, ReportModel.client_id == ClientModel.id)
            .group_by(
                ClientModel.id,
                ClientModel.user_id,
                UserModel.email,
                ClientModel.name,
                ClientModel.phone,
            )
            .order_by(ClientModel.name)
        ).all()
        clients = [
            AdminClientRow(
                UUID(row[0]), UUID(row[1]), row[2], row[3], row[4], row[5]
            )
            for row in client_rows
        ]

        total_reports = self.session.scalar(
            select(func.count(ReportModel.id)).where(*report_filters)
        ) or 0
        report_statement = self._admin_report_statement(report_filters).offset(
            (page - 1) * page_size
        ).limit(page_size)
        reports = [
            self._to_admin_report(row)
            for row in self.session.execute(report_statement).all()
        ]
        return AdminDashboard(stats, users, clients, reports, total_reports, page, page_size)

    def stream_admin_reports(
        self, user_id: UUID | None, client_id: UUID | None
    ):
        statement = self._admin_report_statement(
            self._admin_report_filters(user_id, client_id)
        ).execution_options(yield_per=250)
        for row in self.session.execute(statement):
            yield self._to_admin_report(row)

    @staticmethod
    def _admin_report_filters(user_id: UUID | None, client_id: UUID | None):
        filters = []
        if user_id is not None:
            filters.append(ReportModel.user_id == str(user_id))
        if client_id is not None:
            filters.append(ReportModel.client_id == str(client_id))
        return filters

    @staticmethod
    def _admin_report_statement(filters):
        return (
            select(
                ReportModel.id,
                ReportModel.user_id,
                UserModel.email,
                ReportModel.client_id,
                ClientModel.name,
                ClientModel.phone,
                ReportModel.title,
                ReportModel.description,
                ReportModel.status,
                ReportModel.created_at,
                ReportModel.completed_at,
                func.count(PhotoModel.id),
            )
            .join(UserModel, UserModel.id == ReportModel.user_id)
            .join(ClientModel, ClientModel.id == ReportModel.client_id)
            .outerjoin(PhotoModel, PhotoModel.report_id == ReportModel.id)
            .where(*filters)
            .group_by(
                ReportModel.id,
                ReportModel.user_id,
                UserModel.email,
                ReportModel.client_id,
                ClientModel.name,
                ClientModel.phone,
                ReportModel.title,
                ReportModel.description,
                ReportModel.status,
                ReportModel.created_at,
                ReportModel.completed_at,
            )
            .order_by(ReportModel.created_at.desc(), ReportModel.id.desc())
        )

    @staticmethod
    def _to_admin_report(row) -> AdminReportRow:
        return AdminReportRow(
            UUID(row[0]),
            UUID(row[1]),
            row[2],
            UUID(row[3]),
            row[4],
            row[5],
            row[6],
            row[7],
            row[8],
            _ensure_utc(row[9]),
            _ensure_optional_utc(row[10]),
            row[11],
        )
