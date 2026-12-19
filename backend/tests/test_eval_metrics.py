"""The evaluation script's scoring logic must itself be correct, or the report means nothing."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "run_eval", Path(__file__).resolve().parents[2] / "eval" / "run_eval.py")
run_eval = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_eval)

EXPECTED = {"invoice_number": "INV-1", "invoice_date": "2026-01-02", "supplier_name": "ACME Ltd",
            "customer_name": None, "subtotal": 10.0, "tax": 1.0, "total": 11.0, "currency": "USD",
            "line_items": [{"amount": 4.0}, {"amount": 6.0}]}
LABELS = {
    "a.pdf": {"expected": EXPECTED, "should_fail": False, "expected_issues": [], "needs_review": False},
    "b.png": {"expected": EXPECTED, "should_fail": False, "expected_issues": [], "needs_review": False},
    "bad.pdf": {"expected": None, "should_fail": True, "expected_issues": [], "needs_review": False},
}


def done(**changes):
    extraction = dict(EXPECTED, **changes)
    return {"status": "done", "extraction": extraction, "needs_review": False, "issues": [], "processing_ms": 100}


def test_perfect_run():
    m = run_eval.compute_metrics(LABELS, {"a.pdf": done(), "b.png": done(),
                                          "bad.pdf": {"status": "failed", "processing_ms": 5}})
    assert m["success_rate"] == 1.0
    assert m["field_accuracy"] == 1.0
    assert m["broken_files_detected"] == 1


def test_wrong_and_invented_values_count_as_errors():
    m = run_eval.compute_metrics(LABELS, {"a.pdf": done(total=12.0, customer_name="Someone"),
                                          "b.png": done(supplier_name="acme ltd."),  # case/punctuation ok
                                          "bad.pdf": {"status": "failed"}})
    assert m["per_field_accuracy"]["total"] == 0.5
    assert m["per_field_accuracy"]["customer_name"] == 0.5
    assert m["per_field_accuracy"]["supplier_name"] == 1.0


def test_failed_valid_file_counts_against_success():
    m = run_eval.compute_metrics(LABELS, {"a.pdf": done(), "b.png": {"status": "failed", "error": "x"},
                                          "bad.pdf": {"status": "done", "extraction": {}}})
    assert m["success_rate"] == 0.5
    assert m["failure_rate"] == 0.5
    assert m["broken_files_detected"] == 0
