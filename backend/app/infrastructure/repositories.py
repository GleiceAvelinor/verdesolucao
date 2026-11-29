from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.domain.entities import Client, PhotoStage, ReportPhoto, ReportStatus, ServiceReport, User
from app.infrastructure.models import ClientModel, PhotoModel, ReportModel, UserModel


def to_user(model: UserModel) -> User:
    return User(UUID(model.id), model.email, model.password_hash)


def to_client(model: ClientModel) -> Client:
    return Client(UUID(model.id), UUID(model.user_id), model.name, model.phone)


def to_report(model: ReportModel) -> ServiceReport:
    return ServiceReport(
        id=UUID(model.id),
        user_id=UUID(model.user_id),
        client_id=UUID(model.client_id),
        title=model.title,
        description=model.description,
        status=ReportStatus(model.status),
        created_at=model.created_at,
        completed_at=model.completed_at,
        photos=[
            ReportPhoto(
                UUID(photo.id),
                UUID(photo.report_id),
                photo.pair_index,
                PhotoStage(photo.stage),
                photo.storage_key,
                photo.created_at,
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
            self.session.add(UserModel(id=str(user.id), email=user.email, password_hash=user.password_hash))
        else:
            model.password_hash = user.password_hash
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
                created_at=photo.created_at,
            )
        )
        self.session.flush()

    def save_report(self, report: ServiceReport) -> None:
        model = self.session.get(ReportModel, str(report.id))
        if model is None:
            raise RuntimeError("Report disappeared during update.")
        model.status = report.status.value
        model.completed_at = report.completed_at

    def commit(self) -> None:
        self.session.commit()

    def rollback(self) -> None:
        self.session.rollback()
