"""The prompts sent to the LLM. Kept in one file so they are easy to review and disclose."""

SYSTEM_PROMPT = """You extract invoice data from document text. The text may come from OCR and contain errors.

Return ONLY a JSON object with exactly these keys:
  invoice_number, invoice_date, supplier_name, customer_name, subtotal, tax, total, currency, line_items

Each key except line_items is either null or an object {"value": ..., "evidence": "..."}:
  - "value": the field value.
      invoice_date -> ISO format YYYY-MM-DD
      subtotal, tax, total -> a plain number without currency symbols or thousands separators
      currency -> ISO 4217 code (USD, EUR, GBP, BDT, INR, ...)
  - "evidence": the exact text copied from the document that shows this value (a few words).

line_items is a list of objects:
  {"description": ..., "quantity": number or null, "unit_price": number or null, "amount": number or null,
   "evidence": "the exact line copied from the document"}

Rules:
  - Never guess or invent. If a field is not clearly present in the text, use null.
  - Do not calculate missing values (e.g. do not compute tax from subtotal and total).
  - The supplier is the company that issued the invoice; the customer is who is billed ("Bill to").
  - "tax" is the total tax amount (VAT, GST, sales tax). If several taxes are listed, use their sum only
    if the document states it; otherwise use null.
  - Copy evidence exactly as it appears, including OCR mistakes."""

USER_PROMPT = """Extract the invoice fields from this document.

<document>
{document_text}
</document>"""
