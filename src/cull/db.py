"""Postgres schema. Tables are created only by Alembic migrations (migrations/)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    ARRAY,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    false,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


class Base(DeclarativeBase):
    pass


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    path: Mapped[str] = mapped_column(Text)
    # queued | scanning | analyzing | finalizing | done | failed
    status: Mapped[str] = mapped_column(String(16), default="queued")
    total: Mapped[int] = mapped_column(default=0)
    done: Mapped[int] = mapped_column(default=0)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set by every XMP export: the user finished reviewing the folder (evaluation, ADR 0011).
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Photo(Base):
    __tablename__ = "photos"
    __table_args__ = (UniqueConstraint("job_id", "rel_path"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    rel_path: Mapped[str] = mapped_column(Text)
    photo_path: Mapped[str] = mapped_column(Text, index=True)  # relative to the photos root
    captured_at: Mapped[datetime | None] = mapped_column(DateTime)
    orientation: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(String(8), default="pending")  # pending | done | error
    # Deliveries of analyze_photo; catches files that crash the worker process (no exception).
    attempts: Mapped[int] = mapped_column(default=0, server_default="0")
    sharpness: Mapped[float | None]
    highlights: Mapped[float | None]
    shadows: Mapped[float | None]
    faces: Mapped[int | None]
    eyes_closed: Mapped[int | None]
    face_sharpness: Mapped[float | None]
    phash: Mapped[str | None] = mapped_column(String(32))
    series_id: Mapped[int | None]
    best_in_series: Mapped[bool] = mapped_column(default=False)
    label: Mapped[str | None] = mapped_column(String(8))  # automatic decision
    reasons: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    error: Mapped[str | None] = mapped_column(Text)
    thumb_key: Mapped[str | None] = mapped_column(Text)
    preview_key: Mapped[str | None] = mapped_column(Text)


class Override(Base):
    """Manual decision for a file, kept across jobs of the same folder."""

    __tablename__ = "overrides"

    photo_path: Mapped[str] = mapped_column(Text, primary_key=True)
    label: Mapped[str] = mapped_column(String(8))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class DescriptionRow(Base):
    """Car and caption from the local vision model (M7). Per file, like a manual decision."""

    __tablename__ = "descriptions"

    photo_path: Mapped[str] = mapped_column(Text, primary_key=True)
    status: Mapped[str] = mapped_column(String(8))  # pending | done | error
    # The request whose result is awaited; a result carrying any other id is dropped.
    request_id: Mapped[uuid.UUID | None]
    make: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[str | None] = mapped_column(String(8))  # low | medium | high; null: no car
    caption: Mapped[str | None] = mapped_column(Text)
    edited: Mapped[bool] = mapped_column(default=False, server_default=false())
    vision_model: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


def make_sessionmaker(url: str) -> sessionmaker[Session]:
    return sessionmaker(create_engine(url, pool_pre_ping=True), expire_on_commit=False)
