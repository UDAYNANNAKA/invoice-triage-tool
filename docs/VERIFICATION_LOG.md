# Verification Log

This log documents how the extraction, rendering, and deterministic triage engine were tested across **6 synthetic test invoices** (including messy scans, a duplicate, a math error, missing fields, and a credit note) plus **8 automated unit tests**.

## 1. Automated Unit Tests (`pytest`)

Command run:
```bash
python -m pytest -v
```
Result: **8 passed in 1.52s** (`tests/test_verifier.py`), covering:
- Clean invoice -> `SAFE_TO_APPROVE`
- Exact duplicate against ledger -> `HOLD_DO_NOT_PAY`
- Math mismatch (`subtotal + tax != grand_total`) -> `HOLD_DO_NOT_PAY`
- Messy/skewed scan with missing PO & medium/low confidence -> `NEEDS_HUMAN_LOOK`
- Missing critical field (`invoice_number`) -> `HOLD_DO_NOT_PAY`
- Credit note with negative total -> `NEEDS_HUMAN_LOOK`
- `due_date < issue_date` -> `HOLD_DO_NOT_PAY`
- Approving an invoice and re-uploading with altered spacing (`INV 2026 1042` vs `INV-2026-1042`) -> `HOLD_DO_NOT_PAY`

## 2. Sample Invoice Verification Results (6 Test Invoices)

Command run:
```bash
python -m scripts.run_verification
```
*(Run using `Offline Demo Fixtures` because `OPENAI_API_KEY` was not set in the local environment; PDF/image rendering via PyMuPDF/Pillow and all `verify_invoice()` checks ran live against the generated files.)*

| # | Test File | Scenario | Triage Result | What Was Flagged / Checked |
|---|---|---|---|---|
| 1 | `01_clean_acme_supplies.pdf` | Clean digital 1-page PDF (`INV-2026-1042`, `PO-44210`, `$1,265.00`) | `SAFE_TO_APPROVE` | All 6 checks passed: document type, required fields, math reconciliation (`1150 + 115 = 1265`), duplicate check, dates, high confidence. |
| 2 | `02_duplicate_metro_civil.pdf` | Already-paid invoice (`MCW-2026-0891`, `$4,850.00`) | `HOLD_DO_NOT_PAY` | **Duplicate Detection [FAIL]**: Matched Ledger #1 (`Metro Civil Works Pty Ltd / MCW-2026-0891`, same vendor, invoice number, issue date, and grand total). |
| 3 | `03_math_mismatch_spark_elec.pdf` | Overcharged/typo grand total (`$2,152.00` instead of `$2,002.00`) | `HOLD_DO_NOT_PAY` | **Math & Reconciliation [FAIL]**: `Subtotal (1820.00) + Tax (182.00) = 2002.00, but Grand Total is 2152.00.` |
| 4 | `04_messy_scan_noisy_plumbing.png` | Skewed (+2.4°), blurred, speckled scan with no PO number | `NEEDS_HUMAN_LOOK` | **Required Fields [WARN]**: `PO Number missing`. **AI Confidence & Legibility [WARN]**: `low confidence on po_number`, `medium confidence on invoice_number, subtotal`, uncertain line items, and scan quality notes. |
| 5 | `05_missing_fields_handwritten.png` | Cropped/skewed scan missing invoice number + handwritten margin note | `HOLD_DO_NOT_PAY` | **Required Fields [FAIL]**: `Missing critical field(s): Invoice Number`. **AI Confidence & Legibility [FAIL]**: `Low extraction confidence on critical field(s): invoice_number`. |
| 6 | `06_credit_note_greenscape.pdf` | Supplier credit note (`CN-2026-019`, `-$385.00`) | `NEEDS_HUMAN_LOOK` | **Document Type [WARN]**: `Document is a credit note or has a negative total — verify before posting.` |

## 3. Issues Found & Fixed During Testing

1. **Windows SQLite File Lock (`WinError 32`):** During `scripts/run_verification.py`, `with sqlite3.connect(db_path) as conn:` committed transactions without closing the connection, causing `TemporaryDirectory` cleanup to fail on Windows. Fixed by wrapping connections with `contextlib.closing(...)` in `src/database.py`.
2. **PyMuPDF Deprecation Warning:** Replaced `import fitz` with `import pymupdf` in `src/pdf_utils.py` to eliminate `FutureWarning`.
