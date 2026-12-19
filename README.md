# Document Intelligence System

Processes invoices and other financial documents (PDF, images, Excel, CSV), extracts structured invoice data with an LLM, validates it and makes it searchable through a REST API and a React interface.

Work in progress. Setup:

```bash
cp .env.example .env
docker compose up -d --build
curl http://localhost:8000/health
```
