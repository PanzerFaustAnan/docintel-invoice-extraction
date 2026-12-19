"""Evaluate the running system on the labeled dataset.

1. Upload every file in eval/data through the API (like a user would).
2. Wait until the worker has processed all of them.
3. Compare the extracted fields with labels.json and measure time, success and failure.
4. Write eval/results.json (raw) and eval/REPORT.md (readable tables).

Run (inside the api container, after `python /eval/make_dataset.py`):
    docker compose exec api python /eval/run_eval.py
"""
import argparse
import json
import re
import statistics
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import httpx

HERE = Path(__file__).parent
FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name",
          "subtotal", "tax", "total", "currency"]


# ---------- comparison ----------

def same_text(a, b) -> bool:
    norm = lambda s: re.sub(r"[^a-z0-9]", "", str(s).lower())
    return norm(a) == norm(b)


def field_correct(name: str, expected, predicted) -> bool:
    if expected is None or predicted is None:
        return expected is None and predicted is None   # "nothing there" is correct only if truly nothing
    if name in ("subtotal", "tax", "total"):
        return abs(float(expected) - float(predicted)) <= 0.01
    return same_text(expected, predicted)


def items_correct(expected: list, predicted: list) -> bool:
    """Same number of items and the same amounts (order ignored)."""
    if len(expected) != len(predicted):
        return False
    exp = sorted(round(float(i["amount"]), 2) for i in expected)
    got = sorted(round(float(i["amount"] or 0), 2) for i in predicted)
    return exp == got


def compute_metrics(labels: dict, details: dict) -> dict:
    """labels: filename -> label entry; details: filename -> GET /documents/{id} response."""
    per_field = defaultdict(lambda: [0, 0])          # field -> [correct, total]
    per_type = defaultdict(lambda: {"files": 0, "done": 0, "fields_ok": 0, "fields": 0, "ms": []})
    rows, times = [], []
    outcome = defaultdict(int)
    review_ok = issues_ok = issue_checks = 0

    for name, label in labels.items():
        doc = details.get(name)
        ftype = name.rsplit(".", 1)[1].replace("jpeg", "jpg").replace("tiff", "tif")
        stats = per_type[ftype]
        stats["files"] += 1
        status = doc["status"] if doc else "missing"
        if doc and doc.get("processing_ms") is not None:
            times.append(doc["processing_ms"])
            stats["ms"].append(doc["processing_ms"])

        if label["should_fail"]:
            outcome["correctly_failed" if status == "failed" else "should_have_failed"] += 1
            rows.append({"file": name, "status": status, "fields_correct": "-", "note": "broken file on purpose"})
            continue
        if status != "done":
            outcome["unexpected_failure"] += 1
            for f in FIELDS:
                per_field[f][1] += 1
            per_field["line_items"][1] += 1
            stats["fields"] += len(FIELDS) + 1
            rows.append({"file": name, "status": status, "fields_correct": f"0/{len(FIELDS) + 1}",
                         "note": (doc or {}).get("error", "")})
            continue

        outcome["processed"] += 1
        stats["done"] += 1
        got = doc["extraction"]
        exp = label["expected"]
        wrong = []
        for f in FIELDS:
            ok = field_correct(f, exp[f], got.get(f))
            per_field[f][0] += ok
            per_field[f][1] += 1
            stats["fields_ok"] += ok
            stats["fields"] += 1
            if not ok:
                wrong.append(f"{f}: expected {exp[f]!r}, got {got.get(f)!r}")
        ok = items_correct(exp["line_items"], got.get("line_items", []))
        per_field["line_items"][0] += ok
        per_field["line_items"][1] += 1
        stats["fields_ok"] += ok
        stats["fields"] += 1
        if not ok:
            wrong.append(f"line_items: expected {len(exp['line_items'])}, got {len(got.get('line_items', []))}")

        review_ok += doc["needs_review"] == label["needs_review"]
        codes = {i["code"] for i in doc["issues"]}
        for code in label["expected_issues"]:
            issue_checks += 1
            issues_ok += code in codes
        n_ok = len(FIELDS) + 1 - len(wrong)
        rows.append({"file": name, "status": status, "fields_correct": f"{n_ok}/{len(FIELDS) + 1}",
                     "note": "; ".join(wrong)})

    total_files = len(labels)
    valid_files = sum(not l["should_fail"] for l in labels.values())
    all_correct = sum(c for c, _ in per_field.values())
    all_total = sum(t for _, t in per_field.values())
    return {
        "files": total_files,
        "valid_files": valid_files,
        "broken_files": total_files - valid_files,
        "success_rate": round(outcome["processed"] / valid_files, 4) if valid_files else None,
        "failure_rate": round((outcome["unexpected_failure"]) / valid_files, 4) if valid_files else None,
        "broken_files_detected": outcome["correctly_failed"],
        "field_accuracy": round(all_correct / all_total, 4) if all_total else None,
        "per_field_accuracy": {f: round(c / t, 4) for f, (c, t) in per_field.items() if t},
        "needs_review_flag_accuracy": round(review_ok / outcome["processed"], 4) if outcome["processed"] else None,
        "expected_issues_found": f"{issues_ok}/{issue_checks}",
        "processing_ms": {
            "mean": round(statistics.mean(times)) if times else None,
            "median": round(statistics.median(times)) if times else None,
            "max": max(times) if times else None,
        },
        "per_file_type": {t: {"files": s["files"], "processed": s["done"],
                              "field_accuracy": round(s["fields_ok"] / s["fields"], 4) if s["fields"] else None,
                              "median_ms": round(statistics.median(s["ms"])) if s["ms"] else None}
                          for t, s in sorted(per_type.items())},
        "rows": rows,
    }


# ---------- running against the API ----------

def run(api: str, api_key: str, timeout_s: int) -> tuple[dict, dict, float]:
    labels = json.loads((HERE / "data" / "labels.json").read_text())
    headers = {"X-API-Key": api_key} if api_key else {}
    client = httpx.Client(base_url=api, headers=headers, timeout=60)

    started = time.monotonic()
    ids = {}
    for name in sorted(labels):          # sorted: the duplicate test needs digital_00 first
        with open(HERE / "data" / name, "rb") as f:
            response = client.post("/documents", files=[("files", (name, f.read()))])
        response.raise_for_status()
        ids[name] = response.json()["accepted"][0]["id"]
    print(f"Uploaded {len(ids)} files, waiting for processing...")

    details = {}
    while time.monotonic() - started < timeout_s:
        pending = 0
        for name, doc_id in ids.items():
            if name in details:
                continue
            doc = client.get(f"/documents/{doc_id}").json()
            if doc["status"] in ("done", "failed"):
                details[name] = doc
            else:
                pending += 1
        if not pending:
            break
        print(f"  {len(details)}/{len(ids)} finished")
        time.sleep(3)
    return labels, details, time.monotonic() - started


def write_report(metrics: dict, wall_s: float, model: str) -> None:
    pct = lambda v: "n/a" if v is None else f"{v * 100:.1f}%"
    m = metrics
    lines = [
        "# Evaluation report", "",
        f"Run on {datetime.now():%Y-%m-%d %H:%M}, LLM: `{model}`. "
        f"Dataset: {m['files']} files generated by `eval/make_dataset.py` "
        f"({m['valid_files']} valid invoices, {m['broken_files']} broken on purpose). "
        "All numbers below are measured by `eval/run_eval.py`, not estimated.", "",
        "## Summary", "",
        "| Metric | Value |", "| --- | --- |",
        f"| Document success rate (valid files processed) | {pct(m['success_rate'])} |",
        f"| Failure rate (valid files that failed) | {pct(m['failure_rate'])} |",
        f"| Broken files correctly marked as failed | {m['broken_files_detected']}/{m['broken_files']} |",
        f"| Field extraction accuracy (all fields) | {pct(m['field_accuracy'])} |",
        f"| Needs-review flag correct | {pct(m['needs_review_flag_accuracy'])} |",
        f"| Expected validation issues found | {m['expected_issues_found']} |",
        f"| Processing time per document (mean / median / max) | {m['processing_ms']['mean']} / "
        f"{m['processing_ms']['median']} / {m['processing_ms']['max']} ms |",
        f"| Wall-clock time for the whole set | {wall_s:.0f} s |", "",
        "## Accuracy per field", "", "| Field | Accuracy |", "| --- | --- |",
        *[f"| {f} | {pct(v)} |" for f, v in m["per_field_accuracy"].items()], "",
        "## By file type", "", "| Type | Files | Processed | Field accuracy | Median time (ms) |",
        "| --- | --- | --- | --- | --- |",
        *[f"| {t} | {s['files']} | {s['processed']} | {pct(s['field_accuracy'])} | {s['median_ms']} |"
          for t, s in m["per_file_type"].items()], "",
        "## Every file", "", "| File | Status | Fields correct | Notes |", "| --- | --- | --- | --- |",
        *[f"| {r['file']} | {r['status']} | {r['fields_correct']} | {r['note']} |" for r in m["rows"]], "",
        "## How to read this", "",
        "- A field counts as correct only if it equals the label (amounts within 0.01, text ignoring case "
        "and punctuation). A missing value counts as correct only when the label is also empty.",
        "- Line items count as correct when the number of items and their amounts match.",
        "- Limitation: the invoices are synthetic (generated from templates), so real-world accuracy, "
        "especially on photos and unusual layouts, will be lower. The set is small (28 files).",
    ]
    (HERE / "REPORT.md").write_text("\n".join(lines) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--model", default=__import__("os").getenv("LLM_MODEL", "unknown"))
    args = parser.parse_args()

    labels, details, wall_s = run(args.api, args.api_key, args.timeout)
    metrics = compute_metrics(labels, details)
    (HERE / "results.json").write_text(json.dumps({"metrics": metrics, "wall_s": wall_s}, indent=2))
    write_report(metrics, wall_s, args.model)
    print(json.dumps({k: v for k, v in metrics.items() if k != "rows"}, indent=2))
    print("Report written to eval/REPORT.md")


if __name__ == "__main__":
    main()
