"""OpenAI multimodal invoice extraction with structured Pydantic output and offline demo fallback."""

import base64
import os
from typing import Optional

from openai import OpenAI

from src.models import ExtractedInvoice, FieldConfidences, LineItem

SYSTEM_PROMPT = """You are a careful accounts-payable document extraction assistant for a city council.
Your job is to extract structured invoice data from the provided page image(s) (and any embedded PDF text if provided).

Rules:
1. Never guess or invent missing numbers or invoice numbers. If a field is not visible or is illegible, return null and set its confidence to "low".
2. Normalize dates to YYYY-MM-DD when possible.
3. Extract every line item with description, quantity, unit_price, tax_amount (if shown per line), and line_total.
4. Set field_confidences honestly:
   - "high": crystal clear, unambiguous
   - "medium": slightly blurry, skewed, unusual formatting, or partially obscured
   - "low": illegible, handwritten/smudged, stamped over, or ambiguous
5. Record any scan/layout issues in scan_quality_notes (e.g., "skewed scan", "stamp obscures total", "handwritten PO", "low resolution").
6. Classify document_type as "invoice", "credit_note", "receipt", or "other".
"""


def extract_invoice_with_openai(
    png_pages: list[bytes],
    embedded_text: str = "",
    api_key: Optional[str] = None,
    model: str = "gpt-4o-mini",
) -> ExtractedInvoice:
    """Call OpenAI Vision with Structured Outputs to extract invoice fields."""
    key = api_key or os.getenv("OPENAI_API_KEY")
    if not key:
        raise RuntimeError(
            "OPENAI_API_KEY is not set. Enter your OpenAI API key in the sidebar or use Demo Mode."
        )

    client = OpenAI(api_key=key)

    user_content: list[dict] = [
        {
            "type": "text",
            "text": (
                "Extract all invoice fields from these page image(s). "
                + (
                    f"\n\nEmbedded PDF text (use only as a cross-check; trust the visual image if they differ):\n{embedded_text[:4000]}"
                    if embedded_text
                    else ""
                )
            ),
        }
    ]

    for page_bytes in png_pages:
        b64 = base64.b64encode(page_bytes).decode("ascii")
        user_content.append(
            {
                "type": "image_url",
                "image_url": {
                    "url": f"data:image/png;base64,{b64}",
                    "detail": "high",
                },
            }
        )

    completion = client.beta.chat.completions.parse(
        model=model,
        temperature=0.0,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
        response_format=ExtractedInvoice,
    )

    parsed = completion.choices[0].message.parsed
    if parsed is None:
        raise RuntimeError("OpenAI returned an empty structured response.")
    return parsed


# Deterministic offline demo fixtures for the bundled sample_invoices/ so reviewers
# can test the full triage & verification UI even without an OpenAI API key.
DEMO_FIXTURES: dict[str, ExtractedInvoice] = {
    "01_clean_acme_supplies.pdf": ExtractedInvoice(
        vendor_name="Acme Office Supplies Pty Ltd",
        vendor_tax_id="ABN 42 118 904 321",
        vendor_address="140 Flinders St, Melbourne VIC 3000",
        invoice_number="INV-2026-1042",
        po_number="PO-44210",
        issue_date="2026-12-15",
        due_date="2027-01-14",
        currency="AUD",
        line_items=[
            LineItem(description="A4 Copy Paper (Box of 5 Reams)", quantity=20, unit_price=32.50, line_total=650.00, confidence="high"),
            LineItem(description="Black Laser Toner Cartridge", quantity=4, unit_price=115.00, line_total=460.00, confidence="high"),
            LineItem(description="Courier Delivery", quantity=1, unit_price=40.00, line_total=40.00, confidence="high"),
        ],
        subtotal=1150.00,
        tax_total=115.00,
        grand_total=1265.00,
        bank_bsb_or_routing="063-000",
        bank_account_number="12345678",
        document_type="invoice",
        scan_quality_notes=[],
        field_confidences=FieldConfidences(),
    ),
    "02_duplicate_metro_civil.pdf": ExtractedInvoice(
        vendor_name="Metro Civil Works Pty Ltd",
        vendor_tax_id="ABN 77 302 881 104",
        vendor_address="88 Industrial Rd, Geelong VIC 3220",
        invoice_number="MCW-2026-0891",
        po_number="PO-44102",
        issue_date="2026-12-01",
        due_date="2026-12-31",
        currency="AUD",
        line_items=[
            LineItem(description="Asphalt pothole patching — Ward 3", quantity=10, unit_price=400.00, line_total=4000.00, confidence="high"),
            LineItem(description="Traffic control crew (4 hrs)", quantity=1, unit_price=409.09, line_total=409.09, confidence="high"),
        ],
        subtotal=4409.09,
        tax_total=440.91,
        grand_total=4850.00,
        document_type="invoice",
        scan_quality_notes=[],
        field_confidences=FieldConfidences(),
    ),
    "03_math_mismatch_spark_elec.pdf": ExtractedInvoice(
        vendor_name="Sparkline Electrical Services",
        vendor_tax_id="ABN 19 554 210 889",
        invoice_number="SE-9088",
        po_number="PO-44255",
        issue_date="2026-12-18",
        due_date="2027-01-17",
        currency="AUD",
        line_items=[
            LineItem(description="LED Streetlight Replacement", quantity=6, unit_price=240.00, line_total=1440.00, confidence="high"),
            LineItem(description="Cherry Picker Hire (1 day)", quantity=1, unit_price=380.00, line_total=380.00, confidence="high"),
        ],
        subtotal=1820.00,
        tax_total=182.00,
        grand_total=2152.00,  # Intentional math error: 1820 + 182 = 2002.00!
        document_type="invoice",
        scan_quality_notes=[],
        field_confidences=FieldConfidences(),
    ),
    "04_messy_scan_noisy_plumbing.png": ExtractedInvoice(
        vendor_name="QuickFix Plumbing & Drain",
        vendor_tax_id="ABN 61 992 104 512",
        invoice_number="QF-3318",
        po_number=None,
        issue_date="2026-12-12",
        due_date="2026-12-26",
        currency="AUD",
        line_items=[
            LineItem(description="Emergency burst pipe repair — Town Hall", quantity=3, unit_price=165.00, line_total=495.00, confidence="medium"),
            LineItem(description="Copper fittings & valves", quantity=1, unit_price=85.00, line_total=85.00, confidence="medium"),
        ],
        subtotal=580.00,
        tax_total=58.00,
        grand_total=638.00,
        document_type="invoice",
        scan_quality_notes=["Skewed mobile photo scan", "Missing PO number", "Low contrast around line items"],
        field_confidences=FieldConfidences(
            vendor_name="high",
            invoice_number="medium",
            po_number="low",
            subtotal="medium",
            grand_total="high",
        ),
    ),
    "05_missing_fields_handwritten.png": ExtractedInvoice(
        vendor_name="Valley Catering Co.",
        invoice_number=None,
        po_number=None,
        issue_date="2026-12-19",
        due_date=None,
        currency="AUD",
        line_items=[
            LineItem(description="Council workshop lunch (25 pax)", quantity=25, unit_price=24.00, line_total=600.00, confidence="medium"),
        ],
        subtotal=600.00,
        tax_total=60.00,
        grand_total=660.00,
        document_type="invoice",
        scan_quality_notes=["Invoice number missing/cropped", "Handwritten note in margin"],
        field_confidences=FieldConfidences(
            invoice_number="low",
            po_number="low",
            due_date="low",
        ),
    ),
    "06_credit_note_greenscape.pdf": ExtractedInvoice(
        vendor_name="GreenScape Parks & Maintenance",
        vendor_tax_id="ABN 33 410 778 220",
        invoice_number="CN-2026-019",
        po_number="PO-44019",
        issue_date="2026-12-20",
        due_date="2026-12-20",
        currency="AUD",
        line_items=[
            LineItem(description="Credit for rained-off mowing session", quantity=1, unit_price=-350.00, line_total=-350.00, confidence="high"),
        ],
        subtotal=-350.00,
        tax_total=-35.00,
        grand_total=-385.00,
        document_type="credit_note",
        scan_quality_notes=[],
        field_confidences=FieldConfidences(),
    ),
}


def extract_invoice_demo(filename: str) -> ExtractedInvoice:
    """Return a pre-computed extraction for bundled sample invoices."""
    if filename in DEMO_FIXTURES:
        return DEMO_FIXTURES[filename].model_copy(deep=True)
    raise RuntimeError(
        f"No offline demo fixture for '{filename}'. Provide an OpenAI API key to extract arbitrary files."
    )
