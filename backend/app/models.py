"""Database tables.

documents          one row per uploaded file (+ its processing status)
document_pages     extracted text of each page / sheet, with its embedding for semantic search
extractions        the structured invoice fields extracted from a document
validation_issues  problems found by the validation rules
processing_events  history: every step, error and manual correction
"""
import uuid
from datetime import datetime, timezone

from pgvector.sqlalchemy import Vector
from sqlalchemy import (Boolean, DateTime, Float, ForeignKey, Index, Integer,
                        Numeric, String, Text, func, literal_column)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

EMBEDDING_DIM = 384  # size of the BAAI/bge-small-en-v1.5 embedding


def now() -> datetime:
    return datetime.now(timezone.utc)


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    filename: Mapped[str] = mapped_column(String(255))
    file_type: Mapped[str] = mapped_column(String(10))          # pdf, png, xlsx, ...
    file_path: Mapped[str] = mapped_column(String(500))
    sha256: Mapped[str] = mapped_column(String(64), index=True)  # finds exact duplicate files
    size_bytes: Mapped[int] = mapped_column(Integer)

    # queued -> processing -> done | failed
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    stage: Mapped[str | None] = mapped_column(String(30))       # reading, extracting, validating, indexing
    progress: Mapped[int] = mapped_column(Integer, default=0)   # 0-100, shown in the UI
    page_count: Mapped[int | None] = mapped_column(Integer)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    processing_ms: Mapped[int | None] = mapped_column(Integer)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    pages: Mapped[list["DocumentPage"]] = relationship(back_populates="document", cascade="all, delete-orphan",
                                                       order_by="DocumentPage.page_no")
    extraction: Mapped["Extraction | None"] = relationship(back_populates="document", cascade="all, delete-orphan",
                                                           uselist=False)
    issues: Mapped[list["ValidationIssue"]] = relationship(back_populates="document", cascade="all, delete-orphan")
    events: Mapped[list["ProcessingEvent"]] = relationship(back_populates="document", cascade="all, delete-orphan",
                                                           order_by="ProcessingEvent.created_at")


class DocumentPage(Base):
    __tablename__ = "document_pages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    page_no: Mapped[int] = mapped_column(Integer)                 # 1-based page or sheet number
    label: Mapped[str | None] = mapped_column(String(255))       # sheet name for spreadsheets
    text: Mapped[str] = mapped_column(Text, default="")
    method: Mapped[str] = mapped_column(String(10))               # text | ocr | sheet
    ocr_confidence: Mapped[float | None] = mapped_column(Float)   # 0-100, only for OCR pages
    embedding = mapped_column(Vector(EMBEDDING_DIM), nullable=True)

    document: Mapped[Document] = relationship(back_populates="pages")

    __table_args__ = (
        # Full-text (keyword) search index over the page text
        Index("ix_pages_fts", func.to_tsvector(literal_column("'english'"), text), postgresql_using="gin"),
    )


class Extraction(Base):
    __tablename__ = "extractions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), unique=True)
    data: Mapped[dict] = mapped_column(JSONB)            # full invoice JSON, including line items
    field_status: Mapped[dict] = mapped_column(JSONB)    # per field: found | missing | unverified | corrected
    model: Mapped[str | None] = mapped_column(String(100))
    corrected: Mapped[bool] = mapped_column(Boolean, default=False)

    # Copies of the main fields as real columns so we can filter and find duplicates fast
    invoice_number: Mapped[str | None] = mapped_column(String(100), index=True)
    supplier_name: Mapped[str | None] = mapped_column(String(255), index=True)
    customer_name: Mapped[str | None] = mapped_column(String(255))
    invoice_date: Mapped[str | None] = mapped_column(String(10))   # ISO date YYYY-MM-DD
    total: Mapped[float | None] = mapped_column(Numeric(14, 2))
    currency: Mapped[str | None] = mapped_column(String(3))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    document: Mapped[Document] = relationship(back_populates="extraction")


class ValidationIssue(Base):
    __tablename__ = "validation_issues"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    field: Mapped[str] = mapped_column(String(50))
    code: Mapped[str] = mapped_column(String(50))        # e.g. missing_field, total_mismatch, duplicate_invoice
    severity: Mapped[str] = mapped_column(String(10))    # error | warning
    message: Mapped[str] = mapped_column(Text)

    document: Mapped[Document] = relationship(back_populates="issues")


class ProcessingEvent(Base):
    __tablename__ = "processing_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    event: Mapped[str] = mapped_column(String(50))       # uploaded, started, pages_read, extracted, failed, corrected, ...
    detail: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    document: Mapped[Document] = relationship(back_populates="events")
