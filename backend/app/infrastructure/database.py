from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.infrastructure.config import settings

database_url = settings.database_url
if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
elif database_url.startswith("postgresql://"):
    database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)
connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
engine = create_engine(database_url, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def initialize_database(bind: Engine = engine) -> None:
    Base.metadata.create_all(bind=bind)
    inspector = inspect(bind)
    tables = set(inspector.get_table_names())
    migrations = {
        "users": (
            "is_approved",
            "BOOLEAN NOT NULL DEFAULT TRUE",
        ),
        "reports": ("location_label", "VARCHAR(160)"),
        "photos": ("caption", "VARCHAR(240)"),
    }
    with bind.begin() as connection:
        for table, (column, column_type) in migrations.items():
            if table not in tables:
                continue
            columns = {
                item["name"] for item in inspect(connection).get_columns(table)
            }
            if column not in columns:
                connection.execute(
                    text(f"ALTER TABLE {table} ADD COLUMN {column} {column_type}")
                )
