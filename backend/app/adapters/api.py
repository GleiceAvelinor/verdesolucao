from __future__ import annotations

import csv
import logging
from datetime import datetime
from io import StringIO
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.adapters.security import SecurityHeadersMiddleware
from app.application.admin_use_cases import (
    AdminAuthorization,
    ApproveUserUseCase,
    ExportAdminReportsUseCase,
    GetAdminDashboardUseCase,
)
from app.application.use_cases import (
    _UNSET,
    AuthenticateUserUseCase,
    CreateClientUseCase,
    CreateReportUseCase,
    DeleteReportPhotoUseCase,
    ForgotLoginUseCase,
    GenerateReportPdfUseCase,
    GetReportDetailsUseCase,
    ListClientsUseCase,
    ListReportsUseCase,
    RegisterUserUseCase,
    ResetPasswordUseCase,
    ReopenReportUseCase,
    UpdateReportDetailsUseCase,
    UploadReportPhotoUseCase,
)
from app.domain.entities import PhotoStage, ReportStatus
from app.domain.errors import (
    AuthenticationError,
    DomainError,
    ForbiddenError,
    NotFoundError,
    ValidationError,
)
from app.infrastructure.config import settings
from app.infrastructure.database import SessionLocal, initialize_database
from app.infrastructure.media import PillowImageProcessor, ReportLabPdfGenerator, storage
from app.infrastructure.notifications import ConsoleNotifications, ResendNotifications
from app.infrastructure.repositories import Repositories
from app.infrastructure.security import security, tokens

initialize_database()
logger = logging.getLogger(__name__)
app = FastAPI(title="AVEROTech Soluções — Relatórios de Campo", version="0.1.0")


class InternalErrorMiddleware:
    def __init__(self, asgi_app):
        self.asgi_app = asgi_app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.asgi_app(scope, receive, send)
            return
        response_started = False

        async def send_wrapper(message):
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.asgi_app(scope, receive, send_wrapper)
        except Exception as exc:
            logger.exception("Unhandled error on %s %s", scope.get("method"), scope.get("path"), exc_info=exc)
            if response_started:
                raise
            response = JSONResponse(
                status_code=500,
                content={"detail": "Erro interno no servidor ao processar a solicitação."},
            )
            await response(scope, receive, send)


app.add_middleware(InternalErrorMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origin_allowlist),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
app.add_middleware(
    SecurityHeadersMiddleware,
    enforce_https=settings.environment.lower() == "production",
)

router = APIRouter(prefix="/api")


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class ForgotRequest(BaseModel):
    email: EmailStr


class ResetRequest(BaseModel):
    token: str
    password: str = Field(min_length=8, max_length=128)


class ClientInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    phone: str | None = Field(default=None, max_length=40)


class ReportInput(BaseModel):
    client_id: UUID
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    location_label: str | None = Field(default=None, max_length=160)


class ReportPhotoCaptionInput(BaseModel):
    id: UUID
    caption: str | None = Field(default=None, max_length=240)


class ReportUpdateInput(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    location_label: str | None = Field(default=None, max_length=160)
    photos: list[ReportPhotoCaptionInput] = Field(default_factory=list, max_length=100)


class ReportPhotoOutput(BaseModel):
    id: UUID
    caption: str | None


class ReportPairOutput(BaseModel):
    pair_index: int
    before: ReportPhotoOutput | None
    after: ReportPhotoOutput | None
    complete: bool


class ReportOutput(BaseModel):
    id: UUID
    client_id: UUID
    title: str
    description: str
    location_label: str | None
    status: ReportStatus
    created_at: datetime
    completed_at: datetime | None
    pairs: list[ReportPairOutput]


class UploadedPhotoOutput(BaseModel):
    id: UUID
    pair_index: int
    stage: PhotoStage
    caption: str | None


def get_session():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


SessionDep = Annotated[Session, Depends(get_session)]


def get_current_user_id(authorization: str | None = None) -> UUID:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Autenticação necessária.")
    token = authorization.removeprefix("Bearer ").strip()
    user_id = tokens.resolve_access(token)
    if user_id is None:
        raise HTTPException(status_code=401, detail="Sessão inválida ou expirada.")
    return user_id


from fastapi import Header


def authenticated_user_id(authorization: Annotated[str | None, Header()] = None) -> UUID:
    return get_current_user_id(authorization)


UserIdDep = Annotated[UUID, Depends(authenticated_user_id)]


def repositories(session: Session) -> Repositories:
    return Repositories(session)


def error_response(error: DomainError) -> HTTPException:
    if isinstance(error, AuthenticationError):
        return HTTPException(status_code=401, detail=str(error))
    if isinstance(error, ForbiddenError):
        return HTTPException(status_code=403, detail=str(error))
    if isinstance(error, NotFoundError):
        return HTTPException(status_code=404, detail=str(error))
    if isinstance(error, ValidationError):
        return HTTPException(status_code=422, detail=str(error))
    return HTTPException(status_code=409, detail=str(error))


def user_output(user) -> dict:
    return {
        "access_token": tokens.issue_access(user.id),
        "token_type": "bearer",
        "user": {"email": user.email},
    }


def admin_user_output(user_id: UUID, session: Session) -> dict:
    repo = repositories(session)
    user = repo.get(user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Sessão inválida ou expirada.")
    is_admin = AdminAuthorization(
        repo, settings.admin_email_allowlist
    ).is_admin(user_id)
    return {"id": str(user.id), "email": user.email, "is_admin": is_admin}


def client_output(client) -> dict:
    return {"id": str(client.id), "name": client.name, "phone": client.phone}


def report_output(report) -> dict:
    return {
        "id": str(report.id),
        "client_id": str(report.client_id),
        "title": report.title,
        "description": report.description,
        "location_label": report.location_label,
        "status": report.status.value,
        "created_at": report.created_at.isoformat(),
        "completed_at": report.completed_at.isoformat() if report.completed_at else None,
        "pairs": [
            {
                "pair_index": pair.pair_index,
                "before": (
                    {"id": str(pair.before.id), "caption": pair.before.caption}
                    if pair.before
                    else None
                ),
                "after": (
                    {"id": str(pair.after.id), "caption": pair.after.caption}
                    if pair.after
                    else None
                ),
                "complete": pair.is_complete,
            }
            for pair in report.pairs
        ],
    }


@router.post("/auth/register", status_code=201)
def register(payload: Credentials, session: SessionDep):
    repo = repositories(session)
    try:
        user = RegisterUserUseCase(
            repo, security, settings.admin_email_allowlist
        ).execute(payload.email, payload.password)
        session.commit()
        message = (
            "Conta administrativa liberada. Faça login."
            if user.is_approved
            else "Cadastro recebido. Aguarde a aprovação do administrador para acessar."
        )
        return {"message": message}
    except DomainError as error:
        session.rollback()
        raise error_response(error) from error


@router.post("/auth/login")
def login(payload: Credentials, session: SessionDep):
    try:
        user = AuthenticateUserUseCase(repositories(session), security).execute(
            payload.email, payload.password
        )
        return user_output(user)
    except DomainError as error:
        raise error_response(error) from error


@router.get("/auth/me")
def current_user(user_id: UserIdDep, session: SessionDep):
    return admin_user_output(user_id, session)


@router.post("/auth/forgot")
def forgot(payload: ForgotRequest, session: SessionDep):
    notifications = (
        ResendNotifications()
        if settings.resend_api_key and settings.email_from
        else ConsoleNotifications()
    )
    ForgotLoginUseCase(repositories(session), notifications, tokens).execute(payload.email)
    return {"message": "Se o e-mail estiver cadastrado, enviaremos as instruções de recuperação."}


@router.post("/auth/reset")
def reset(payload: ResetRequest, session: SessionDep):
    try:
        ResetPasswordUseCase(repositories(session), security, tokens).execute(payload.token, payload.password)
        session.commit()
    except DomainError as error:
        session.rollback()
        raise error_response(error) from error
    return {"message": "Senha atualizada. Faça login novamente."}


@router.get("/clients")
def list_clients(user_id: UserIdDep, session: SessionDep):
    return [client_output(item) for item in ListClientsUseCase(repositories(session)).execute(user_id)]


@router.post("/clients", status_code=201)
def create_client(payload: ClientInput, user_id: UserIdDep, session: SessionDep):
    try:
        client = CreateClientUseCase(repositories(session)).execute(
            user_id, payload.name, payload.phone
        )
        session.commit()
        return client_output(client)
    except DomainError as error:
        session.rollback()
        raise error_response(error) from error


@router.get("/reports", response_model=list[ReportOutput])
def list_reports(user_id: UserIdDep, session: SessionDep):
    return [report_output(item) for item in ListReportsUseCase(repositories(session)).execute(user_id)]


@router.post("/reports", status_code=201, response_model=ReportOutput)
def create_report(payload: ReportInput, user_id: UserIdDep, session: SessionDep):
    repo = repositories(session)
    try:
        report = CreateReportUseCase(repo, repo).execute(
            user_id,
            payload.client_id,
            payload.title,
            payload.description,
            payload.location_label,
        )
        session.commit()
        return report_output(report)
    except DomainError as error:
        session.rollback()
        raise error_response(error) from error


@router.get("/reports/{report_id}", response_model=ReportOutput)
def report_details(report_id: UUID, user_id: UserIdDep, session: SessionDep):
    try:
        return report_output(
            GetReportDetailsUseCase(repositories(session)).execute(user_id, report_id)
        )
    except DomainError as error:
        raise error_response(error) from error


@router.post("/reports/{report_id}/reopen", response_model=ReportOutput)
def reopen_report(report_id: UUID, user_id: UserIdDep, session: SessionDep):
    repo = repositories(session)
    try:
        report = ReopenReportUseCase(repo, repo).execute(user_id, report_id)
        return report_output(report)
    except DomainError as error:
        session.rollback()
        raise error_response(error) from error


@router.patch("/reports/{report_id}", response_model=ReportOutput)
def update_report(
    report_id: UUID,
    payload: ReportUpdateInput,
    user_id: UserIdDep,
    session: SessionDep,
):
    repo = repositories(session)
    location_label = (
        payload.location_label
        if "location_label" in payload.model_fields_set
        else _UNSET
    )
    try:
        report = UpdateReportDetailsUseCase(repo, repo, repo).execute(
            user_id,
            report_id,
            payload.title,
            payload.description,
            location_label,
            [(photo.id, photo.caption) for photo in payload.photos],
        )
        return report_output(report)
    except DomainError as error:
        session.rollback()
        raise error_response(error) from error


@router.get("/reports/{report_id}/photos/{photo_id}")
def report_photo(report_id: UUID, photo_id: UUID, user_id: UserIdDep, session: SessionDep):
    try:
        report = GetReportDetailsUseCase(repositories(session)).execute(user_id, report_id)
    except DomainError as error:
        raise error_response(error) from error
    photo = next((item for item in report.photos if item.id == photo_id), None)
    if photo is None:
        raise HTTPException(status_code=404, detail="Foto não encontrada.")
    try:
        content = storage.read(photo.storage_key)
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail="Arquivo de foto não encontrado.") from error
    return Response(content=content, media_type="image/jpeg")


@router.post(
    "/reports/{report_id}/photos",
    status_code=201,
    response_model=UploadedPhotoOutput,
)
def upload_photo(
    report_id: UUID,
    user_id: UserIdDep,
    session: SessionDep,
    pair_index: Annotated[int, Form(ge=1, le=50)],
    stage: Annotated[PhotoStage, Form()],
    file: Annotated[UploadFile, File()],
    caption: Annotated[str | None, Form(max_length=240)] = None,
    replace_existing: Annotated[bool, Form()] = False,
):
    content_type = (file.content_type or "").split(";")[0].strip().lower()
    filename = (file.filename or "").lower()
    if content_type in {"image/heic", "image/heif"} or filename.endswith((".heic", ".heif")):
        raise HTTPException(
            status_code=415,
            detail="Formato HEIC/HEIF não é suportado. Envie uma imagem JPEG, PNG ou WebP.",
        )
    if content_type not in {"", "application/octet-stream", "image/jpeg", "image/jpg", "image/png", "image/webp"}:
        raise HTTPException(status_code=415, detail="Envie uma imagem JPEG, PNG ou WebP.")
    content = file.file.read(12 * 1024 * 1024 + 1)
    if len(content) > 12 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="A imagem deve ter até 12 MB.")
    from io import BytesIO

    repo = repositories(session)
    try:
        photo = UploadReportPhotoUseCase(
            repo, repo, storage, PillowImageProcessor(), repo
        ).execute(
            user_id,
            report_id,
            pair_index,
            stage,
            BytesIO(content),
            caption,
            replace_existing,
        )
        return {
            "id": str(photo.id),
            "pair_index": photo.pair_index,
            "stage": photo.stage.value,
            "caption": photo.caption,
        }
    except DomainError as error:
        session.rollback()
        raise error_response(error) from error


@router.delete(
    "/reports/{report_id}/photos/{photo_id}",
    status_code=204,
)
def delete_report_photo(
    report_id: UUID,
    photo_id: UUID,
    user_id: UserIdDep,
    session: SessionDep,
):
    repo = repositories(session)
    try:
        DeleteReportPhotoUseCase(repo, repo, storage, repo).execute(
            user_id, report_id, photo_id
        )
        return Response(status_code=204)
    except DomainError as error:
        session.rollback()
        raise error_response(error) from error


@router.post("/reports/{report_id}/pdf")
def generate_pdf(report_id: UUID, user_id: UserIdDep, session: SessionDep):
    repo = repositories(session)
    try:
        content = GenerateReportPdfUseCase(
            repo, repo, storage, ReportLabPdfGenerator(), repo
        ).execute(user_id, report_id)
    except FileNotFoundError as error:
        session.rollback()
        raise HTTPException(status_code=404, detail="Arquivo de foto não encontrado.") from error
    except DomainError as error:
        session.rollback()
        raise error_response(error) from error
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="relatorio-{report_id}.pdf"'},
    )


@router.get("/health")
def health():
    return {"status": "ok"}


def admin_report_output(report) -> dict:
    return {
        "id": str(report.id),
        "user_id": str(report.user_id),
        "user_email": report.user_email,
        "client_id": str(report.client_id),
        "client_name": report.client_name,
        "client_phone": report.client_phone,
        "title": report.title,
        "description": report.description,
        "status": report.status,
        "created_at": report.created_at.isoformat(),
        "completed_at": report.completed_at.isoformat() if report.completed_at else None,
        "photo_count": report.photo_count,
    }


@router.get("/admin/overview")
def admin_overview(
    actor_id: UserIdDep,
    session: SessionDep,
    user_id: Annotated[UUID | None, Query()] = None,
    client_id: Annotated[UUID | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
):
    repo = repositories(session)
    try:
        overview = GetAdminDashboardUseCase(
            repo, repo, settings.admin_email_allowlist
        ).execute(actor_id, user_id, client_id, page, page_size)
    except DomainError as error:
        raise error_response(error) from error
    return {
        "stats": {
            "users": overview.stats.users,
            "pending_users": overview.stats.pending_users,
            "clients": overview.stats.clients,
            "reports": overview.stats.reports,
            "drafts": overview.stats.drafts,
            "completed": overview.stats.completed,
        },
        "users": [
            {
                "id": str(user.id),
                "email": user.email,
                "is_approved": user.is_approved,
                "client_count": user.client_count,
                "report_count": user.report_count,
            }
            for user in overview.users
        ],
        "clients": [
            {
                "id": str(client.id),
                "user_id": str(client.user_id),
                "user_email": client.user_email,
                "name": client.name,
                "phone": client.phone,
                "report_count": client.report_count,
            }
            for client in overview.clients
        ],
        "reports": [admin_report_output(report) for report in overview.reports],
        "total_reports": overview.total_reports,
        "page": overview.page,
        "page_size": overview.page_size,
    }


@router.post("/admin/users/{user_id}/approve")
def approve_admin_user(user_id: UUID, actor_id: UserIdDep, session: SessionDep):
    repo = repositories(session)
    try:
        user = ApproveUserUseCase(
            repo, settings.admin_email_allowlist
        ).execute(actor_id, user_id)
        session.commit()
        return {
            "id": str(user.id),
            "email": user.email,
            "is_approved": user.is_approved,
        }
    except DomainError as error:
        session.rollback()
        raise error_response(error) from error


def _csv_safe(value) -> str:
    text = "" if value is None else str(value)
    if text.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + text
    return text


def _admin_csv_rows(reports):
    output = StringIO(newline="")
    writer = csv.writer(output)

    def row(values):
        writer.writerow([_csv_safe(value) for value in values])
        content = output.getvalue()
        output.seek(0)
        output.truncate(0)
        return content

    yield "\ufeff"
    yield row(
        (
            "ID do prestador",
            "E-mail do prestador",
            "Cliente",
            "Telefone do cliente",
            "Serviço",
            "Descrição",
            "Status",
            "Criado em",
            "Concluído em",
            "Fotos",
        )
    )
    for report in reports:
        yield row(
            (
                report.user_id,
                report.user_email,
                report.client_name,
                report.client_phone,
                report.title,
                report.description,
                report.status,
                report.created_at.isoformat(),
                report.completed_at.isoformat() if report.completed_at else "",
                report.photo_count,
            )
        )


@router.get("/admin/reports.csv")
def export_admin_reports(
    actor_id: UserIdDep,
    session: SessionDep,
    user_id: Annotated[UUID | None, Query()] = None,
    client_id: Annotated[UUID | None, Query()] = None,
):
    repo = repositories(session)
    try:
        reports = ExportAdminReportsUseCase(
            repo, repo, settings.admin_email_allowlist
        ).execute(actor_id, user_id, client_id)
    except DomainError as error:
        raise error_response(error) from error
    return StreamingResponse(
        _admin_csv_rows(reports),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="relatorios-verde.csv"'},
    )


app.include_router(router)
