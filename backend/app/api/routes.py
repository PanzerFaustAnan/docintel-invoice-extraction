"""REST API: upload, status, results, search, manual corrections, reprocessing."""
import hashlib
import uuid
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import (APIRouter, Depends, File, Header, HTTPException, Query,
                     UploadFile)
from pydantic import ValidationError
from sqlalchemy import delete, func, literal_column, select, text
from sqlalchemy.orm import Session, selectinload

from app import embeddings
from app.api.schemas import (Correction, DocumentDetail, DocumentSummary,
                             SearchHit, UploadResult)
from app.config import settings
from app.db import get_session
from app.extraction.schema import SCALAR_FIELDS, InvoiceData
from app.ingestion import SUPPORTED_TYPES
from app.models import Document, DocumentPage, Extraction, ValidationIssue
from app.pipeline import add_event, run_validation, save_extraction


def require_api_key(x_api_key: str | None = Header(default=None)):
    """If API_KEY is configured, every request must send it in the X-API-Key header."""
    if settings.api_key and x_api_key != settings.api_key:
        raise HTTPException(401, "Invalid or missing API key")


router = APIRouter(dependencies=[Depends(require_api_key)])


def summary(doc: Document) -> DocumentSummary:
    out = DocumentSummary.model_validate(doc)
    if doc.extraction:
        e = doc.extraction
        out.invoice_number, out.supplier_name, out.invoice_date = e.invoice_number, e.supplier_name, e.invoice_date
        out.total = float(e.total) if e.total is not None else None
        out.currency = e.currency
    return out


def get_document(session: Session, document_id: uuid.UUID) -> Document:
    doc = session.get(Document, document_id)
    if doc is None:
        raise HTTPException(404, "Document not found")
    return doc


# ---------- upload ----------

@router.post("/documents", response_model=UploadResult, status_code=201)
async def upload_documents(files: list[UploadFile] = File(...), session: Session = Depends(get_session)):
    storage = Path(settings.storage_dir)
    storage.mkdir(parents=True, exist_ok=True)
    max_bytes = settings.max_upload_mb * 1024 * 1024
    accepted, rejected = [], []

    for upload in files:
        name = Path(upload.filename or "file").name        # drop any folder part of the name
        ext = Path(name).suffix.lower().lstrip(".")
        if ext not in SUPPORTED_TYPES:
            rejected.append({"filename": name, "reason": f"Unsupported file type .{ext}"})
            continue

        doc_id = uuid.uuid4()
        path = storage / f"{doc_id}.{ext}"   # stored under a generated name, never the user's name
        sha, size = hashlib.sha256(), 0
        with open(path, "wb") as out:
            while chunk := await upload.read(1024 * 1024):   # 1 MB at a time: big files never fill memory
                size += len(chunk)
                if size > max_bytes:
                    break
                sha.update(chunk)
                out.write(chunk)
        if size > max_bytes:
            path.unlink(missing_ok=True)
            rejected.append({"filename": name, "reason": f"Larger than {settings.max_upload_mb} MB"})
            continue

        doc = Document(id=doc_id, filename=name, file_type=ext, file_path=str(path),
                       sha256=sha.hexdigest(), size_bytes=size)
        session.add(doc)
        add_event(session, doc, "uploaded", size_bytes=size)
        accepted.append(doc)

    session.commit()
    return UploadResult(accepted=[summary(d) for d in accepted], rejected=rejected)


# ---------- list, filter, detail ----------

@router.get("/documents", response_model=list[DocumentSummary])
def list_documents(
    status: str | None = None,
    needs_review: bool | None = None,
    supplier: str | None = None,
    invoice_number: str | None = None,
    date_from: str | None = Query(None, description="YYYY-MM-DD"),
    date_to: str | None = Query(None, description="YYYY-MM-DD"),
    min_total: float | None = None,
    max_total: float | None = None,
    q: str | None = Query(None, description="keywords that must appear in the document text"),
    limit: int = Query(50, le=200),
    offset: int = 0,
    session: Session = Depends(get_session),
):
    stmt = select(Document).outerjoin(Extraction).options(selectinload(Document.extraction))
    if status:
        stmt = stmt.where(Document.status == status)
    if needs_review is not None:
        stmt = stmt.where(Document.needs_review == needs_review)
    if supplier:
        stmt = stmt.where(Extraction.supplier_name.ilike(f"%{supplier}%"))
    if invoice_number:
        stmt = stmt.where(Extraction.invoice_number.ilike(f"%{invoice_number}%"))
    if date_from:
        stmt = stmt.where(Extraction.invoice_date >= date_from)   # ISO dates sort correctly as text
    if date_to:
        stmt = stmt.where(Extraction.invoice_date <= date_to)
    if min_total is not None:
        stmt = stmt.where(Extraction.total >= min_total)
    if max_total is not None:
        stmt = stmt.where(Extraction.total <= max_total)
    if q:
        matching = (select(DocumentPage.document_id)
                    .where(func.to_tsvector(literal_column("'english'"), DocumentPage.text)
                           .op("@@")(func.websearch_to_tsquery(literal_column("'english'"), q))))
        stmt = stmt.where(Document.id.in_(matching))
    docs = session.scalars(stmt.order_by(Document.created_at.desc()).limit(limit).offset(offset)).all()
    return [summary(d) for d in docs]


@router.get("/documents/{document_id}", response_model=DocumentDetail)
def document_detail(document_id: uuid.UUID, session: Session = Depends(get_session)):
    doc = get_document(session, document_id)
    out = DocumentDetail(**summary(doc).model_dump())
    if doc.extraction:
        out.extraction, out.field_status = doc.extraction.data, doc.extraction.field_status
        out.corrected = doc.extraction.corrected
    out.issues = doc.issues
    out.events = doc.events
    out.pages = doc.pages
    return out


@router.get("/documents/{document_id}/text")
def document_text(document_id: uuid.UUID, session: Session = Depends(get_session)):
    doc = get_document(session, document_id)
    return [{"page_no": p.page_no, "label": p.label, "method": p.method, "text": p.text} for p in doc.pages]


# ---------- manual correction ----------

@router.patch("/documents/{document_id}/extraction", response_model=DocumentDetail)
def correct_extraction(document_id: uuid.UUID, correction: Correction, session: Session = Depends(get_session)):
    doc = get_document(session, document_id)
    if doc.status != "done" or doc.extraction is None:
        raise HTTPException(409, "Only processed documents can be corrected")
    unknown = set(correction.fields) - set(SCALAR_FIELDS)
    if unknown:
        raise HTTPException(422, f"Unknown fields: {sorted(unknown)}")

    old = doc.extraction.data
    new = dict(old, **correction.fields)
    if correction.line_items is not None:
        new["line_items"] = [item.model_dump() for item in correction.line_items]
    try:
        data = InvoiceData(**new)
        if data.invoice_date:
            date.fromisoformat(data.invoice_date)
    except (ValidationError, ValueError) as exc:
        raise HTTPException(422, f"Invalid value: {exc}")

    status = dict(doc.extraction.field_status)
    changes = {}
    for name in correction.fields:
        if old.get(name) != getattr(data, name):
            changes[name] = {"old": old.get(name), "new": getattr(data, name)}
            status[name] = "corrected" if getattr(data, name) is not None else "missing"
    if correction.line_items is not None:
        changes["line_items"] = {"old": len(old.get("line_items", [])), "new": len(data.line_items)}
        status["line_items"] = "corrected"

    save_extraction(session, doc, data, status, doc.extraction.model, corrected=True)
    add_event(session, doc, "corrected", changes=changes)
    run_validation(session, doc)   # corrections can fix (or create) validation issues
    session.commit()
    return document_detail(document_id, session)


# ---------- reprocessing ----------

@router.post("/documents/{document_id}/reprocess", response_model=DocumentSummary)
def reprocess(document_id: uuid.UUID, session: Session = Depends(get_session)):
    doc = get_document(session, document_id)
    if doc.status in ("queued", "processing"):
        raise HTTPException(409, f"Document is already {doc.status}")
    if doc.attempts >= settings.max_attempts:
        raise HTTPException(409, f"Document already tried {doc.attempts} times")
    session.execute(delete(ValidationIssue).where(ValidationIssue.document_id == doc.id))
    session.execute(delete(Extraction).where(Extraction.document_id == doc.id))
    doc.status, doc.stage, doc.progress, doc.error, doc.needs_review = "queued", None, 0, None, False
    add_event(session, doc, "requeued")
    session.commit()
    session.refresh(doc)
    return summary(doc)


# ---------- search ----------

@router.get("/search", response_model=list[SearchHit])
def search(q: str = Query(..., min_length=2), mode: Literal["keyword", "semantic"] = "keyword",
           limit: int = Query(10, le=50), session: Session = Depends(get_session)):
    if mode == "keyword":
        rows = session.execute(text("""
            SELECT p.document_id, d.filename, p.page_no,
                   ts_rank(to_tsvector('english', p.text), query) AS score,
                   ts_headline('english', p.text, query, 'MaxWords=25, MinWords=8') AS snippet
            FROM document_pages p
            JOIN documents d ON d.id = p.document_id,
                 websearch_to_tsquery('english', :q) AS query
            WHERE to_tsvector('english', p.text) @@ query
            ORDER BY score DESC
            LIMIT :limit"""), {"q": q, "limit": limit}).all()
    else:
        try:
            vector = embeddings.embed_query(q)
        except Exception as exc:
            raise HTTPException(503, f"Semantic search unavailable: {exc}")
        distance = DocumentPage.embedding.cosine_distance(vector)
        rows = session.execute(
            select(DocumentPage.document_id, Document.filename, DocumentPage.page_no,
                   (1 - distance).label("score"), func.left(DocumentPage.text, 200).label("snippet"))
            .join(Document).where(DocumentPage.embedding.is_not(None))
            .order_by(distance).limit(limit)).all()
    return [SearchHit(document_id=r[0], filename=r[1], page_no=r[2], score=round(float(r[3]), 4),
                      snippet=r[4]) for r in rows]
