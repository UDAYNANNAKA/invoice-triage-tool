"""Deterministic verification engine for extracted invoices."""

from datetime import date, datetime, timedelta
from typing import Optional

from src.database import find_duplicate_candidates
from src.models import CheckResult, ExtractedInvoice, TriageReport


def _parse_date(value: Optional[str]) -> Optional[date]:
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(value.strip(), fmt).date()
        except ValueError:
            continue
    return None


def verify_invoice(
    invoice: ExtractedInvoice,
    db_path: str,
    file_hash: Optional[str] = None,
    tolerance: float = 0.05,
    reference_today: Optional[date] = None,
) -> TriageReport:
    """Run deterministic financial, duplicate, date, and confidence checks."""
    checks: list[CheckResult] = []
    flagged_fields: set[str] = set()
    today = reference_today or date.today()

    # 1. Document type check
    if invoice.document_type == "other":
        checks.append(
            CheckResult(
                name="Document Type",
                status="FAIL",
                message="Uploaded document does not appear to be an invoice.",
            )
        )
    elif invoice.document_type == "credit_note" or (
        invoice.grand_total is not None and invoice.grand_total < 0
    ):
        checks.append(
            CheckResult(
                name="Document Type",
                status="WARN",
                message="Document is a credit note or has a negative total — verify before posting.",
            )
        )
        flagged_fields.add("grand_total")
    else:
        checks.append(
            CheckResult(
                name="Document Type",
                status="PASS",
                message=f"Classified as {invoice.document_type}.",
            )
        )

    # 2. Required fields completeness
    critical_missing = []
    for field_name, label in [
        ("vendor_name", "Vendor Name"),
        ("invoice_number", "Invoice Number"),
        ("issue_date", "Issue Date"),
        ("grand_total", "Grand Total"),
    ]:
        val = getattr(invoice, field_name)
        if val is None or (isinstance(val, str) and not val.strip()):
            critical_missing.append(label)
            flagged_fields.add(field_name)

    if critical_missing:
        checks.append(
            CheckResult(
                name="Required Fields",
                status="FAIL",
                message=f"Missing critical field(s): {', '.join(critical_missing)}.",
            )
        )
    else:
        optional_warnings = []
        if not invoice.po_number:
            optional_warnings.append("PO Number missing")
            flagged_fields.add("po_number")
        if not invoice.due_date:
            optional_warnings.append("Due Date missing")
            flagged_fields.add("due_date")
        if not invoice.currency:
            optional_warnings.append("Currency ambiguous/missing")
            flagged_fields.add("currency")

        if optional_warnings:
            checks.append(
                CheckResult(
                    name="Required Fields",
                    status="WARN",
                    message=f"All critical fields present, but: {', '.join(optional_warnings)}.",
                )
            )
        else:
            checks.append(
                CheckResult(
                    name="Required Fields",
                    status="PASS",
                    message="All required and recommended header fields are present.",
                )
            )

    # 3. Line-item & total math reconciliation
    math_errors: list[str] = []
    line_sum = 0.0
    lines_with_totals = 0

    for idx, item in enumerate(invoice.line_items, start=1):
        if item.line_total is not None:
            line_sum += item.line_total
            lines_with_totals += 1
            if item.quantity is not None and item.unit_price is not None:
                expected = item.quantity * item.unit_price
                expected_with_tax = expected + (item.tax_amount or 0.0)
                if (
                    abs(expected - item.line_total) > tolerance
                    and abs(expected_with_tax - item.line_total) > tolerance
                ):
                    math_errors.append(
                        f"Line {idx} ('{item.description[:28]}'): {item.quantity} x {item.unit_price:.2f} = {expected:.2f}, but line total is {item.line_total:.2f}."
                    )

    if lines_with_totals > 0 and invoice.subtotal is not None:
        if abs(line_sum - invoice.subtotal) > tolerance:
            math_errors.append(
                f"Sum of line items ({line_sum:.2f}) does not match subtotal ({invoice.subtotal:.2f})."
            )
            flagged_fields.add("subtotal")

    if invoice.subtotal is not None and invoice.grand_total is not None:
        tax = invoice.tax_total if invoice.tax_total is not None else 0.0
        expected_grand = invoice.subtotal + tax
        if abs(expected_grand - invoice.grand_total) > tolerance:
            math_errors.append(
                f"Subtotal ({invoice.subtotal:.2f}) + Tax ({tax:.2f}) = {expected_grand:.2f}, but Grand Total is {invoice.grand_total:.2f}."
            )
            flagged_fields.update({"subtotal", "tax_total", "grand_total"})

    if math_errors:
        checks.append(
            CheckResult(
                name="Math & Reconciliation",
                status="FAIL",
                message="Invoice totals do not reconcile.",
                details=" | ".join(math_errors),
            )
        )
    else:
        checks.append(
            CheckResult(
                name="Math & Reconciliation",
                status="PASS",
                message="Line items, subtotal, tax, and grand total reconcile within tolerance.",
            )
        )

    # 4. Duplicate invoice detection
    duplicate_matches = find_duplicate_candidates(
        db_path=db_path,
        vendor_name=invoice.vendor_name,
        invoice_number=invoice.invoice_number,
        grand_total=invoice.grand_total,
        issue_date=invoice.issue_date,
        file_hash=file_hash,
    )
    if duplicate_matches:
        has_fail_dup = any(m["severity"] == "FAIL" for m in duplicate_matches)
        first = duplicate_matches[0]
        checks.append(
            CheckResult(
                name="Duplicate Detection",
                status="FAIL" if has_fail_dup else "WARN",
                message=(
                    f"Potential duplicate of ledger #{first['id']} ({first['vendor_name']} / {first['invoice_number']})."
                ),
                details="; ".join(first["reasons"]),
            )
        )
        flagged_fields.update({"vendor_name", "invoice_number"})
    else:
        checks.append(
            CheckResult(
                name="Duplicate Detection",
                status="PASS",
                message="No matching or near-duplicate invoices found in payment ledger.",
            )
        )

    # 5. Date sanity check
    issue_dt = _parse_date(invoice.issue_date)
    due_dt = _parse_date(invoice.due_date)
    date_warnings: list[str] = []
    date_failed = False

    if invoice.issue_date and not issue_dt:
        date_warnings.append(f"Unparseable issue date '{invoice.issue_date}'")
        flagged_fields.add("issue_date")
    if invoice.due_date and not due_dt:
        date_warnings.append(f"Unparseable due date '{invoice.due_date}'")
        flagged_fields.add("due_date")

    if issue_dt and due_dt and due_dt < issue_dt:
        date_failed = True
        date_warnings.append(f"Due date ({due_dt}) is earlier than issue date ({issue_dt})")
        flagged_fields.update({"issue_date", "due_date"})

    if issue_dt:
        if issue_dt > today + timedelta(days=2):
            date_warnings.append(f"Issue date ({issue_dt}) is in the future")
            flagged_fields.add("issue_date")
        elif issue_dt < today - timedelta(days=365):
            date_warnings.append(f"Issue date ({issue_dt}) is more than 1 year old")
            flagged_fields.add("issue_date")

    if date_failed:
        checks.append(
            CheckResult(
                name="Date Validation",
                status="FAIL",
                message="; ".join(date_warnings),
            )
        )
    elif date_warnings:
        checks.append(
            CheckResult(
                name="Date Validation",
                status="WARN",
                message="; ".join(date_warnings),
            )
        )
    else:
        checks.append(
            CheckResult(
                name="Date Validation",
                status="PASS",
                message="Invoice dates are valid and consistent.",
            )
        )

    # 6. AI confidence & scan legibility
    conf_dict = invoice.field_confidences.model_dump()
    critical_fields = {"vendor_name", "invoice_number", "grand_total"}
    low_critical = [f for f in critical_fields if conf_dict.get(f) == "low"]
    low_other = [f for f, c in conf_dict.items() if c == "low" and f not in critical_fields]
    med_fields = [f for f, c in conf_dict.items() if c == "medium"]
    low_line_items = [
        f"line_item_{i}"
        for i, li in enumerate(invoice.line_items, start=1)
        if li.confidence != "high"
    ]

    flagged_fields.update(low_critical + low_other + med_fields)

    if low_critical:
        checks.append(
            CheckResult(
                name="AI Confidence & Legibility",
                status="FAIL",
                message=f"Low extraction confidence on critical field(s): {', '.join(low_critical)}.",
                details="; ".join(invoice.scan_quality_notes) if invoice.scan_quality_notes else None,
            )
        )
    elif low_other or med_fields or low_line_items or invoice.scan_quality_notes:
        notes = []
        if low_other:
            notes.append(f"low confidence on {', '.join(low_other)}")
        if med_fields:
            notes.append(f"medium confidence on {', '.join(med_fields)}")
        if low_line_items:
            notes.append(f"uncertain {', '.join(low_line_items)}")
        if invoice.scan_quality_notes:
            notes.append("scan notes: " + "; ".join(invoice.scan_quality_notes))
        checks.append(
            CheckResult(
                name="AI Confidence & Legibility",
                status="WARN",
                message="Some fields or scan regions need visual verification.",
                details=" | ".join(notes),
            )
        )
    else:
        checks.append(
            CheckResult(
                name="AI Confidence & Legibility",
                status="PASS",
                message="High extraction confidence across all fields with clean legibility.",
            )
        )

    # Final triage status
    fail_checks = [c for c in checks if c.status == "FAIL"]
    warn_checks = [c for c in checks if c.status == "WARN"]

    if fail_checks:
        triage_status = "HOLD_DO_NOT_PAY"
        summary_reason = f"{len(fail_checks)} critical issue(s): " + "; ".join(
            c.name for c in fail_checks
        )
    elif warn_checks:
        triage_status = "NEEDS_HUMAN_LOOK"
        summary_reason = f"{len(warn_checks)} warning(s) require clerk review: " + "; ".join(
            c.name for c in warn_checks
        )
    else:
        triage_status = "SAFE_TO_APPROVE"
        summary_reason = "All automated checks passed — high confidence, math reconciles, no duplicate found."

    return TriageReport(
        triage_status=triage_status,
        summary_reason=summary_reason,
        checks=checks,
        flagged_fields=sorted(flagged_fields),
        duplicate_matches=duplicate_matches,
    )
