"""Request and response shapes of the API (what the frontend sees)."""
import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.extraction.schema import LineItem


class DocumentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    file_type: str
    status: str
    stage: str | None
    progress: int
    page_count: int | None
    needs_review: bool
    error: str | None
    attempts: int
    processing_ms: int | None
    created_at: datetime
    invoice_number: str | None = None
    supplier_name: str | None = None
    invoice_date: str | None = None
    total: float | None = None
    currency: str | None = None


class IssueOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    field: str
    code: str
    severity: str
    message: str


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    event: str
    detail: dict | None
    created_at: datetime


class PageInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    page_no: int
    label: str | None
    method: str
    ocr_confidence: float | None


class DocumentDetail(DocumentSummary):
    extraction: dict | None = None
    field_status: dict | None = None
    corrected: bool = False
    issues: list[IssueOut] = []
    events: list[EventOut] = []
    pages: list[PageInfo] = []


class UploadResult(BaseModel):
    accepted: list[DocumentSummary]
    rejected: list[dict]


class Correction(BaseModel):
    """Only the fields that the user changed. line_items, if sent, replaces the whole list."""
    fields: dict[str, Any] = {}
    line_items: list[LineItem] | None = None


class SearchHit(BaseModel):
    document_id: uuid.UUID
    filename: str
    page_no: int
    score: float
    snippet: str
