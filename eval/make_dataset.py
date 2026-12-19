"""Create a labeled test set of invoices in every supported format.

Each invoice is generated from known values, so the correct answer ("label") is known
exactly. The same invoice can be written as a digital PDF, a noisy scanned image, a TIFF,
an Excel file or a CSV. A few files are broken on purpose (corrupted, wrong total,
duplicate, missing fields) to test failure handling and validation.

Run:  python eval/make_dataset.py        (writes eval/data/ and eval/data/labels.json)
"""
import json
import random
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pymupdf as fitz
from PIL import Image, ImageFilter

OUT = Path(__file__).parent / "data"
rng = random.Random(42)

SUPPLIERS = ["ACME Supplies Ltd", "Delta Traders", "Northwind Medical Co", "Bengal Office Mart",
             "Crescent Pharma Distributors", "Bluebird Logistics", "Orion Tech Solutions", "Lotus Stationers"]
CUSTOMERS = ["Brightside Clinic", "Green Valley Hospital", "Cottage Home Care", "Sunrise Diagnostics",
             "Riverside Nursing Home", "Metro Health Centre"]
ITEMS = [("Printer paper A4", 5.0), ("Toner cartridge", 40.0), ("Nitrile gloves (box)", 8.5),
         ("Surgical masks (box)", 6.0), ("Hand sanitizer 500ml", 3.25), ("Blood pressure monitor", 55.0),
         ("Office chair", 120.0), ("USB keyboard", 15.0), ("Delivery charge", 20.0), ("Thermometer", 12.5)]
# Three invoice "templates": different wording, date formats and tax names
TEMPLATES = [
    {"no": "Invoice No:", "date": "Date:", "fmt": "%Y-%m-%d", "tax": "VAT 15%", "rate": 0.15, "bill": "Bill To:"},
    {"no": "Invoice #", "date": "Invoice Date:", "fmt": "%d %B %Y", "tax": "GST 10%", "rate": 0.10, "bill": "Customer:"},
    {"no": "Bill Number:", "date": "Issued:", "fmt": "%b %d, %Y", "tax": "Sales Tax 5%", "rate": 0.05, "bill": "Sold To:"},
]
CURRENCIES = [("USD", "$"), ("BDT", "Tk"), ("EUR", "EUR")]


def make_invoice(i: int) -> dict:
    template = TEMPLATES[i % 3]
    currency, symbol = CURRENCIES[i % 3]
    items = []
    for name, price in rng.sample(ITEMS, rng.randint(2, 5)):
        qty = rng.randint(1, 20)
        items.append({"description": name, "quantity": float(qty), "unit_price": price,
                      "amount": round(qty * price, 2)})
    subtotal = round(sum(it["amount"] for it in items), 2)
    tax = round(subtotal * template["rate"], 2)
    issued = date(2026, 1, 1) + timedelta(days=rng.randint(0, 330))
    return {
        "template": template, "symbol": symbol,
        "label": {
            "invoice_number": f"INV-{2026}{i:04d}", "invoice_date": issued.isoformat(),
            "supplier_name": SUPPLIERS[i % len(SUPPLIERS)], "customer_name": CUSTOMERS[i % len(CUSTOMERS)],
            "subtotal": subtotal, "tax": tax, "total": round(subtotal + tax, 2), "currency": currency,
            "line_items": items,
        },
    }


def invoice_lines(inv: dict, total_override: float | None = None, drop: tuple = ()) -> list[str]:
    t, lab, s = inv["template"], inv["label"], inv["symbol"]
    issued = date.fromisoformat(lab["invoice_date"]).strftime(t["fmt"])
    lines = [lab["supplier_name"], "123 Business Road, Dhaka", "", "INVOICE", "",
             f"{t['no']} {lab['invoice_number']}", f"{t['date']} {issued}"]
    if "customer_name" not in drop:
        lines.append(f"{t['bill']} {lab['customer_name']}")
    lines += ["", "Description                      Qty    Unit Price      Amount"]
    for it in lab["line_items"]:
        lines.append(f"{it['description']:<32} {int(it['quantity']):>3}  {it['unit_price']:>10,.2f}  {it['amount']:>10,.2f}")
    lines += ["", f"Subtotal: {s} {lab['subtotal']:,.2f}"]
    if "tax" not in drop:
        lines.append(f"{t['tax']}: {s} {lab['tax']:,.2f}")
    total = total_override if total_override is not None else lab["total"]
    lines += [f"Total Due: {s} {total:,.2f} ({lab['currency']})", "", "Thank you for your business."]
    return lines


def write_pdf(path: Path, lines: list[str], split_pages: bool = False) -> None:
    doc = fitz.open()
    chunks = [lines[:12], lines[12:]] if split_pages else [lines]
    for chunk in chunks:
        page = doc.new_page()
        page.insert_text((56, 72), "\n".join(chunk), fontsize=10, fontname="cour")
    doc.save(path)


def scan(lines: list[str], seed: int) -> Image.Image:
    """Render the invoice like a cheap scan: low resolution, noise, blur, slight tilt."""
    tmp = fitz.open()
    page = tmp.new_page()
    page.insert_text((56, 72), "\n".join(lines), fontsize=10, fontname="cour")
    pix = page.get_pixmap(dpi=150, colorspace=fitz.csGRAY)
    img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    r = random.Random(seed)
    img = img.rotate(r.uniform(-2.5, 2.5), expand=True, fillcolor=255)
    arr = np.array(img).astype(np.int16) + np.random.default_rng(seed).normal(0, 18, img.size[::-1]).astype(np.int16)
    return Image.fromarray(arr.clip(0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.6)).convert("RGB")


def write_excel(path: Path, inv: dict) -> None:
    lab = inv["label"]
    head = pd.DataFrame([["Supplier", lab["supplier_name"]], ["Invoice No", lab["invoice_number"]],
                         ["Invoice Date", lab["invoice_date"]], ["Customer", lab["customer_name"]],
                         ["Currency", lab["currency"]]])
    items = pd.DataFrame([{"Description": it["description"], "Qty": it["quantity"],
                           "Unit Price": it["unit_price"], "Amount": it["amount"]} for it in lab["line_items"]])
    totals = pd.DataFrame([["Subtotal", lab["subtotal"]], ["Tax", lab["tax"]], ["Total", lab["total"]]])
    with pd.ExcelWriter(path) as writer:
        head.to_excel(writer, sheet_name="Invoice", index=False, header=False)
        items.to_excel(writer, sheet_name="Invoice", index=False, startrow=7)
        totals.to_excel(writer, sheet_name="Invoice", index=False, header=False, startrow=9 + len(items))
        pd.DataFrame([["Payment terms", "30 days"]]).to_excel(writer, sheet_name="Notes", index=False, header=False)


def write_csv(path: Path, inv: dict) -> None:
    lab = inv["label"]
    rows = [{"Invoice No": lab["invoice_number"], "Invoice Date": lab["invoice_date"],
             "Supplier": lab["supplier_name"], "Customer": lab["customer_name"],
             "Description": it["description"], "Qty": it["quantity"], "Unit Price": it["unit_price"],
             "Amount": it["amount"], "Subtotal": lab["subtotal"], "Tax": lab["tax"], "Total": lab["total"],
             "Currency": lab["currency"]} for it in lab["line_items"]]
    pd.DataFrame(rows).to_csv(path, index=False)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    labels = {}

    def add(name, inv, **extra):
        labels[name] = {"expected": inv["label"] if inv else None, "should_fail": False,
                        "expected_issues": [], "needs_review": False, **extra}

    n = 0
    for k in range(10):                                        # digital PDFs (3 of them 2 pages long)
        inv = make_invoice(n); n += 1
        write_pdf(OUT / f"digital_{k:02d}.pdf", invoice_lines(inv), split_pages=k < 3)
        add(f"digital_{k:02d}.pdf", inv)
    for k in range(6):                                         # scanned images, PNG and JPG
        inv = make_invoice(n); n += 1
        name = f"scan_{k:02d}." + ("png" if k % 2 else "jpg")
        scan(invoice_lines(inv), seed=k).save(OUT / name)
        add(name, inv)
    for k in range(2):                                         # scanned PDF (image only) and TIFF
        inv = make_invoice(n); n += 1
        img = scan(invoice_lines(inv), seed=100 + k)
        if k == 0:
            img_path = OUT / "tmp.png"; img.save(img_path)
            doc = fitz.open(); page = doc.new_page(); page.insert_image(page.rect, filename=str(img_path))
            doc.save(OUT / "scanned_pdf_00.pdf"); img_path.unlink(); add("scanned_pdf_00.pdf", inv)
        else:
            img.save(OUT / "scan_tiff_00.tiff"); add("scan_tiff_00.tiff", inv)
    for k in range(3):                                         # Excel
        inv = make_invoice(n); n += 1
        write_excel(OUT / f"sheet_{k:02d}.xlsx", inv); add(f"sheet_{k:02d}.xlsx", inv)
    for k in range(2):                                         # CSV
        inv = make_invoice(n); n += 1
        write_csv(OUT / f"export_{k:02d}.csv", inv); add(f"export_{k:02d}.csv", inv)

    # ---- edge cases ----
    inv = make_invoice(n); n += 1                              # total printed wrong on the invoice
    wrong = round(inv["label"]["total"] + 25, 2)
    write_pdf(OUT / "edge_wrong_total.pdf", invoice_lines(inv, total_override=wrong))
    add("edge_wrong_total.pdf", inv | {"label": dict(inv["label"], total=wrong)},
        expected_issues=["total_mismatch"], needs_review=True)

    inv = make_invoice(n); n += 1                              # no tax line and no customer
    write_pdf(OUT / "edge_missing_fields.pdf", invoice_lines(inv, drop=("tax", "customer_name")))
    label = dict(inv["label"], tax=None, customer_name=None, total=inv["label"]["total"])
    add("edge_missing_fields.pdf", {"label": label}, expected_issues=["missing_field", "total_mismatch"],
        needs_review=True)

    first = make_invoice(0)                                    # same invoice as digital_00, re-sent
    write_pdf(OUT / "edge_duplicate.pdf", invoice_lines(first) + ["COPY"])
    add("edge_duplicate.pdf", first, expected_issues=["duplicate_invoice"], needs_review=True)

    (OUT / "edge_corrupted.pdf").write_bytes(b"%PDF-1.4\n" + bytes(rng.getrandbits(8) for _ in range(2000)))
    add("edge_corrupted.pdf", None, should_fail=True)
    (OUT / "edge_truncated.xlsx").write_bytes((OUT / "sheet_00.xlsx").read_bytes()[:300])
    add("edge_truncated.xlsx", None, should_fail=True)

    (OUT / "labels.json").write_text(json.dumps(labels, indent=2))
    print(f"Wrote {len(labels)} files to {OUT}")


if __name__ == "__main__":
    main()
