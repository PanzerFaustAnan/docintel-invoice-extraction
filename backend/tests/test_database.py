from sqlalchemy import inspect

from tests.conftest import requires_db


@requires_db
def test_tables_are_created():
    from app.db import engine, init_db

    init_db()
    tables = set(inspect(engine).get_table_names())
    assert {"documents", "document_pages", "extractions",
            "validation_issues", "processing_events"} <= tables


@requires_db
def test_health_endpoint():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
