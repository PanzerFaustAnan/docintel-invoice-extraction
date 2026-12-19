# Database schema

PostgreSQL 16 with the `pgvector` extension. Tables are created by `app/db.py:init_db()` from the models in `app/models.py`.

```mermaid
erDiagram
    documents ||--o{ document_pages : has
    documents ||--o| extractions : has
    documents ||--o{ validation_issues : has
    documents ||--o{ processing_events : has

    documents {
        uuid id PK
        string filename
        string file_type
        string file_path
        string sha256 "finds exact duplicate files"
        int size_bytes
        string status "queued | processing | done | failed"
        string stage "reading | extracting | validating | indexing"
        int progress "0-100"
        int page_count
        bool needs_review
        text error
        int attempts
        int processing_ms
        timestamptz created_at
        timestamptz updated_at
    }
    document_pages {
        int id PK
        uuid document_id FK
        int page_no
        string label "sheet name"
        text text "full-text indexed (GIN)"
        string method "text | ocr | sheet | error"
        float ocr_confidence
        vector embedding "384 dims, pgvector"
    }
    extractions {
        int id PK
        uuid document_id FK "unique"
        jsonb data "all fields + line items"
        jsonb field_status "found | missing | unverified | corrected"
        string model
        bool corrected
        string invoice_number
        string supplier_name
        string customer_name
        string invoice_date
        numeric total
        string currency
    }
    validation_issues {
        int id PK
        uuid document_id FK
        string field
        string code
        string severity "error | warning"
        text message
    }
    processing_events {
        int id PK
        uuid document_id FK
        string event
        jsonb detail
        timestamptz created_at
    }
```

## Why this shape

- **One row per page** keeps very large documents manageable, gives page-level search results and lets OCR confidence be stored per page.
- **`extractions.data` is JSONB** so the full result (including line items) is stored as returned by the API, while the main fields are copied into normal columns that can be indexed and filtered (supplier, invoice number, date, total) and used for duplicate detection.
- **Keyword search** uses a GIN index on `to_tsvector('english', text)`; **semantic search** uses the `embedding` column with cosine distance. Both live in the same database, so there is no second system to keep in sync.
- **`processing_events`** is the history: upload, every step, failures, re-queues and manual corrections (with old and new values).
- **The documents table is also the job queue** (`status`, `attempts`, `updated_at`), which avoids running Redis at this size.
