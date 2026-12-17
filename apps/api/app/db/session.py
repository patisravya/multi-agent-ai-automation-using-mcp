"""Database engine, session factory, and PostgreSQL RLS workspace context helper."""

import uuid
from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

settings = get_settings()

connect_args = {"check_same_thread": False} if settings.is_sqlite else {}
engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    pool_pre_ping=not settings.is_sqlite,
    future=True,
)

SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def set_rls_workspace_context(db: Session, workspace_id: uuid.UUID) -> None:
    """Bind the active workspace ID to the PostgreSQL session for Row-Level Security."""
    dialect_name = db.bind.dialect.name if db.bind is not None else ""
    if dialect_name == "postgresql":
        db.execute(
            text("SELECT set_config('app.current_workspace_id', :wid, true)"),
            {"wid": str(workspace_id)},
        )
