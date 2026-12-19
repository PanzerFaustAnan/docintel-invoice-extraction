from datetime import date

from app.extraction.schema import InvoiceData, LineItem
from app.validation.rules import validate

TODAY = date(2026, 12, 19)
STATUS_OK = {f: "found" for f in ["invoice_number", "invoice_date", "supplier_name", "customer_name",
                                  "subtotal", "tax", "total", "currency", "line_items"]}


def invoice(**changes) -> InvoiceData:
    base = dict(invoice_number="INV-1", invoice_date="2026-11-03", supplier_name="ACME",
                customer_name="Clinic", subtotal=130.0, tax=19.5, total=149.5, currency="USD",
                line_items=[LineItem(description="Paper", quantity=10, unit_price=5, amount=50),
                            LineItem(description="Toner", quantity=2, unit_price=40, amount=80)])
    base.update(changes)
    return InvoiceData(**base)


def codes(issues):
    return {i.code for i in issues}


def test_clean_invoice_has_no_issues():
    issues, needs_review = validate(invoice(), STATUS_OK, today=TODAY)
    assert issues == []
    assert needs_review is False


def test_missing_required_field_needs_review():
    issues, needs_review = validate(invoice(invoice_number=None), dict(STATUS_OK, invoice_number="missing"),
                                    today=TODAY)
    assert "missing_field" in codes(issues)
    assert needs_review


def test_missing_optional_field_is_only_a_warning():
    issues, needs_review = validate(invoice(customer_name=None), dict(STATUS_OK, customer_name="missing"),
                                    today=TODAY)
    assert [i.severity for i in issues] == ["warning"]
    assert not needs_review


def test_dropped_value_is_reported_as_unverified():
    issues, _ = validate(invoice(total=None), dict(STATUS_OK, total="unverified"), today=TODAY)
    assert "unverified_value" in codes(issues)


def test_total_mismatch():
    issues, needs_review = validate(invoice(total=200.0), STATUS_OK, today=TODAY)
    assert "total_mismatch" in codes(issues)
    assert needs_review


def test_line_items_do_not_add_up_to_subtotal():
    issues, _ = validate(invoice(subtotal=140.0, total=159.5), STATUS_OK, today=TODAY)
    assert codes(issues) == {"line_items_mismatch"}


def test_line_amount_mismatch():
    items = [LineItem(description="Paper", quantity=10, unit_price=5, amount=55),
             LineItem(description="Toner", quantity=2, unit_price=40, amount=75)]
    issues, _ = validate(invoice(line_items=items), STATUS_OK, today=TODAY)
    assert "line_amount_mismatch" in codes(issues)


def test_rounding_differences_are_tolerated():
    issues, _ = validate(invoice(total=149.51), STATUS_OK, today=TODAY)
    assert issues == []


def test_total_checked_from_line_items_when_subtotal_missing():
    issues, _ = validate(invoice(subtotal=None, total=300.0), dict(STATUS_OK, subtotal="missing"), today=TODAY)
    assert "total_mismatch" in codes(issues)


def test_negative_amount_and_future_date():
    issues, _ = validate(invoice(tax=-5.0, invoice_date="2027-05-01"), STATUS_OK, today=TODAY)
    assert {"negative_amount", "future_date"} <= codes(issues)


def test_duplicate_invoice():
    issues, needs_review = validate(invoice(), STATUS_OK, duplicate_of=["doc-123"], today=TODAY)
    assert codes(issues) == {"duplicate_invoice"}
    assert needs_review
