"""End-to-end tests: upload through the API, run the worker, read results back."""
from app.worker import process_next
from tests import fixtures as fx
from tests.test_extraction import GOOD_ANSWER, FakeLLM, fv


def upload(client, *paths):
    files = [("files", (p.name, p.read_bytes())) for p in paths]
    response = client.post("/documents", files=files)
    assert response.status_code == 201
    return response.json()


def test_upload_rejects_unsupported_types(client, tmp_path):
    good = fx.make_digital_pdf(tmp_path / "invoice.pdf")
    bad = tmp_path / "notes.txt"
    bad.write_text("hello")
    result = upload(client, good, bad)
    assert len(result["accepted"]) == 1
    assert result["accepted"][0]["status"] == "queued"
    assert result["rejected"][0]["filename"] == "notes.txt"


def test_full_flow_upload_process_read(client, tmp_path):
    doc_id = upload(client, fx.make_digital_pdf(tmp_path / "invoice.pdf"))["accepted"][0]["id"]

    assert process_next(llm=FakeLLM(GOOD_ANSWER)) is True
    assert process_next() is False   # queue is now empty

    detail = client.get(f"/documents/{doc_id}").json()
    assert detail["status"] == "done"
    assert detail["progress"] == 100
    assert detail["extraction"]["invoice_number"] == "INV-2041"
    assert detail["total"] == 149.5
    assert detail["needs_review"] is False
    assert [e["event"] for e in detail["events"]][:3] == ["uploaded", "started", "pages_read"]
    assert detail["pages"][0]["method"] == "text"


def test_corrupted_file_fails_and_can_be_reprocessed(client, tmp_path):
    doc_id = upload(client, fx.make_corrupted(tmp_path / "broken.pdf"))["accepted"][0]["id"]
    process_next(llm=FakeLLM(GOOD_ANSWER))

    detail = client.get(f"/documents/{doc_id}").json()
    assert detail["status"] == "failed"
    assert "Cannot open PDF" in detail["error"]

    response = client.post(f"/documents/{doc_id}/reprocess")
    assert response.status_code == 200
    assert response.json()["status"] == "queued"
    assert client.post(f"/documents/{doc_id}/reprocess").status_code == 409   # already queued


def test_llm_failure_is_recorded(client, tmp_path):
    from app.extraction.llm import LLMError

    doc_id = upload(client, fx.make_digital_pdf(tmp_path / "invoice.pdf"))["accepted"][0]["id"]
    process_next(llm=FakeLLM(LLMError("down"), LLMError("down")))
    detail = client.get(f"/documents/{doc_id}").json()
    assert detail["status"] == "failed"
    assert "LLM extraction failed" in detail["error"]


def test_wrong_total_is_flagged_then_fixed_by_correction(client, tmp_path):
    lines = [l if not l.startswith("Total") else "Total: 155.00 USD" for l in fx.INVOICE_LINES]
    doc_id = upload(client, fx.make_digital_pdf(tmp_path / "inv.pdf", lines=lines))["accepted"][0]["id"]
    process_next(llm=FakeLLM(dict(GOOD_ANSWER, total=fv("155.00", "Total: 155.00 USD"))))

    detail = client.get(f"/documents/{doc_id}").json()
    assert detail["needs_review"] is True
    assert "total_mismatch" in {i["code"] for i in detail["issues"]}

    response = client.patch(f"/documents/{doc_id}/extraction", json={"fields": {"total": 149.5}})
    assert response.status_code == 200
    fixed = response.json()
    assert fixed["needs_review"] is False
    assert fixed["field_status"]["total"] == "corrected"
    assert fixed["events"][-2]["event"] == "corrected"


def test_correction_rejects_bad_input(client, tmp_path):
    doc_id = upload(client, fx.make_digital_pdf(tmp_path / "invoice.pdf"))["accepted"][0]["id"]
    process_next(llm=FakeLLM(GOOD_ANSWER))
    url = f"/documents/{doc_id}/extraction"
    assert client.patch(url, json={"fields": {"colour": "red"}}).status_code == 422
    assert client.patch(url, json={"fields": {"invoice_date": "03/11/2026"}}).status_code == 422


def test_duplicate_invoice_is_flagged(client, tmp_path):
    first = fx.make_digital_pdf(tmp_path / "a.pdf")
    second = fx.make_digital_pdf(tmp_path / "b.pdf", lines=fx.INVOICE_LINES + ["Copy"])
    upload(client, first)
    process_next(llm=FakeLLM(GOOD_ANSWER))
    doc_id = upload(client, second)["accepted"][0]["id"]
    process_next(llm=FakeLLM(GOOD_ANSWER))
    detail = client.get(f"/documents/{doc_id}").json()
    assert "duplicate_invoice" in {i["code"] for i in detail["issues"]}


def test_filters_and_search(client, tmp_path):
    upload(client, fx.make_digital_pdf(tmp_path / "invoice.pdf"))
    process_next(llm=FakeLLM(GOOD_ANSWER))

    assert len(client.get("/documents", params={"supplier": "acme"}).json()) == 1
    assert len(client.get("/documents", params={"supplier": "nobody"}).json()) == 0
    assert len(client.get("/documents", params={"min_total": 100, "max_total": 200}).json()) == 1
    assert len(client.get("/documents", params={"q": "toner"}).json()) == 1

    keyword = client.get("/search", params={"q": "toner cartridge"}).json()
    assert keyword[0]["filename"] == "invoice.pdf"
    semantic = client.get("/search", params={"q": "printer toner", "mode": "semantic"}).json()
    assert semantic[0]["score"] > 0


def test_api_key_is_enforced_when_configured(client, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "api_key", "secret")
    assert client.get("/documents").status_code == 401
    assert client.get("/documents", headers={"X-API-Key": "secret"}).status_code == 200


def test_unknown_document_is_404(client):
    assert client.get("/documents/00000000-0000-0000-0000-000000000000").status_code == 404
