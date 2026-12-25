"""Database engine, session factory and vector column type."""
from __future__ import annotations

import json
from collections.abc import Generator
from typing import Any

from sqlalchemy import Text, TypeDecorator, create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


class Base(DeclarativeBase):
    pass


class EmbeddingType(TypeDecorator):
    """Stores embeddings as pgvector `vector` on Postgres and JSON text on SQLite."""

    impl = Text
    cache_ok = True

    def __init__(self, dimensions: int = 1536) -> None:
        super().__init__()
        self.dimensions = dimensions

    def load_dialect_impl(self, dialect: Any) -> Any:
        if dialect.name == "postgresql":
            try:
                from pgvector.sqlalchemy import Vector  # type: ignore

                return dialect.type_descriptor(Vector(self.dimensions))
            except ImportError:
                return dialect.type_descriptor(Text())
        return dialect.type_descriptor(Text())

    def process_bind_param(self, value: list[float] | None, dialect: Any) -> Any:
        if value is None:
            return None
        if dialect.name == "postgresql":
            return value
        return json.dumps(value)

    def process_result_value(self, value: Any, dialect: Any) -> list[float] | None:
        if value is None:
            return None
        if isinstance(value, str):
            return json.loads(value)
        return [float(v) for v in value]


def _make_engine():
    url = settings.database_url
    kwargs: dict[str, Any] = {"pool_pre_ping": True, "future": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    eng = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragmas(dbapi_conn, _connection_record) -> None:  # noqa: ANN001
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
    return eng


engine = _make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False, future=True)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _ensure_sqlite_columns() -> None:
    """Idempotently add newer columns to an existing local SQLite database."""
    if not settings.is_sqlite:
        return
    inspector = inspect(engine)
    if "recordings" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("recordings")}
    with engine.begin() as conn:
        if "transcript_segments" in inspector.get_table_names():
            columns = {col["name"] for col in inspector.get_columns("transcript_segments")}
            for name, kind in (("raw_text", "TEXT"), ("confidence", "FLOAT"), ("correction_source", "VARCHAR(16)")):
                if name not in columns:
                    conn.execute(text(f"ALTER TABLE transcript_segments ADD COLUMN {name} {kind}"))
        if "word_count" not in existing:
            conn.execute(text("ALTER TABLE recordings ADD COLUMN word_count INTEGER"))
        if "initial_prompt" not in existing:
            conn.execute(text("ALTER TABLE recordings ADD COLUMN initial_prompt VARCHAR(1000)"))


def init_db() -> None:
    """Create tables for local development. Production uses supabase/migrations SQL."""
    from app.db import models  # noqa: F401  (register models)

    if settings.is_sqlite:
        # Ensure the parent folder of the SQLite file exists.
        db_file = settings.database_url.replace("sqlite:///", "", 1)
        from pathlib import Path

        Path(db_file).parent.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    _ensure_sqlite_columns()
