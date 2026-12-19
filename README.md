# Document Intelligence System

Upload invoices and other financial documents (PDF, JPG, PNG, TIFF, XLSX, XLS, CSV). The system reads them (text extraction, or OCR for scans), extracts the invoice fields with an LLM, checks every value against the document, validates the numbers, flags documents that need a person, and makes everything searchable by keyword or meaning, through a REST API and a React interface.

| Assignment task | Where it is |
| --- | --- |
| 1. Document processing | `backend/app/ingestion/`: PyMuPDF text, Tesseract OCR with image clean-up, pandas for sheets, corrupted-file handling |
| 2. AI extraction | `backend/app/extraction/`: LLM with structured JSON + evidence check, so values are never invented |
| 3. Validation | `backend/app/validation/rules.py`: missing fields, bad numbers, totals, line items, duplicates |
| 4. Backend API | `backend/app/api/routes.py` + background worker `backend/app/worker.py` |
| 5. Database and search | `backend/app/models.py`, PostgreSQL full-text search + pgvector semantic search |
| 6. Frontend | `frontend/` (React + Vite) |
| 7. Testing and evaluation | `backend/tests/` (pytest), `eval/` (labeled dataset, metrics, `REPORT.md`) |

Architecture diagram: [docs/architecture.md](docs/architecture.md) · Database schema: [docs/database.md](docs/database.md) · Prompts: [docs/PROMPTS.md](docs/PROMPTS.md) · AI disclosure: [docs/AI_DISCLOSURE.md](docs/AI_DISCLOSURE.md)

## Quick start

Requirements: Docker with Docker Compose (on Windows: Docker inside WSL2), and an API key for any OpenAI-compatible LLM.

```bash
cp .env.example .env          # then put your key in LLM_API_KEY (see "LLM provider" below)
docker compose up -d --build  # starts db, api, worker and frontend
```

- Frontend: http://localhost:5173
- API docs (Swagger): http://localhost:8000/docs
- Health check: `curl http://localhost:8000/health`

The first processed document downloads the embedding model (~130 MB) once.

### LLM provider

Any API that speaks the OpenAI chat format works. Set three values in `.env`:

| Provider | `LLM_BASE_URL` | Example `LLM_MODEL` |
| --- | --- | --- |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` |
| Groq | `https://api.groq.com/openai/v1` | `openai/gpt-oss-120b` |
| Google Gemini | `https://generativelanguage.googleapis.com/v1beta/openai/` | `gemini-2.0-flash` |

## Using it

1. Open the frontend, choose several files and press **Upload**.
2. Watch the progress bars (reading → extracting → validating → indexing).
3. Click a document to see the extracted fields (each marked found / missing / unverified / corrected), line items, validation errors and the processing history.
4. Correct a wrong value and press **Save corrections**: validation runs again.
5. Failed documents show the reason and a **Reprocess** button.
6. The **Search** tab searches all documents by keyword or by meaning.

## API

| Method | Path | What it does |
| --- | --- | --- |
| POST | `/documents` | Upload one or more files (multipart field `files`). Returns accepted and rejected files |
| GET | `/documents` | List with filters: `status`, `needs_review`, `supplier`, `invoice_number`, `date_from`, `date_to`, `min_total`, `max_total`, `q` (keywords) |
| GET | `/documents/{id}` | Status, progress, extracted data, field status, validation issues, history |
| GET | `/documents/{id}/text` | Extracted text of every page / sheet |
| PATCH | `/documents/{id}/extraction` | Manual correction, e.g. `{"fields": {"total": 149.5}}`; re-validates |
| POST | `/documents/{id}/reprocess` | Put a failed (or done) document back in the queue |
| GET | `/search?q=...&mode=keyword\|semantic` | Page-level search results with score and snippet |
| GET | `/health` | Liveness check |

If `API_KEY` is set in `.env`, every request must send the header `X-API-Key`.

## Tests

The tests use a real PostgreSQL database (a separate test database) and replace the LLM and the embedding model with fakes, so no API key is needed.

```bash
docker compose exec db createdb -U docintel docintel_test     # once
docker compose exec api pytest -v | tee docs/test-results.txt     # TEST_DATABASE_URL comes from .env
```

They cover: PDF text, scanned PDF OCR, noisy and tilted photos, multi-page TIFF, Excel with several sheets, CSV, corrupted / renamed / empty / password-protected files, LLM extraction and the evidence check, LLM failures and retries, every validation rule, the API end to end (upload → worker → result), corrections, reprocessing, duplicates, filters, keyword and semantic search, API key, and the evaluation metrics.

## Evaluation

```bash
docker compose exec api python /eval/make_dataset.py   # 28 labeled files in eval/data/
docker compose exec api python /eval/run_eval.py       # uploads them, waits, scores them
```

This writes `eval/REPORT.md` with the measured field accuracy (overall, per field, per file type), document success rate, failure rate, needs-review accuracy and processing times. The dataset contains digital PDFs (some multi-page), noisy scanned JPG/PNG, a scanned PDF, a TIFF, Excel, CSV, and deliberate edge cases: wrong total, missing fields, a duplicate invoice and two corrupted files.

## Design decisions

| Decision | Why | Alternative considered |
| --- | --- | --- |
| Python + FastAPI for the whole backend | OCR, pandas and LLM libraries are Python; one language for API and processing | Node/NestJS API + Python workers: two languages, more moving parts |
| PostgreSQL + pgvector | One database for metadata, JSON results, full-text search and vectors | MongoDB + a separate vector DB: more services to run and keep in sync |
| Database table as the job queue (`SKIP LOCKED`) | Reliable, safe for several workers, no extra service at this scale | Redis + Celery/BullMQ: the next step at higher volume |
| Text layer first, OCR only for pages without text | Digital PDFs are read exactly and fast; OCR only where needed | OCR everything: slower and less accurate |
| LLM must return evidence; code verifies it | Prevents invented values: anything not found in the text becomes `null` + `unverified` | Trusting the LLM output |
| Validation in plain Python | Same input, same result; easy to test and explain | Asking the LLM to check the maths |
| Local embeddings (fastembed, bge-small) | No cost per call, works without a second API key, fast on CPU | OpenAI embeddings |

## Security

- Optional API key on every endpoint (`X-API-Key`).
- Uploads: allowed extensions only, size limit (`MAX_UPLOAD_MB`, default 50), file content checked against its extension, stored under a generated name (never the user's file name), streamed to disk in 1 MB chunks.
- Secrets only in `.env` (git-ignored); SQL through SQLAlchemy with bound parameters; CORS limited to the frontend origin.
- Not done (would be needed in production): user accounts and roles, HTTPS termination, virus scanning of uploads, rate limiting.

## Limitations

- One invoice per document is assumed. A 1000-page PDF is read completely and fully searchable, but the LLM sees only its first 20k and last 10k characters, so a file containing many separate invoices would need splitting first.
- OCR quality depends on the scan; handwriting and very low-resolution photos will fail or be flagged.
- Pages of one document are processed one after another; parallelism is across documents (more workers).
- PDF ↔ PDF and PDF ↔ Excel cross-verification from the scenario is not implemented; duplicate detection (same file, or same supplier + invoice number) is.
- The evaluation set is synthetic and small.

## Project structure

```
backend/
  app/
    ingestion/     reading files: loaders.py, ocr.py
    extraction/    schema.py, prompts.py, llm.py, extractor.py
    validation/    rules.py
    api/           routes.py, schemas.py
    pipeline.py    the four steps for one document
    worker.py      background worker (job queue)
    embeddings.py  local embedding model
    models.py      database tables
  tests/
frontend/          React + Vite interface
eval/              make_dataset.py, run_eval.py, REPORT.md
docs/              architecture, database schema, prompts, AI disclosure
```
