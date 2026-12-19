"""Validation rules. Plain Python, no AI: the same input always gives the same result.

Each rule returns Issue objects. severity "error" means a person must review the document;
"warning" is shown in the UI but does not block the document on its own.
"""
from dataclasses import asdict, dataclass
from datetime import date

from app.extraction.schema import InvoiceData

REQUIRED = ["invoice_number", "invoice_date", "supplier_name", "total"]          # error if missing
EXPECTED = ["customer_name", "subtotal", "tax", "currency"]                     # warning if missing


@dataclass
class Issue:
    field: str
    code: str
    severity: str   # error | warning
    message: str

    def to_dict(self) -> dict:
        return asdict(self)


def tolerance(amount: float) -> float:
    """Allowed rounding difference: 2 cents, or 0.5% for large amounts."""
    return max(0.02, abs(amount) * 0.005)


def close(a: float, b: float) -> bool:
    return abs(a - b) <= tolerance(max(abs(a), abs(b)))


def check_missing(data: InvoiceData, field_status: dict) -> list[Issue]:
    issues = []
    for name in REQUIRED + EXPECTED:
        if getattr(data, name) is not None:
            continue
        severity = "error" if name in REQUIRED else "warning"
        if field_status.get(name) == "unverified":
            msg = f"{name} was dropped: the value could not be found in the document"
            issues.append(Issue(name, "unverified_value", severity, msg))
        else:
            issues.append(Issue(name, "missing_field", severity, f"{name} is missing"))
    if not data.line_items:
        issues.append(Issue("line_items", "missing_field", "warning", "No line items found"))
    elif field_status.get("line_items") == "unverified":
        issues.append(Issue("line_items", "unverified_value", "warning",
                            "Some line items could not be found in the document and were dropped"))
    return issues


def check_values(data: InvoiceData, today: date | None = None) -> list[Issue]:
    issues = []
    for name in ["subtotal", "tax", "total"]:
        value = getattr(data, name)
        if value is not None and value < 0:
            issues.append(Issue(name, "negative_amount", "error", f"{name} is negative ({value})"))
    if data.total is not None and data.total == 0:
        issues.append(Issue("total", "zero_total", "warning", "Total is 0"))
    if data.invoice_date:
        invoice_date = date.fromisoformat(data.invoice_date)
        if invoice_date > (today or date.today()):
            issues.append(Issue("invoice_date", "future_date", "error",
                                f"Invoice date {data.invoice_date} is in the future"))
    for i, item in enumerate(data.line_items, start=1):
        if item.quantity is not None and item.unit_price is not None and item.amount is not None:
            expected = round(item.quantity * item.unit_price, 2)
            if not close(expected, item.amount):
                issues.append(Issue(f"line_items[{i}]", "line_amount_mismatch", "warning",
                                    f"Line {i}: {item.quantity} x {item.unit_price} = {expected}, "
                                    f"but amount is {item.amount}"))
    return issues


def check_totals(data: InvoiceData) -> list[Issue]:
    """subtotal + tax = total, and line items add up to the subtotal."""
    issues = []
    amounts = [i.amount for i in data.line_items]
    line_sum = round(sum(amounts), 2) if amounts and all(a is not None for a in amounts) else None

    if line_sum is not None and data.subtotal is not None and not close(line_sum, data.subtotal):
        issues.append(Issue("subtotal", "line_items_mismatch", "error",
                            f"Line items add up to {line_sum}, but subtotal is {data.subtotal}"))

    base = data.subtotal if data.subtotal is not None else line_sum
    if base is not None and data.total is not None:
        tax = data.tax or 0.0
        expected = round(base + tax, 2)
        if not close(expected, data.total):
            label = "subtotal" if data.subtotal is not None else "line items"
            issues.append(Issue("total", "total_mismatch", "error",
                                f"{label} {base} + tax {tax} = {expected}, but total is {data.total}"))
    if data.tax is not None and base is not None and data.tax > base:
        issues.append(Issue("tax", "tax_too_high", "warning", f"Tax {data.tax} is larger than {base}"))
    return issues


def check_duplicates(duplicate_of: list[str]) -> list[Issue]:
    if not duplicate_of:
        return []
    return [Issue("invoice_number", "duplicate_invoice", "error",
                  "Same supplier and invoice number (or the same file) as document(s): " + ", ".join(duplicate_of))]


def validate(data: InvoiceData, field_status: dict, duplicate_of: list[str] | None = None,
             today: date | None = None) -> tuple[list[Issue], bool]:
    """Run every rule. Returns (issues, needs_review)."""
    issues = (check_missing(data, field_status) + check_values(data, today)
              + check_totals(data) + check_duplicates(duplicate_of or []))
    needs_review = any(i.severity == "error" for i in issues)
    return issues, needs_review
