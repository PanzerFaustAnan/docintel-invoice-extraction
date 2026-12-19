"""Small helpers that create test files (digital PDF, scanned PDF, photo, TIFF, Excel, CSV)."""
import random
from pathlib import Path

import pymupdf as fitz
import numpy as np
import pandas as pd
from PIL import Image, ImageDraw, ImageFilter, ImageFont

INVOICE_LINES = [
    "ACME Supplies Ltd",
    "INVOICE",
    "Invoice No: INV-2041",
    "Date: 2026-11-03",
    "Bill To: Brightside Clinic",
    "Item  Qty  Unit Price  Amount",
    "Printer paper  10  5.00  50.00",
    "Toner cartridge  2  40.00  80.00",
    "Subtotal: 130.00",
    "VAT 15%: 19.50",
    "Total: 149.50 USD",
]


def make_digital_pdf(path: Path, lines=INVOICE_LINES, pages: int = 1) -> Path:
    doc = fitz.open()
    for _ in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), "\n".join(lines), fontsize=11)
    doc.save(path)
    return path


def render_image(lines=INVOICE_LINES, noise: bool = False, angle: float = 0.0) -> Image.Image:
    img = Image.new("RGB", (1240, 900), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=30)
    for i, line in enumerate(lines):
        draw.text((60, 50 + i * 70), line, fill="black", font=font)
    if angle:
        img = img.rotate(angle, expand=True, fillcolor="white")
    if noise:
        arr = np.array(img).astype(np.int16)
        rng = np.random.default_rng(0)
        arr += rng.normal(0, 25, arr.shape).astype(np.int16)
        img = Image.fromarray(arr.clip(0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8))
    return img


def make_image(path: Path, **kwargs) -> Path:
    render_image(**kwargs).save(path)
    return path


def make_scanned_pdf(path: Path) -> Path:
    """A PDF that contains only a picture of the invoice (no text layer)."""
    img_path = path.with_suffix(".png")
    make_image(img_path)
    doc = fitz.open()
    page = doc.new_page()
    page.insert_image(page.rect, filename=str(img_path))
    doc.save(path)
    img_path.unlink()
    return path


def make_tiff(path: Path, pages: int = 2) -> Path:
    frames = [render_image() for _ in range(pages)]
    frames[0].save(path, save_all=True, append_images=frames[1:])
    return path


def make_excel(path: Path) -> Path:
    header = pd.DataFrame([["Invoice No", "INV-3001"], ["Supplier", "Delta Traders"],
                           ["Customer", "Green Valley Hospital"], ["Date", "2026-10-15"]])
    items = pd.DataFrame({"Description": ["Gloves", "Masks"], "Qty": [100, 50],
                          "Unit Price": [0.5, 1.0], "Amount": [50.0, 50.0]})
    with pd.ExcelWriter(path) as writer:
        header.to_excel(writer, sheet_name="Invoice", index=False, header=False)
        items.to_excel(writer, sheet_name="Line items", index=False)
    return path


def make_csv(path: Path) -> Path:
    pd.DataFrame({"Description": ["Gloves", "Masks"], "Qty": [100, 50],
                  "Amount": [50.0, 50.0]}).to_csv(path, index=False)
    return path


def make_corrupted(path: Path) -> Path:
    data = bytearray(b"%PDF-1.7\n")
    data += bytes(random.Random(0).getrandbits(8) for _ in range(500))
    path.write_bytes(bytes(data))
    return path
