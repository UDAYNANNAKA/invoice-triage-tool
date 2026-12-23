# The Invoice That Almost Got Paid: Nannaka Uday

## The problem, in my words
A city council's accounts payable team receives hundreds of supplier invoices every week as PDFs and scans. Clerks currently retype them into the payment system manually, which is slow and error-prone — and recently caused an invoice to be paid twice.

The goal is not just "OCR with an LLM." A clerk needs to **trust** what the tool extracts, immediately see **what is safe to approve** versus **what needs a human look** or **must be held**, and catch **duplicate invoices** and **math discrepancies** before money leaves the council's account.

## Questions I asked (and the answers), and questions I'd still ask
See [docs/QUESTIONS_AND_ASSUMPTIONS.md](docs/QUESTIONS_AND_ASSUMPTIONS.md) for the full list. Key questions I would ask the council before production rollout:
1. **Duplicate root cause:** Was last month's double payment the same PDF uploaded twice, or a supplier resending with a slightly altered invoice number? Is there an existing ERP ledger we can query?
2. **PO policy:** Are all invoices required to have a Purchase Order number, or are small/emergency invoices exempt?
3. **Data residency & privacy:** Invoices contain supplier bank details (BSB/account, ABN). Can images be sent to OpenAI's API, or is a regional Azure OpenAI / on-premise model required?
4. **Volume & page count:** How many invoices are multi-page progress claims vs. 1-page PDFs or phone photos?

## Assumptions I made
- **Human-in-the-loop always:** The tool triages and pre-fills fields; a clerk always reviews side-by-side and clicks Approve, Hold, or Reject.
- **Never trust AI math:** Vision models extract fields, while deterministic Python rules verify line-item math, subtotal + tax = grand total (within `±0.05` rounding tolerance), date ordering, and duplicates.
- **Three clear triage states:**
  - `SAFE_TO_APPROVE` (green): High confidence, all required fields present, math reconciles, dates valid, no duplicate found.
  - `NEEDS_HUMAN_LOOK` (amber): Missing optional fields (e.g. PO number), medium confidence, scan quality warnings, or credit notes.
  - `HOLD_DO_NOT_PAY` (red): Duplicate/near-duplicate detected, math mismatch, missing critical fields (`vendor_name`, `invoice_number`, `issue_date`, `grand_total`), or `due_date < issue_date`.
- **SQLite ledger:** A local `invoices.db` stores approved/held invoices (seeded with 2 baseline records) so duplicate detection works immediately.

## What I built and how to run it
I built a **Streamlit + SQLite + OpenAI Vision** web application with:
- **Multimodal Extraction (`src/extractor.py`, `src/pdf_utils.py`):** Renders PDFs (via PyMuPDF) and images (via Pillow, with EXIF orientation fix) and calls OpenAI Structured Outputs (`gpt-4o-mini` / `gpt-4o`) to extract header fields, line items, per-field confidence, and scan quality notes. Includes an **Offline Demo Mode** for the 6 bundled sample invoices so reviewers can test without an API key.
- **Deterministic Verification Engine (`src/verifier.py`):** Runs 6 independent checks (Document Type, Required Fields, Math & Reconciliation, Duplicate Detection, Date Validation, AI Confidence & Legibility).
- **Duplicate & Audit Ledger (`src/database.py`):** Checks exact file SHA-256 hash, normalized `(vendor, invoice_number)`, and fuzzy invoice/amount similarity against SQLite.
- **Side-by-Side Clerk UI (`app.py`):** Shows the rendered invoice on the left and triage status, flagged fields, editable form/line items, Re-run Verification, Approve/Hold/Reject actions, and JSON/CSV export on the right.

### Run locally
```bash
git clone <your-repo-url>
cd invoice-triage-tool
pip install -r requirements.txt
# Optional: set your OpenAI API key (or enter it in the sidebar / use Offline Demo Mode)
# copy .env.example .env
streamlit run app.py
```

### Deploy on Streamlit Community Cloud (Free Hosting)
1. Push this repo to GitHub.
2. Go to [share.streamlit.io](https://share.streamlit.io), select the repo and `app.py`.
3. Optionally add `OPENAI_API_KEY` in Streamlit Secrets (or use Offline Demo Mode / sidebar input).

## How I checked it works
- **Unit tests:** `python -m pytest -v` — **8/8 tests passing** (`tests/test_verifier.py`).
- **End-to-end sample suite:** `python -m scripts.run_verification` across **6 generated test invoices** (`sample_invoices/`), covering clean PDF, duplicate invoice, math mismatch, skewed/noisy scan without PO, missing invoice number + handwriting, and credit note.
- Full details of what was tested, what got flagged, and bugs fixed during testing are in [docs/VERIFICATION_LOG.md](docs/VERIFICATION_LOG.md).

## How I used AI tools
I used an AI coding assistant (Antigravity) to:
1. Design the architecture separating **probabilistic AI extraction** (`extractor.py`) from **deterministic financial/duplicate verification** (`verifier.py` + `database.py`).
2. Scaffold the Pydantic schemas, Streamlit side-by-side UI, and `reportlab`/Pillow test invoice generator.
3. Write pytest cases and debug a Windows SQLite file-lock issue (`WinError 32` due to unclosed `sqlite3.connect` in `TemporaryDirectory`) and a PyMuPDF `fitz` deprecation warning.

Every line of verification logic, schema design, and test assertion was reviewed and executed locally.

## What I'd do next with more time
1. **ERP & PO Lookup Integration:** Validate extracted `po_number` and `vendor_tax_id` against the council's real vendor master and open PO table.
2. **Bounding-Box Highlighting:** Highlight the exact region on the invoice image when a clerk clicks a flagged field.
3. **Live OpenAI Vision Evaluation:** Benchmark `gpt-4o-mini` vs `gpt-4o` on 50+ real-world scanned council invoices and track field-level precision/recall.
4. **Role-Based Auth & Audit Trail:** Add clerk login and immutable approval timestamps for local government audit compliance.

## Demo: <link to a 3–5 minute video>
*(Add your Loom / screen recording link or live Streamlit Cloud URL here before submitting.)*
