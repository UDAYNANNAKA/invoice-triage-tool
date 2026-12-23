"""Generate 6 realistic test invoices (clean PDFs, duplicate, math error, messy scans, credit note)."""

from pathlib import Path
import random

from PIL import Image, ImageDraw, ImageFilter
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "sample_invoices"


def _make_pdf_invoice(
    path: Path,
    title: str,
    vendor: str,
    abn: str,
    address: str,
    inv_num: str,
    po_num: str,
    issue_date: str,
    due_date: str,
    lines: list[tuple[str, str, str, str]],
    subtotal: str,
    tax: str,
    grand_total: str,
) -> None:
    c = canvas.Canvas(str(path), pagesize=A4)
    w, h = A4
    c.setFont("Helvetica-Bold", 18)
    c.drawString(50, h - 60, vendor)
    c.setFont("Helvetica", 10)
    c.drawString(50, h - 78, f"{abn}  |  {address}")

    c.setFont("Helvetica-Bold", 14)
    c.drawRightString(w - 50, h - 60, title)

    c.setFont("Helvetica", 10)
    y = h - 120
    c.drawString(50, y, "Bill To: City Council Accounts Payable")
    c.drawRightString(w - 50, y, f"Invoice #: {inv_num}")
    c.drawRightString(w - 50, y - 16, f"PO #: {po_num}")
    c.drawRightString(w - 50, y - 32, f"Issue Date: {issue_date}")
    c.drawRightString(w - 50, y - 48, f"Due Date: {due_date}")

    y -= 85
    c.setFont("Helvetica-Bold", 10)
    c.drawString(50, y, "Description")
    c.drawRightString(360, y, "Qty")
    c.drawRightString(440, y, "Unit Price")
    c.drawRightString(w - 50, y, "Line Total")
    c.line(50, y - 5, w - 50, y - 5)

    c.setFont("Helvetica", 10)
    y -= 24
    for desc, qty, unit, total in lines:
        c.drawString(50, y, desc)
        c.drawRightString(360, y, qty)
        c.drawRightString(440, y, unit)
        c.drawRightString(w - 50, y, total)
        y -= 20

    y -= 20
    c.line(340, y + 12, w - 50, y + 12)
    c.drawRightString(440, y, "Subtotal (AUD):")
    c.drawRightString(w - 50, y, subtotal)
    y -= 18
    c.drawRightString(440, y, "GST (10%):")
    c.drawRightString(w - 50, y, tax)
    y -= 20
    c.setFont("Helvetica-Bold", 11)
    c.drawRightString(440, y, "Grand Total (AUD):")
    c.drawRightString(w - 50, y, grand_total)

    c.setFont("Helvetica", 9)
    c.drawString(50, 70, "Payment Details: BSB 063-000 | Account 12345678")
    c.save()


def _make_messy_scan_plumbing(path: Path) -> None:
    img = Image.new("RGB", (900, 1150), (242, 239, 232))
    draw = ImageDraw.Draw(img)

    draw.text((60, 60), "QUICKFIX PLUMBING & DRAIN", fill=(30, 30, 30))
    draw.text((60, 90), "ABN 61 992 104 512", fill=(60, 60, 60))
    draw.text((620, 60), "TAX INVOICE", fill=(20, 20, 20))
    draw.text((620, 90), "Inv: QF-3318", fill=(30, 30, 30))
    draw.text((620, 115), "Date: 2026-12-12", fill=(30, 30, 30))
    draw.text((620, 140), "Due:  2026-12-26", fill=(30, 30, 30))
    draw.text((620, 165), "PO:   (not provided)", fill=(100, 40, 40))

    draw.line([(60, 220), (830, 220)], fill=(80, 80, 80), width=2)
    draw.text((60, 240), "Description                          Qty    Rate      Total", fill=(30, 30, 30))
    draw.text((60, 280), "Emergency burst pipe repair          3     165.00    495.00", fill=(45, 45, 45))
    draw.text((60, 315), "Copper fittings & valves             1      85.00     85.00", fill=(45, 45, 45))
    draw.line([(60, 360), (830, 360)], fill=(80, 80, 80), width=1)
    draw.text((540, 390), "Subtotal:  AUD 580.00", fill=(30, 30, 30))
    draw.text((540, 420), "GST 10%:   AUD  58.00", fill=(30, 30, 30))
    draw.text((540, 455), "TOTAL DUE: AUD 638.00", fill=(10, 10, 10))

    # Add realistic scan noise & slight skew
    rng = random.Random(42)
    for _ in range(1800):
        x = rng.randint(0, 899)
        y = rng.randint(0, 1149)
        c = rng.randint(150, 225)
        img.putpixel((x, y), (c, c, c))

    img = img.rotate(2.4, expand=False, fillcolor=(230, 227, 220))
    img = img.filter(ImageFilter.GaussianBlur(radius=0.7))
    img.save(path, format="PNG")


def _make_missing_fields_scan(path: Path) -> None:
    img = Image.new("RGB", (850, 900), (248, 246, 240))
    draw = ImageDraw.Draw(img)
    draw.text((50, 45), "VALLEY CATERING CO.", fill=(20, 20, 20))
    draw.text((50, 80), "Date: 19/12/2026", fill=(40, 40, 40))
    draw.text((50, 110), "Invoice #: [CROPPED / MISSING]", fill=(160, 30, 30))
    draw.text((50, 160), "Council workshop lunch (25 pax)   25 x $24.00 = $600.00", fill=(30, 30, 30))
    draw.text((50, 210), "GST: $60.00", fill=(30, 30, 30))
    draw.text((50, 245), "TOTAL: $660.00 AUD", fill=(10, 10, 10))
    draw.text((90, 340), "* Handwritten note: Paid? Check with Sarah *", fill=(30, 70, 160))
    img = img.rotate(-1.5, expand=False, fillcolor=(238, 236, 230))
    img.save(path, format="PNG")


def generate_all() -> None:
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Clean invoice
    _make_pdf_invoice(
        SAMPLES_DIR / "01_clean_acme_supplies.pdf",
        title="TAX INVOICE",
        vendor="Acme Office Supplies Pty Ltd",
        abn="ABN 42 118 904 321",
        address="140 Flinders St, Melbourne VIC 3000",
        inv_num="INV-2026-1042",
        po_num="PO-44210",
        issue_date="2026-12-15",
        due_date="2027-01-14",
        lines=[
            ("A4 Copy Paper (Box of 5 Reams)", "20", "$32.50", "$650.00"),
            ("Black Laser Toner Cartridge", "4", "$115.00", "$460.00"),
            ("Courier Delivery", "1", "$40.00", "$40.00"),
        ],
        subtotal="$1,150.00",
        tax="$115.00",
        grand_total="$1,265.00",
    )

    # 2. Duplicate invoice (already in baseline ledger)
    _make_pdf_invoice(
        SAMPLES_DIR / "02_duplicate_metro_civil.pdf",
        title="TAX INVOICE",
        vendor="Metro Civil Works Pty Ltd",
        abn="ABN 77 302 881 104",
        address="88 Industrial Rd, Geelong VIC 3220",
        inv_num="MCW-2026-0891",
        po_num="PO-44102",
        issue_date="2026-12-01",
        due_date="2026-12-31",
        lines=[
            ("Asphalt pothole patching — Ward 3", "10", "$400.00", "$4,000.00"),
            ("Traffic control crew (4 hrs)", "1", "$409.09", "$409.09"),
        ],
        subtotal="$4,409.09",
        tax="$440.91",
        grand_total="$4,850.00",
    )

    # 3. Math mismatch invoice
    _make_pdf_invoice(
        SAMPLES_DIR / "03_math_mismatch_spark_elec.pdf",
        title="TAX INVOICE",
        vendor="Sparkline Electrical Services",
        abn="ABN 19 554 210 889",
        address="12 Watt Ave, Ballarat VIC 3350",
        inv_num="SE-9088",
        po_num="PO-44255",
        issue_date="2026-12-18",
        due_date="2027-01-17",
        lines=[
            ("LED Streetlight Replacement", "6", "$240.00", "$1,440.00"),
            ("Cherry Picker Hire (1 day)", "1", "$380.00", "$380.00"),
        ],
        subtotal="$1,820.00",
        tax="$182.00",
        grand_total="$2,152.00",  # Should be $2,002.00!
    )

    # 4 & 5. Messy scans
    _make_messy_scan_plumbing(SAMPLES_DIR / "04_messy_scan_noisy_plumbing.png")
    _make_missing_fields_scan(SAMPLES_DIR / "05_missing_fields_handwritten.png")

    # 6. Credit note
    _make_pdf_invoice(
        SAMPLES_DIR / "06_credit_note_greenscape.pdf",
        title="CREDIT NOTE",
        vendor="GreenScape Parks & Maintenance",
        abn="ABN 33 410 778 220",
        address="5 Parkside Cres, Bendigo VIC 3550",
        inv_num="CN-2026-019",
        po_num="PO-44019",
        issue_date="2026-12-20",
        due_date="2026-12-20",
        lines=[
            ("Credit for rained-off mowing session", "1", "-$350.00", "-$350.00"),
        ],
        subtotal="-$350.00",
        tax="-$35.00",
        grand_total="-$385.00",
    )

    print(f"Generated 6 sample invoices in {SAMPLES_DIR}")


if __name__ == "__main__":
    generate_all()
