# Architecture

```mermaid
flowchart LR
    U[User] -->|upload, review, correct, search| FE[React frontend<br/>Vite, port 5173]
    FE -->|REST + JSON| API[FastAPI backend<br/>port 8000]
    API -->|save file| ST[(File storage<br/>volume)]
    API -->|documents status = queued| DB[(PostgreSQL 16<br/>+ pgvector)]
    W[Worker process<br/>1..N copies] -->|claim job<br/>FOR UPDATE SKIP LOCKED| DB
    W -->|read file| ST
    subgraph Pipeline inside the worker
        direction TB
        R[1. Read pages<br/>PyMuPDF / Tesseract OCR / pandas] --> X[2. Extract fields<br/>LLM + evidence check]
        X --> V[3. Validate<br/>rule-based checks, duplicates]
        V --> E[4. Embed pages<br/>fastembed bge-small]
    end
    W --- R
    X -->|OpenAI-compatible API| LLM[LLM provider]
    E -->|vectors| DB
    API -->|keyword: tsvector<br/>semantic: pgvector cosine| DB
```

## Request flow

1. **Upload** `POST /documents`: each file is checked (type, size), streamed to storage under a generated name, hashed (SHA-256) and saved as a `documents` row with `status = queued`. The API answers immediately; nothing slow happens in the request.
2. **Worker** (separate process, `python -m app.worker`) claims the oldest queued document with `SELECT … FOR UPDATE SKIP LOCKED`, so several workers can run in parallel without taking the same document.
3. **Pipeline**: read pages one by one (saving each, updating progress) → LLM extraction with evidence → verification against the text → validation rules → page embeddings. Every step writes a `processing_events` row.
4. **Result**: `status = done` (with `needs_review` if any validation error) or `status = failed` with the reason. Failed documents can be re-queued with `POST /documents/{id}/reprocess`.
5. **Review**: the frontend polls `GET /documents` while work is pending, shows the fields, issues and history, and sends corrections with `PATCH /documents/{id}/extraction`, which re-runs validation.

## Scaling

| Need | How |
| --- | --- |
| More documents per hour | `docker compose up -d --scale worker=4`: workers share the queue safely |
| Very large PDFs (1000 pages) | pages are read and saved one at a time (constant memory); progress is visible per page |
| Slow or failing LLM API | the client retries network errors twice and a bad JSON answer once; after that the document fails with a clear reason and can be reprocessed |
| Higher volume later | replace the database queue with Redis/BullMQ or a message broker, move files to object storage (S3), run OCR pages in parallel |
