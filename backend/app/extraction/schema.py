"""The shape of the data, in two steps.

1. RawExtraction: what we ask the LLM for. Every field comes with the exact text
   ("evidence") it was read from, so we can check the LLM did not invent it.
2. InvoiceData: the clean result we store and return (no evidence, typed values).
"""
from pydantic import BaseModel, Field


class FieldValue(BaseModel):
    value: str | float | int | None = None
    evidence: str | None = None   # exact text copied from the document


class RawLineItem(BaseModel):
    description: str | None = None
    quantity: str | float | int | None = None
    unit_price: str | float | int | None = None
    amount: str | float | int | None = None
    evidence: str | None = None   # the line of the document this item came from


class RawExtraction(BaseModel):
    invoice_number: FieldValue | None = None
    invoice_date: FieldValue | None = None
    supplier_name: FieldValue | None = None
    customer_name: FieldValue | None = None
    subtotal: FieldValue | None = None
    tax: FieldValue | None = None
    total: FieldValue | None = None
    currency: FieldValue | None = None
    line_items: list[RawLineItem] = Field(default_factory=list)


class LineItem(BaseModel):
    description: str | None = None
    quantity: float | None = None
    unit_price: float | None = None
    amount: float | None = None


class InvoiceData(BaseModel):
    invoice_number: str | None = None
    invoice_date: str | None = None      # ISO format YYYY-MM-DD
    supplier_name: str | None = None
    customer_name: str | None = None
    subtotal: float | None = None
    tax: float | None = None
    total: float | None = None
    currency: str | None = None          # ISO 4217 code, e.g. USD, BDT
    line_items: list[LineItem] = Field(default_factory=list)


SCALAR_FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name",
                 "subtotal", "tax", "total", "currency"]
AMOUNT_FIELDS = ["subtotal", "tax", "total"]
