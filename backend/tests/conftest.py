"""Shared test setup.

Database tests use a real PostgreSQL (with pgvector). Point TEST_DATABASE_URL at it,
or the tests that need a database are skipped. The LLM and the embedding model are
replaced by fakes, so no API key or model download is needed.
"""
import hashlib
import os
import re

import pytest

TEST_DB = os.getenv("TEST_DATABASE_URL")
if TEST_DB:
    os.environ["DATABASE_URL"] = TEST_DB  # must be set before app.config is imported

requires_db = pytest.mark.skipif(not TEST_DB, reason="TEST_DATABASE_URL not set")


def fake_embedding(text: str) -> list[float]:
    """Bag-of-words vector: texts sharing words get similar vectors. Good enough for tests."""
    vector = [0.0] * 384
    for word in re.findall(r"[a-z]+", text.lower()):
        vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % 384] += 1.0
    norm = sum(v * v for v in vector) ** 0.5 or 1.0
    return [v / norm for v in vector]


@pytest.fixture
def db(tmp_path, monkeypatch):
    """Empty database tables, files stored in a temporary folder, fake embeddings."""
    if not TEST_DB:
        pytest.skip("TEST_DATABASE_URL not set")
    from sqlalchemy import text

    from app import embeddings
    from app.config import settings
    from app.db import engine, init_db

    init_db()
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE documents, document_pages, extractions, "
                          "validation_issues, processing_events CASCADE"))
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path / "storage"))
    monkeypatch.setattr(settings, "api_key", "")
    monkeypatch.setattr(embeddings, "embed_passages", lambda texts: [fake_embedding(t) for t in texts])
    monkeypatch.setattr(embeddings, "embed_query", fake_embedding)
    yield


@pytest.fixture
def client(db):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c
