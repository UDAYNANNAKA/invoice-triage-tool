"""Streamlit web app for council accounts payable invoice extraction and triage."""

import json
import os
from pathlib import Path

from dotenv import load_dotenv
import pandas as pd
import streamlit as st

from src.database import compute_file_hash, init_db, list_invoices, save_invoice, seed_demo_history
from src.extractor import DEMO_FIXTURES, extract_invoice_demo, extract_invoice_with_openai
from src.models import ExtractedInvoice, LineItem
from src.pdf_utils import render_file_to_images
from src.verifier import verify_invoice

load_dotenv()

DB_PATH = os.getenv("INVOICE_DB_PATH", "invoices.db")
SAMPLES_DIR = Path(__file__).parent / "sample_invoices"

st.set_page_config(
    page_title="Council Invoice Triage",
    page_icon="🧾",
    layout="wide",
)

seed_demo_history(DB_PATH)


def _confidence_badge(level: str) -> str:
    return {"high": "🟢 high", "medium": "🟡 medium", "low": "🔴 low"}.get(level, level)


def _render_triage_banner(status: str, reason: str) -> None:
    if status == "SAFE_TO_APPROVE":
        st.success(f"**SAFE TO APPROVE** — {reason}", icon="✅")
    elif status == "NEEDS_HUMAN_LOOK":
        st.warning(f"**NEEDS HUMAN LOOK** — {reason}", icon="⚠️")
    else:
        st.error(f"**HOLD — DO NOT PAY** — {reason}", icon="🛑")


def main() -> None:
    st.title("🧾 Council Accounts Payable — Invoice Triage")
    st.caption(
        "Upload a supplier invoice (PDF or scan). AI extracts the fields; deterministic checks verify math, dates, and duplicates before payment."
    )

    with st.sidebar:
        st.header("Settings")
        env_key = os.getenv("OPENAI_API_KEY", "")
        default_mode = (
            "OpenAI Vision (gpt-4o-mini)"
            if env_key
            else "Offline Demo Mode (Sample Invoices)"
        )
        mode = st.radio(
            "Extraction Mode",
            [
                "OpenAI Vision (gpt-4o-mini)",
                "OpenAI Vision (gpt-4o)",
                "Offline Demo Mode (Sample Invoices)",
            ],
            index=[
                "OpenAI Vision (gpt-4o-mini)",
                "OpenAI Vision (gpt-4o)",
                "Offline Demo Mode (Sample Invoices)",
            ].index(default_mode),
        )

        api_key = ""
        if mode.startswith("OpenAI"):
            api_key = st.text_input(
                "OpenAI API Key",
                value=env_key,
                type="password",
                help="Stored only in your current browser session.",
            )

        st.divider()
        st.subheader("Sample Test Invoices")
        sample_files = sorted([p.name for p in SAMPLES_DIR.glob("*")]) if SAMPLES_DIR.exists() else []
        selected_sample = st.selectbox(
            "Load a bundled test invoice",
            ["(None — upload your own)"] + sample_files,
        )

        st.divider()
        ledger = list_invoices(DB_PATH)
        approved_cnt = sum(1 for r in ledger if r["decision"] == "APPROVED")
        held_cnt = sum(1 for r in ledger if r["decision"] == "HELD")
        st.metric("Recorded Invoices", len(ledger))
        col_a, col_b = st.columns(2)
        col_a.metric("Approved", approved_cnt)
        col_b.metric("Held", held_cnt)

    tab_review, tab_ledger = st.tabs(["📥 Review & Triage", "📚 Payment Ledger & Audit Log"])

    with tab_review:
        uploaded = st.file_uploader(
            "Upload invoice PDF or scan image",
            type=["pdf", "png", "jpg", "jpeg", "webp"],
        )

        file_bytes: bytes | None = None
        filename: str | None = None

        if uploaded is not None:
            file_bytes = uploaded.read()
            filename = uploaded.name
        elif selected_sample != "(None — upload your own)":
            sample_path = SAMPLES_DIR / selected_sample
            if sample_path.exists():
                file_bytes = sample_path.read_bytes()
                filename = selected_sample

        if not file_bytes or not filename:
            st.info(
                "Upload a PDF/image above or pick one of the **Sample Test Invoices** in the sidebar to begin."
            )
            return

        file_hash = compute_file_hash(file_bytes)
        file_key = f"{filename}:{file_hash[:12]}"

        try:
            png_pages, embedded_text = render_file_to_images(file_bytes, filename)
        except Exception as exc:
            st.error(f"Could not read file: {exc}")
            return

        left_col, right_col = st.columns([1, 1.15], gap="large")

        with left_col:
            st.subheader(f"Document Preview: `{filename}`")
            for idx, page_png in enumerate(png_pages, start=1):
                st.image(page_png, caption=f"Page {idx} of {len(png_pages)}", use_container_width=True)

            if embedded_text:
                with st.expander("Embedded PDF Text Layer"):
                    st.text(embedded_text[:3000])

        with right_col:
            st.subheader("Extraction & Verification")

            run_clicked = st.button("🔍 Extract & Verify Invoice", type="primary", use_container_width=True)
            if run_clicked or st.session_state.get("active_file_key") != file_key:
                if run_clicked or selected_sample != "(None — upload your own)":
                    with st.spinner("Reading invoice and running verification checks..."):
                        try:
                            if mode.startswith("Offline Demo Mode"):
                                extracted = extract_invoice_demo(filename)
                            else:
                                model_name = "gpt-4o" if "gpt-4o)" in mode else "gpt-4o-mini"
                                extracted = extract_invoice_with_openai(
                                    png_pages=png_pages,
                                    embedded_text=embedded_text,
                                    api_key=api_key,
                                    model=model_name,
                                )
                            st.session_state["active_file_key"] = file_key
                            st.session_state["extracted_invoice"] = extracted
                        except Exception as exc:
                            st.error(f"Extraction failed: {exc}")
                            if filename in DEMO_FIXTURES and not mode.startswith("Offline Demo Mode"):
                                st.info("Tip: Switch to **Offline Demo Mode** in the sidebar to test this sample without an API key.")
                            return

            invoice: ExtractedInvoice | None = st.session_state.get("extracted_invoice")
            if invoice is None:
                st.info("Click **Extract & Verify Invoice** to analyze this document.")
                return

            report = verify_invoice(invoice, db_path=DB_PATH, file_hash=file_hash)
            _render_triage_banner(report.triage_status, report.summary_reason)

            if report.duplicate_matches:
                with st.error("🚨 Duplicate / Resubmission Alert"):
                    for match in report.duplicate_matches:
                        st.markdown(
                            f"- **Ledger #{match['id']}** ({match['decision']} on {match['created_at']}): "
                            f"{match['vendor_name']} | `{match['invoice_number']}` | "
                            f"${match['grand_total']:.2f} — _{'; '.join(match['reasons'])}_"
                        )

            st.markdown("#### Automated Verification Checks")
            for chk in report.checks:
                icon = {"PASS": "✅", "WARN": "⚠️", "FAIL": "❌"}[chk.status]
                line = f"{icon} **{chk.name}**: {chk.message}"
                if chk.details:
                    line += f"\n  - _{chk.details}_"
                st.markdown(line)

            if invoice.scan_quality_notes:
                st.info("**Scan Quality Notes:** " + "; ".join(invoice.scan_quality_notes))

            st.divider()
            st.markdown("#### Review & Edit Extracted Fields")
            confs = invoice.field_confidences

            def _label(base: str, field_key: str) -> str:
                flag = " ⚠️" if field_key in report.flagged_fields else ""
                c = getattr(confs, field_key, "high")
                return f"{base}{flag} ({_confidence_badge(c)})"

            c1, c2 = st.columns(2)
            vendor_name = c1.text_input(_label("Vendor Name", "vendor_name"), value=invoice.vendor_name or "")
            invoice_number = c2.text_input(_label("Invoice Number", "invoice_number"), value=invoice.invoice_number or "")

            c3, c4, c5 = st.columns(3)
            po_number = c3.text_input(_label("PO Number", "po_number"), value=invoice.po_number or "")
            issue_date = c4.text_input(_label("Issue Date (YYYY-MM-DD)", "issue_date"), value=invoice.issue_date or "")
            due_date = c5.text_input(_label("Due Date (YYYY-MM-DD)", "due_date"), value=invoice.due_date or "")

            c6, c7, c8, c9 = st.columns(4)
            currency = c6.text_input(_label("Currency", "currency"), value=invoice.currency or "")
            subtotal = c7.number_input(_label("Subtotal", "subtotal"), value=float(invoice.subtotal or 0.0), step=0.01)
            tax_total = c8.number_input(_label("Tax / GST", "tax_total"), value=float(invoice.tax_total or 0.0), step=0.01)
            grand_total = c9.number_input(_label("Grand Total", "grand_total"), value=float(invoice.grand_total or 0.0), step=0.01)

            st.markdown("#### Line Items")
            line_rows = [
                {
                    "description": li.description,
                    "quantity": li.quantity,
                    "unit_price": li.unit_price,
                    "tax_amount": li.tax_amount or 0.0,
                    "line_total": li.line_total,
                    "confidence": li.confidence,
                }
                for li in invoice.line_items
            ]
            edited_df = st.data_editor(
                pd.DataFrame(line_rows) if line_rows else pd.DataFrame(columns=["description", "quantity", "unit_price", "tax_amount", "line_total", "confidence"]),
                num_rows="dynamic",
                use_container_width=True,
            )

            def _build_updated_invoice() -> ExtractedInvoice:
                updated_items = []
                for _, row in edited_df.iterrows():
                    if not str(row.get("description", "")).strip():
                        continue
                    updated_items.append(
                        LineItem(
                            description=str(row["description"]),
                            quantity=None if pd.isna(row.get("quantity")) else float(row["quantity"]),
                            unit_price=None if pd.isna(row.get("unit_price")) else float(row["unit_price"]),
                            tax_amount=0.0 if pd.isna(row.get("tax_amount")) else float(row["tax_amount"]),
                            line_total=None if pd.isna(row.get("line_total")) else float(row["line_total"]),
                            confidence=str(row.get("confidence") or "high") if str(row.get("confidence")) in {"high", "medium", "low"} else "high",
                        )
                    )
                return invoice.model_copy(
                    update={
                        "vendor_name": vendor_name.strip() or None,
                        "invoice_number": invoice_number.strip() or None,
                        "po_number": po_number.strip() or None,
                        "issue_date": issue_date.strip() or None,
                        "due_date": due_date.strip() or None,
                        "currency": currency.strip() or None,
                        "subtotal": subtotal,
                        "tax_total": tax_total,
                        "grand_total": grand_total,
                        "line_items": updated_items,
                    }
                )

            if st.button("🔄 Re-run Verification with Edits", use_container_width=True):
                st.session_state["extracted_invoice"] = _build_updated_invoice()
                st.rerun()

            reviewer_notes = st.text_input("Clerk Notes (optional)", placeholder="e.g., Verified PO with Parks team")

            b1, b2, b3 = st.columns(3)
            if b1.button("✅ Approve & Record", type="primary", use_container_width=True):
                updated = _build_updated_invoice()
                new_report = verify_invoice(updated, db_path=DB_PATH, file_hash=file_hash)
                row_id = save_invoice(
                    DB_PATH,
                    updated,
                    decision="APPROVED",
                    triage_status=new_report.triage_status,
                    filename=filename,
                    file_hash=file_hash,
                    reviewer_notes=reviewer_notes,
                )
                st.success(f"Approved and saved as Ledger #{row_id}. Future duplicates will be blocked.")

            if b2.button("⏸️ Hold for Investigation", use_container_width=True):
                updated = _build_updated_invoice()
                new_report = verify_invoice(updated, db_path=DB_PATH, file_hash=file_hash)
                row_id = save_invoice(
                    DB_PATH,
                    updated,
                    decision="HELD",
                    triage_status=new_report.triage_status,
                    filename=filename,
                    file_hash=file_hash,
                    reviewer_notes=reviewer_notes,
                )
                st.warning(f"Placed on hold as Ledger #{row_id}.")

            if b3.button("🗑️ Reject", use_container_width=True):
                updated = _build_updated_invoice()
                new_report = verify_invoice(updated, db_path=DB_PATH, file_hash=file_hash)
                row_id = save_invoice(
                    DB_PATH,
                    updated,
                    decision="REJECTED",
                    triage_status=new_report.triage_status,
                    filename=filename,
                    file_hash=file_hash,
                    reviewer_notes=reviewer_notes,
                )
                st.info(f"Marked as Rejected (Ledger #{row_id}).")

            export_payload = {
                "invoice": _build_updated_invoice().model_dump(),
                "triage": report.model_dump(),
            }
            st.download_button(
                "⬇️ Download Structured JSON",
                data=json.dumps(export_payload, indent=2),
                file_name=f"{Path(filename).stem}_triage.json",
                mime="application/json",
                use_container_width=True,
            )

    with tab_ledger:
        st.subheader("Payment Ledger & Audit Log")
        rows = list_invoices(DB_PATH, limit=200)
        if rows:
            df = pd.DataFrame(rows)
            st.dataframe(df, use_container_width=True, hide_index=True)
            st.download_button(
                "⬇️ Export Ledger CSV",
                data=df.to_csv(index=False),
                file_name="council_invoice_ledger.csv",
                mime="text/csv",
            )
        else:
            st.info("No invoices recorded yet.")

        if st.button("🔄 Reset Ledger to Baseline Demo State"):
            if os.path.exists(DB_PATH):
                os.remove(DB_PATH)
            init_db(DB_PATH)
            seed_demo_history(DB_PATH)
            st.success("Ledger reset to baseline.")
            st.rerun()


if __name__ == "__main__":
    main()
