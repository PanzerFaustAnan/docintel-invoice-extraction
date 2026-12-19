"""One document from file to searchable result:

read pages -> extract invoice fields (LLM) -> validate -> embed pages for semantic search

Every step updates the document's stage/progress (shown in the UI) and writes a
processing event (history). Any failure marks the document "failed" with the reason,
so it can be inspected and reprocessed; it never crashes the worker.
"""
import logging
import time

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app import embeddings
from app.config import settings
from app.extraction.extractor import ExtractionError, extract_invoice
from app.extraction.schema import InvoiceData
from app.ingestion import IngestionError, load_document
from app.ingestion.loaders import count_pages
from app.models import (Document, DocumentPage, Extraction, ProcessingEvent,
                        ValidationIssue)
from app.validation.rules import validate

log = logging.getLogger(__name__)


def add_event(session: Session, doc: Document, event: str, **detail) -> None:
    session.add(ProcessingEvent(document_id=doc.id, event=event, detail=detail or None))


def set_stage(session: Session, doc: Document, stage: str, progress: int) -> None:
    doc.stage, doc.progress = stage, progress
    session.commit()


# ---------- steps ----------

def read_pages(session: Session, doc: Document) -> list:
    set_stage(session, doc, "reading", 0)
    session.execute(delete(DocumentPage).where(DocumentPage.document_id == doc.id))
    total = count_pages(doc.file_path)
    pages = []
    for page in load_document(doc.file_path):
        pages.append(page)
        session.add(DocumentPage(document_id=doc.id, page_no=page.page_no, label=page.label,
                                 text=page.text, method=page.method, ocr_confidence=page.ocr_confidence))
        doc.page_count = len(pages)
        # reading is the first 60% of the progress bar
        doc.progress = int(60 * len(pages) / total) if total else min(60, 10 * len(pages))
        session.commit()  # saved page by page: progress is visible and memory stays small
    if not any(p.text.strip() for p in pages):
        raise IngestionError("No text could be read from the document")
    add_event(session, doc, "pages_read", pages=len(pages),
              ocr_pages=sum(p.method == "ocr" for p in pages),
              unreadable_pages=sum(p.method == "error" for p in pages))
    return pages


def save_extraction(session: Session, doc: Document, data: InvoiceData, field_status: dict,
                    model: str | None, corrected: bool = False) -> Extraction:
    extraction = doc.extraction or Extraction(document_id=doc.id)
    extraction.data = data.model_dump()
    extraction.field_status = field_status
    extraction.model = model
    extraction.corrected = corrected
    extraction.invoice_number = data.invoice_number
    extraction.supplier_name = data.supplier_name
    extraction.customer_name = data.customer_name
    extraction.invoice_date = data.invoice_date
    extraction.total = data.total
    extraction.currency = data.currency
    if doc.extraction is None:
        session.add(extraction)
        doc.extraction = extraction
    return extraction


def find_duplicates(session: Session, doc: Document, data: InvoiceData) -> list[str]:
    """Other documents with the same file, or the same supplier + invoice number."""
    same_file = select(Document.id).where(Document.sha256 == doc.sha256, Document.id != doc.id)
    ids = set(session.scalars(same_file))
    if data.invoice_number and data.supplier_name:
        same_invoice = (select(Extraction.document_id)
                        .where(func.lower(func.replace(Extraction.invoice_number, " ", ""))
                               == data.invoice_number.replace(" ", "").lower(),
                               func.lower(Extraction.supplier_name) == data.supplier_name.lower(),
                               Extraction.document_id != doc.id))
        ids |= set(session.scalars(same_invoice))
    return sorted(str(i) for i in ids)


def run_validation(session: Session, doc: Document) -> None:
    """(Re)build the validation issues from the current extraction. Also used after manual corrections."""
    data = InvoiceData(**doc.extraction.data)
    issues, needs_review = validate(data, doc.extraction.field_status, find_duplicates(session, doc, data))
    session.execute(delete(ValidationIssue).where(ValidationIssue.document_id == doc.id))
    session.add_all(ValidationIssue(document_id=doc.id, **i.to_dict()) for i in issues)
    doc.needs_review = needs_review
    add_event(session, doc, "validated", errors=sum(i.severity == "error" for i in issues),
              warnings=sum(i.severity == "warning" for i in issues))


def index_pages(session: Session, doc: Document) -> None:
    if not settings.embeddings_enabled:
        return
    pages = session.scalars(select(DocumentPage).where(DocumentPage.document_id == doc.id,
                                                       DocumentPage.text != "")).all()
    try:
        vectors = embeddings.embed_passages([p.text for p in pages])
        for page, vector in zip(pages, vectors):
            page.embedding = vector
    except Exception as exc:  # search is a bonus: never fail the whole document for it
        log.warning("Embedding failed for %s: %s", doc.id, exc)
        add_event(session, doc, "indexing_skipped", reason=str(exc)[:300])


# ---------- the whole pipeline ----------

def process_document(session: Session, doc: Document, llm=None) -> None:
    started = time.monotonic()
    add_event(session, doc, "started", attempt=doc.attempts)
    try:
        pages = read_pages(session, doc)

        set_stage(session, doc, "extracting", 65)
        result = extract_invoice(pages, llm)
        save_extraction(session, doc, result.data, result.field_status, result.model)
        add_event(session, doc, "extracted", model=result.model, field_status=result.field_status)

        set_stage(session, doc, "validating", 85)
        run_validation(session, doc)

        set_stage(session, doc, "indexing", 90)
        index_pages(session, doc)

        doc.status, doc.stage, doc.progress, doc.error = "done", None, 100, None
        add_event(session, doc, "done")
    except (IngestionError, ExtractionError) as exc:
        session.rollback()
        mark_failed(session, doc, str(exc))
    except Exception as exc:  # unexpected bug: record it, keep the worker alive
        log.exception("Unexpected error processing %s", doc.id)
        session.rollback()
        mark_failed(session, doc, f"Unexpected error: {exc}")
    finally:
        doc.processing_ms = int((time.monotonic() - started) * 1000)
        session.commit()


def mark_failed(session: Session, doc: Document, reason: str) -> None:
    doc.status, doc.error = "failed", reason
    add_event(session, doc, "failed", reason=reason)
