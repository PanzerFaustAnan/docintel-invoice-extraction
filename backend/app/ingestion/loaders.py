"""Turn any supported file into a list of pages of text.

PDF        digital text with PyMuPDF; pages with (almost) no text are rendered and OCR'd
Images     JPG / PNG / TIFF (every frame of a multi-page TIFF) are OCR'd
Sheets     XLSX / XLS / CSV are read with pandas; every sheet becomes one "page"

Pages are produced one at a time (a generator), so a 1000-page PDF never has to sit
in memory at once and the caller can report progress after each page.
"""
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import pymupdf as fitz  # PyMuPDF
import numpy as np
import pandas as pd
from PIL import Image, ImageSequence, UnidentifiedImageError

from app.ingestion.ocr import ocr_image

SUPPORTED_TYPES = {"pdf", "jpg", "jpeg", "png", "tif", "tiff", "xlsx", "xls", "csv"}
MIN_TEXT_CHARS = 30   # a PDF page with less text than this is treated as scanned
OCR_DPI = 300         # render resolution for scanned PDF pages
MAX_SHEET_ROWS = 5000 # protects the LLM step from huge sheets

# First bytes ("magic numbers") of each format, to catch renamed or broken files
MAGIC = {
    "pdf": [b"%PDF"],
    "png": [b"\x89PNG"],
    "jpg": [b"\xff\xd8\xff"],
    "tif": [b"II*\x00", b"MM\x00*"],
    "xlsx": [b"PK\x03\x04"],
    "xls": [b"\xd0\xcf\x11\xe0"],
}


class IngestionError(Exception):
    """The file cannot be read (corrupted, wrong type, encrypted, empty)."""


@dataclass
class Page:
    page_no: int
    text: str
    method: str                      # text | ocr | sheet
    ocr_confidence: float | None = None
    label: str | None = None         # sheet name


def detect_file_type(path: str | Path) -> str:
    """Use the extension, then check the file really starts like that format."""
    path = Path(path)
    ext = path.suffix.lower().lstrip(".")
    ext = {"jpeg": "jpg", "tiff": "tif"}.get(ext, ext)
    if ext not in SUPPORTED_TYPES:
        raise IngestionError(f"Unsupported file type: .{ext}")
    if path.stat().st_size == 0:
        raise IngestionError("File is empty")
    if ext in MAGIC:
        with open(path, "rb") as f:
            head = f.read(8)
        if not any(head.startswith(m) for m in MAGIC[ext]):
            raise IngestionError(f"File content does not match .{ext} (corrupted or renamed file)")
    return ext


def load_document(path: str | Path) -> Iterator[Page]:
    file_type = detect_file_type(path)
    if file_type == "pdf":
        yield from _load_pdf(path)
    elif file_type in {"jpg", "png", "tif"}:
        yield from _load_image(path)
    else:
        yield from _load_spreadsheet(path, file_type)


def count_pages(path: str | Path) -> int | None:
    """Page count up front so progress can be shown as a percentage."""
    try:
        if detect_file_type(path) == "pdf":
            with fitz.open(path) as doc:
                return doc.page_count
    except Exception:
        return None
    return None


def _load_pdf(path) -> Iterator[Page]:
    try:
        doc = fitz.open(path)
    except Exception as exc:
        raise IngestionError(f"Cannot open PDF: {exc}") from exc
    if doc.needs_pass:
        raise IngestionError("PDF is password-protected")
    if doc.page_count == 0:
        raise IngestionError("PDF has no pages")

    with doc:
        for index in range(doc.page_count):
            try:
                page = doc.load_page(index)
                text = page.get_text("text").strip()
                if len(text) >= MIN_TEXT_CHARS:
                    yield Page(index + 1, text, "text")
                    continue
                # Scanned page: render it to an image and OCR it
                pix = page.get_pixmap(dpi=OCR_DPI)
                image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
                if pix.n == 4:
                    image = image[:, :, :3]
                ocr_text, conf = ocr_image(image)
                yield Page(index + 1, ocr_text, "ocr", conf)
            except IngestionError:
                raise
            except Exception as exc:
                # One damaged page should not lose the whole document
                yield Page(index + 1, "", "error", label=f"page unreadable: {exc}")


def _load_image(path) -> Iterator[Page]:
    try:
        img = Image.open(path)
        img.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise IngestionError(f"Cannot open image: {exc}") from exc

    for index, frame in enumerate(ImageSequence.Iterator(img)):  # TIFFs can have many pages
        rgb = np.array(frame.convert("RGB"))
        text, conf = ocr_image(rgb)
        yield Page(index + 1, text, "ocr", conf)


def _load_spreadsheet(path, file_type: str) -> Iterator[Page]:
    try:
        if file_type == "csv":
            sheets = {"csv": pd.read_csv(path, dtype=str, keep_default_na=False,
                                         encoding_errors="replace", on_bad_lines="skip")}
        else:
            engine = "openpyxl" if file_type == "xlsx" else "xlrd"
            sheets = pd.read_excel(path, sheet_name=None, dtype=str, header=None, engine=engine)
    except Exception as exc:
        raise IngestionError(f"Cannot read spreadsheet: {exc}") from exc

    for index, (name, df) in enumerate(sheets.items()):
        df = df.fillna("").head(MAX_SHEET_ROWS)
        df = df.loc[~(df == "").all(axis=1)]  # drop empty rows
        df = df.loc[:, ~(df == "").all(axis=0)]  # drop empty columns
        if df.empty:
            continue
        text = df.to_csv(sep="|", index=False, header=file_type == "csv").strip()
        yield Page(index + 1, text, "sheet", label=str(name))
