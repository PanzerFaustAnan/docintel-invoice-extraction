"""Database connection: one engine for the app, one session per request or job."""
from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def init_db() -> None:
    """Create the pgvector extension and all tables (fine for a project this size;
    a bigger project would use migrations with Alembic)."""
    from app import models  # noqa: F401  (registers the tables on Base)

    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(engine)


def get_session():
    """FastAPI dependency: open a session for one request and always close it."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
