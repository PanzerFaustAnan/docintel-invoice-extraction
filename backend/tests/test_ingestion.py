import pymupdf as fitz
import pytest

from app.ingestion import IngestionError, detect_file_type, load_document
from tests import fixtures as fx


def test_digital_pdf_uses_text_layer(tmp_path):
    pages = list(load_document(fx.make_digital_pdf(tmp_path / "a.pdf")))
    assert len(pages) == 1
    assert pages[0].method == "text"
    assert "INV-2041" in pages[0].text


def test_multi_page_pdf(tmp_path):
    pages = list(load_document(fx.make_digital_pdf(tmp_path / "a.pdf", pages=3)))
    assert [p.page_no for p in pages] == [1, 2, 3]


def test_scanned_pdf_falls_back_to_ocr(tmp_path):
    pages = list(load_document(fx.make_scanned_pdf(tmp_path / "scan.pdf")))
    assert pages[0].method == "ocr"
    assert "INV-2041" in pages[0].text
    assert pages[0].ocr_confidence > 50


def test_noisy_tilted_photo_is_readable(tmp_path):
    path = fx.make_image(tmp_path / "photo.jpg", noise=True, angle=3)
    text = list(load_document(path))[0].text
    assert "INV-2041" in text
    assert "149.50" in text


def test_multi_page_tiff(tmp_path):
    pages = list(load_document(fx.make_tiff(tmp_path / "scan.tiff", pages=2)))
    assert len(pages) == 2
    assert all(p.method == "ocr" for p in pages)


def test_excel_every_sheet_becomes_a_page(tmp_path):
    pages = list(load_document(fx.make_excel(tmp_path / "inv.xlsx")))
    assert [p.label for p in pages] == ["Invoice", "Line items"]
    assert "INV-3001" in pages[0].text
    assert "Gloves" in pages[1].text


def test_csv(tmp_path):
    pages = list(load_document(fx.make_csv(tmp_path / "items.csv")))
    assert pages[0].method == "sheet"
    assert "Masks" in pages[0].text


def test_corrupted_pdf_raises(tmp_path):
    with pytest.raises(IngestionError):
        list(load_document(fx.make_corrupted(tmp_path / "bad.pdf")))


def test_renamed_file_is_rejected(tmp_path):
    path = tmp_path / "fake.pdf"
    path.write_text("this is not a pdf")
    with pytest.raises(IngestionError, match="does not match"):
        detect_file_type(path)


def test_empty_and_unsupported_files(tmp_path):
    empty = tmp_path / "empty.png"
    empty.write_bytes(b"")
    with pytest.raises(IngestionError, match="empty"):
        detect_file_type(empty)
    doc = tmp_path / "notes.docx"
    doc.write_bytes(b"PK\x03\x04")
    with pytest.raises(IngestionError, match="Unsupported"):
        detect_file_type(doc)


def test_password_protected_pdf(tmp_path):
    path = fx.make_digital_pdf(tmp_path / "plain.pdf")
    locked = tmp_path / "locked.pdf"
    with fitz.open(path) as doc:
        doc.save(locked, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="secret")
    with pytest.raises(IngestionError, match="password"):
        list(load_document(locked))
