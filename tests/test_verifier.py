"""Unit tests for deterministic invoice verification and duplicate detection."""

from datetime import date
from pathlib import Path

from src.database import save_invoice, seed_demo_history
from src.extractor import DEMO_FIXTURES
from src.verifier import verify_invoice


def test_clean_invoice_is_safe_to_approve(tmp_path: Path) -> None:
    db = str(tmp_path / "test.db")
    seed_demo_history(db)
    inv = DEMO_FIXTURES["01_clean_acme_supplies.pdf"]
    report = verify_invoice(inv, db_path=db, reference_today=date(2026, 12, 23))
    assert report.triage_status == "SAFE_TO_APPROVE"
    assert all(c.status == "PASS" for c in report.checks)


def test_duplicate_invoice_is_held(tmp_path: Path) -> None:
    db = str(tmp_path / "test.db")
    seed_demo_history(db)
    inv = DEMO_FIXTURES["02_duplicate_metro_civil.pdf"]
    report = verify_invoice(inv, db_path=db, reference_today=date(2026, 12, 23))
    assert report.triage_status == "HOLD_DO_NOT_PAY"
    assert any(c.name == "Duplicate Detection" and c.status == "FAIL" for c in report.checks)


def test_math_mismatch_is_held(tmp_path: Path) -> None:
    db = str(tmp_path / "test.db")
    seed_demo_history(db)
    inv = DEMO_FIXTURES["03_math_mismatch_spark_elec.pdf"]
    report = verify_invoice(inv, db_path=db, reference_today=date(2026, 12, 23))
    assert report.triage_status == "HOLD_DO_NOT_PAY"
    assert any(c.name == "Math & Reconciliation" and c.status == "FAIL" for c in report.checks)


def test_messy_scan_needs_human_look(tmp_path: Path) -> None:
    db = str(tmp_path / "test.db")
    seed_demo_history(db)
    inv = DEMO_FIXTURES["04_messy_scan_noisy_plumbing.png"]
    report = verify_invoice(inv, db_path=db, reference_today=date(2026, 12, 23))
    assert report.triage_status == "NEEDS_HUMAN_LOOK"


def test_missing_invoice_number_is_held(tmp_path: Path) -> None:
    db = str(tmp_path / "test.db")
    seed_demo_history(db)
    inv = DEMO_FIXTURES["05_missing_fields_handwritten.png"]
    report = verify_invoice(inv, db_path=db, reference_today=date(2026, 12, 23))
    assert report.triage_status == "HOLD_DO_NOT_PAY"
    assert "invoice_number" in report.flagged_fields


def test_credit_note_needs_human_look(tmp_path: Path) -> None:
    db = str(tmp_path / "test.db")
    seed_demo_history(db)
    inv = DEMO_FIXTURES["06_credit_note_greenscape.pdf"]
    report = verify_invoice(inv, db_path=db, reference_today=date(2026, 12, 23))
    assert report.triage_status == "NEEDS_HUMAN_LOOK"


def test_due_date_before_issue_date_is_held(tmp_path: Path) -> None:
    db = str(tmp_path / "test.db")
    seed_demo_history(db)
    inv = DEMO_FIXTURES["01_clean_acme_supplies.pdf"].model_copy(
        update={"issue_date": "2026-12-20", "due_date": "2026-12-10"}
    )
    report = verify_invoice(inv, db_path=db, reference_today=date(2026, 12, 23))
    assert report.triage_status == "HOLD_DO_NOT_PAY"
    assert any(c.name == "Date Validation" and c.status == "FAIL" for c in report.checks)


def test_approving_invoice_blocks_resubmission(tmp_path: Path) -> None:
    db = str(tmp_path / "test.db")
    seed_demo_history(db)
    inv = DEMO_FIXTURES["01_clean_acme_supplies.pdf"]
    save_invoice(
        db,
        inv,
        decision="APPROVED",
        triage_status="SAFE_TO_APPROVE",
        filename="01_clean_acme_supplies.pdf",
        file_hash="abc123",
    )
    # Re-upload with slightly different invoice formatting ("INV 2026 1042")
    resub = inv.model_copy(update={"invoice_number": "INV 2026 1042"})
    report = verify_invoice(resub, db_path=db, reference_today=date(2026, 12, 23))
    assert report.triage_status == "HOLD_DO_NOT_PAY"
    assert any(c.name == "Duplicate Detection" and c.status == "FAIL" for c in report.checks)
