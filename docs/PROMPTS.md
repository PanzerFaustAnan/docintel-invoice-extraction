# AI prompts used by the system

The extraction prompt lives in `backend/app/extraction/prompts.py`. It is sent to an OpenAI-compatible chat API with `temperature = 0` and `response_format = json_object`.

## System prompt

See `SYSTEM_PROMPT` in `backend/app/extraction/prompts.py`. In short, it asks for:

- exactly the fields `invoice_number, invoice_date, supplier_name, customer_name, subtotal, tax, total, currency, line_items`;
- for every field, the value **and the exact text it was copied from** (`evidence`);
- `null` when a field is not clearly present, no guessing and no calculating missing values;
- ISO dates, plain numbers and ISO 4217 currency codes.

## User prompt

```
Extract the invoice fields from this document.

<document>
=== Page 1 ===
...page text...
</document>
```

Documents longer than 30,000 characters keep the first 20,000 and the last 10,000 characters (header and totals), with a marker in between.

## How the answer is checked (not trusted)

The LLM's answer is never stored as-is. `backend/app/extraction/extractor.py`:

1. validates the JSON against a Pydantic schema (one retry if it does not match);
2. checks that each text value and its evidence can be found in the document text;
3. checks that each amount is printed in the document;
4. drops anything that fails these checks (stored as `null`, status `unverified`), which the validation step then reports.
