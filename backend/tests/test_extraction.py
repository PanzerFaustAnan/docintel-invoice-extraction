import pytest

from app.extraction.extractor import (MAX_CHARS, ExtractionError,
                                      build_document_text, extract_invoice,
                                      parse_amount, parse_currency)
from app.extraction.llm import LLMError
from app.ingestion import Page
from tests.fixtures import INVOICE_LINES

PAGES = [Page(1, "\n".join(INVOICE_LINES), "text")]


def fv(value, evidence=None):
    return {"value": value, "evidence": evidence if evidence is not None else str(value)}


GOOD_ANSWER = {
    "invoice_number": fv("INV-2041", "Invoice No: INV-2041"),
    "invoice_date": fv("2026-11-03", "Date: 2026-11-03"),
    "supplier_name": fv("ACME Supplies Ltd"),
    "customer_name": fv("Brightside Clinic", "Bill To: Brightside Clinic"),
    "subtotal": fv("130.00", "Subtotal: 130.00"),
    "tax": fv(19.5, "VAT 15%: 19.50"),
    "total": fv("$149.50", "Total: 149.50 USD"),
    "currency": fv("USD", "USD"),
    "line_items": [
        {"description": "Printer paper", "quantity": 10, "unit_price": 5, "amount": 50,
         "evidence": "Printer paper  10  5.00  50.00"},
        {"description": "Toner cartridge", "quantity": 2, "unit_price": 40, "amount": 80,
         "evidence": "Toner cartridge  2  40.00  80.00"},
    ],
}


class FakeLLM:
    """Stands in for the real API: returns prepared answers in order."""
    model = "fake-llm"

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = 0

    def complete_json(self, system, user):
        self.calls += 1
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def test_extracts_and_verifies_all_fields():
    result = extract_invoice(PAGES, FakeLLM(GOOD_ANSWER))
    data = result.data
    assert data.invoice_number == "INV-2041"
    assert data.invoice_date == "2026-11-03"
    assert (data.subtotal, data.tax, data.total) == (130.0, 19.5, 149.5)
    assert data.currency == "USD"
    assert len(data.line_items) == 2
    assert all(s == "found" for s in result.field_status.values())


def test_invented_values_are_dropped_not_kept():
    answer = dict(GOOD_ANSWER, total=fv("999.00", "Total: 999.00"),
                  customer_name=fv("Imaginary Corp", "Bill To: Imaginary Corp"))
    result = extract_invoice(PAGES, FakeLLM(answer))
    assert result.data.total is None
    assert result.data.customer_name is None
    assert result.field_status["total"] == "unverified"
    assert result.field_status["customer_name"] == "unverified"


def test_null_fields_are_missing():
    answer = dict(GOOD_ANSWER, tax=None, currency={"value": None, "evidence": None})
    result = extract_invoice(PAGES, FakeLLM(answer))
    assert result.data.tax is None
    assert result.field_status["tax"] == "missing"
    assert result.field_status["currency"] == "missing"


def test_invented_line_item_is_dropped():
    answer = dict(GOOD_ANSWER, line_items=GOOD_ANSWER["line_items"] + [
        {"description": "Free coffee machine", "amount": 0, "evidence": "Free coffee machine 1 0.00"}])
    result = extract_invoice(PAGES, FakeLLM(answer))
    assert len(result.data.line_items) == 2
    assert result.field_status["line_items"] == "unverified"


def test_retries_once_on_bad_json():
    llm = FakeLLM(LLMError("not json"), GOOD_ANSWER)
    result = extract_invoice(PAGES, llm)
    assert llm.calls == 2
    assert result.data.invoice_number == "INV-2041"


def test_gives_up_after_two_bad_answers():
    with pytest.raises(ExtractionError):
        extract_invoice(PAGES, FakeLLM(LLMError("x"), {"line_items": "not a list"}))


def test_empty_document_is_an_error():
    with pytest.raises(ExtractionError, match="No text"):
        extract_invoice([Page(1, "   ", "ocr")], FakeLLM(GOOD_ANSWER))


def test_missing_api_key_is_a_clear_error(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "llm_api_key", "")
    with pytest.raises(ExtractionError, match="LLM_API_KEY"):
        extract_invoice(PAGES)


def test_long_documents_keep_start_and_end():
    pages = [Page(i, f"page {i} " + "x" * 2000, "text") for i in range(1, 101)]
    text = build_document_text(pages)
    assert len(text) <= MAX_CHARS + 100
    assert "=== Page 1 ===" in text and "=== Page 100 ===" in text


@pytest.mark.parametrize("raw, expected", [("1,234.50", 1234.5), ("$ 99", 99.0), (12, 12.0),
                                           ("abc", None), (None, None)])
def test_parse_amount(raw, expected):
    assert parse_amount(raw) == expected


@pytest.mark.parametrize("raw, expected", [("usd", "USD"), ("$", "USD"), ("৳", "BDT"),
                                           ("Tk", "BDT"), ("dollars", None)])
def test_parse_currency(raw, expected):
    assert parse_currency(raw) == expected
