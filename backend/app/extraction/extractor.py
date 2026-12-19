"""Turn page text into checked invoice data.

1. Build one text from the pages (long documents: keep the start and the end).
2. Ask the LLM for every field plus the exact text it came from (evidence).
3. Check each value against the document. A value whose evidence or digits cannot be
   found in the text is dropped (set to null) and marked "unverified", never kept as a guess.
"""
import re
from dataclasses import dataclass
from datetime import date

from pydantic import ValidationError

from app.extraction.llm import LLMClient, LLMError
from app.extraction.prompts import SYSTEM_PROMPT, USER_PROMPT
from app.extraction.schema import (AMOUNT_FIELDS, SCALAR_FIELDS, InvoiceData,
                                   LineItem, RawExtraction)

MAX_CHARS = 30_000   # about 8k tokens; totals are usually at the end, header at the start
HEAD_CHARS = 20_000

CURRENCY_SYMBOLS = {"$": "USD", "€": "EUR", "£": "GBP", "৳": "BDT", "tk": "BDT", "taka": "BDT",
                    "₹": "INR", "rs": "INR", "¥": "JPY"}


class ExtractionError(Exception):
    pass


@dataclass
class ExtractionResult:
    data: InvoiceData
    field_status: dict      # field -> found | missing | unverified
    model: str


def build_document_text(pages) -> str:
    parts = []
    for page in pages:
        title = f"=== Page {page.page_no}" + (f" ({page.label})" if page.label else "") + " ==="
        parts.append(f"{title}\n{page.text}")
    text = "\n\n".join(parts)
    if len(text) > MAX_CHARS:
        tail = MAX_CHARS - HEAD_CHARS
        text = text[:HEAD_CHARS] + "\n\n[... middle of document omitted ...]\n\n" + text[-tail:]
    return text


# ---------- small helpers ----------

def normalize(text: str) -> str:
    """Lowercase, single spaces, no thousands separators: makes text comparison forgiving."""
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text.lower())
    return re.sub(r"\s+", " ", text).strip()


def parse_amount(value) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return round(float(value), 2)
    cleaned = re.sub(r"[^\d.\-]", "", str(value).replace(",", ""))
    try:
        return round(float(cleaned), 2)
    except ValueError:
        return None


def parse_date(value) -> str | None:
    try:
        return date.fromisoformat(str(value).strip()).isoformat()
    except ValueError:
        return None


def parse_currency(value) -> str | None:
    if not value:
        return None
    text = str(value).strip()
    if re.fullmatch(r"[A-Za-z]{3}", text):
        return text.upper()
    return CURRENCY_SYMBOLS.get(text.lower())


def evidence_found(evidence: str | None, source: str) -> bool:
    """The evidence must appear in the document. OCR text is messy, so we accept the evidence
    if it appears exactly, or if at least 80% of its words appear in the document."""
    if not evidence:
        return False
    ev = normalize(evidence)
    if ev in source:
        return True
    words = re.findall(r"\w+", ev)
    if not words:
        return False
    source_words = set(re.findall(r"\w+", source))
    return sum(w in source_words for w in words) / len(words) >= 0.8


def amount_in_text(amount: float, source: str) -> bool:
    """The number itself must be printed in the document (e.g. 149.5 -> '149.50' or '149.5')."""
    candidates = {f"{amount:.2f}", f"{amount:g}"}
    if amount == int(amount):
        candidates.add(str(int(amount)))
    return any(re.search(rf"(?<![\d.]){re.escape(c)}(?![\d])", source) for c in candidates)


# ---------- main entry point ----------

def call_llm(llm: LLMClient, document_text: str) -> RawExtraction:
    user = USER_PROMPT.format(document_text=document_text)
    last_error = None
    for _ in range(2):  # one retry if the JSON does not match the schema
        try:
            return RawExtraction.model_validate(llm.complete_json(SYSTEM_PROMPT, user))
        except (LLMError, ValidationError) as exc:
            last_error = exc
    raise ExtractionError(f"LLM extraction failed: {last_error}")


def extract_invoice(pages, llm: LLMClient | None = None) -> ExtractionResult:
    document_text = build_document_text(pages)
    if not document_text.strip() or not any(p.text.strip() for p in pages):
        raise ExtractionError("No text found in the document")

    try:
        llm = llm or LLMClient()
    except LLMError as exc:
        raise ExtractionError(str(exc)) from exc
    raw = call_llm(llm, document_text)
    source = normalize(document_text)

    clean: dict = {}
    status: dict = {}
    for name in SCALAR_FIELDS:
        field = getattr(raw, name)
        if field is None or field.value in (None, ""):
            clean[name], status[name] = None, "missing"
            continue

        if name in AMOUNT_FIELDS:
            value = parse_amount(field.value)
            ok = value is not None and amount_in_text(value, source)
        elif name == "invoice_date":
            value = parse_date(field.value)
            ok = value is not None and evidence_found(field.evidence, source)
        elif name == "currency":
            value = parse_currency(field.value)
            ok = value is not None  # currency is often shown only as a symbol, so no evidence check
        else:
            value = str(field.value).strip()
            ok = evidence_found(field.evidence, source) and evidence_found(value, source)

        clean[name], status[name] = (value, "found") if ok else (None, "unverified")

    items = []
    for item in raw.line_items:
        if not evidence_found(item.evidence or item.description, source):
            continue  # an item we cannot find in the document is not kept
        items.append(LineItem(description=item.description, quantity=parse_amount(item.quantity),
                              unit_price=parse_amount(item.unit_price), amount=parse_amount(item.amount)))
    dropped = len(raw.line_items) - len(items)
    status["line_items"] = "missing" if not raw.line_items else ("unverified" if dropped else "found")

    return ExtractionResult(InvoiceData(**clean, line_items=items), status, llm.model)
