from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class AdminStats:
    users: int
    pending_users: int
    clients: int
    reports: int
    drafts: int
    completed: int


@dataclass(frozen=True)
class AdminUserRow:
    id: UUID
    email: str
    is_approved: bool
    client_count: int
    report_count: int


@dataclass(frozen=True)
class AdminClientRow:
    id: UUID
    user_id: UUID
    user_email: str
    name: str
    phone: str | None
    report_count: int


@dataclass(frozen=True)
class AdminReportRow:
    id: UUID
    user_id: UUID
    user_email: str
    client_id: UUID
    client_name: str
    client_phone: str | None
    title: str
    description: str
    status: str
    created_at: datetime
    completed_at: datetime | None
    photo_count: int


@dataclass(frozen=True)
class AdminDashboard:
    stats: AdminStats
    users: list[AdminUserRow]
    clients: list[AdminClientRow]
    reports: list[AdminReportRow]
    total_reports: int
    page: int
    page_size: int
