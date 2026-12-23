"""Pydantic schemas for structured invoice extraction and verification."""

from typing import Literal, Optional
from pydantic import BaseModel, Field

ConfidenceLevel = Literal["high", "medium", "low"]
TriageStatus = Literal["SAFE_TO_APPROVE", "NEEDS_HUMAN_LOOK", "HOLD_DO_NOT_PAY"]
CheckStatus = Literal["PASS", "WARN", "FAIL"]


class LineItem(BaseModel):
    """Single line item on a supplier invoice."""

    description: str = Field(description="Item or service description")
    quantity: Optional[float] = Field(default=None, description="Quantity billed")
    unit_price: Optional[float] = Field(default=None, description="Price per unit")
    tax_amount: Optional[float] = Field(default=0.0, description="Line-level tax if shown")
    line_total: Optional[float] = Field(default=None, description="Line total amount")
    confidence: ConfidenceLevel = Field(
        default="high",
        description="Extraction confidence for this line item",
    )


class FieldConfidences(BaseModel):
    """Per-field extraction confidence reported by the vision model."""

    vendor_name: ConfidenceLevel = "high"
    invoice_number: ConfidenceLevel = "high"
    issue_date: ConfidenceLevel = "high"
    due_date: ConfidenceLevel = "high"
    po_number: ConfidenceLevel = "high"
    currency: ConfidenceLevel = "high"
    subtotal: ConfidenceLevel = "high"
    tax_total: ConfidenceLevel = "high"
    grand_total: ConfidenceLevel = "high"


class ExtractedInvoice(BaseModel):
    """Structured invoice payload extracted by the AI model."""

    vendor_name: Optional[str] = Field(default=None, description="Supplier or vendor name")
    vendor_tax_id: Optional[str] = Field(default=None, description="ABN, VAT, EIN, or Tax ID")
    vendor_address: Optional[str] = Field(default=None, description="Supplier billing address")
    invoice_number: Optional[str] = Field(default=None, description="Unique invoice number")
    po_number: Optional[str] = Field(default=None, description="Council Purchase Order number")
    issue_date: Optional[str] = Field(default=None, description="Invoice issue date in YYYY-MM-DD")
    due_date: Optional[str] = Field(default=None, description="Payment due date in YYYY-MM-DD")
    currency: Optional[str] = Field(default=None, description="3-letter ISO currency code, e.g. AUD, USD, GBP")
    line_items: list[LineItem] = Field(default_factory=list)
    subtotal: Optional[float] = Field(default=None, description="Subtotal before tax")
    tax_total: Optional[float] = Field(default=None, description="Total tax/GST/VAT amount")
    grand_total: Optional[float] = Field(default=None, description="Final total payable")
    bank_bsb_or_routing: Optional[str] = Field(default=None, description="BSB, sort code, or routing number")
    bank_account_number: Optional[str] = Field(default=None, description="Bank account number or IBAN")
    document_type: Literal["invoice", "credit_note", "receipt", "other"] = Field(
        default="invoice",
        description="Classification of uploaded document",
    )
    scan_quality_notes: list[str] = Field(
        default_factory=list,
        description="Observations about legibility, skew, stamps, handwriting, or cropping",
    )
    field_confidences: FieldConfidences = Field(default_factory=FieldConfidences)


class CheckResult(BaseModel):
    """Outcome of a single deterministic verification rule."""

    name: str
    status: CheckStatus
    message: str
    details: Optional[str] = None


class TriageReport(BaseModel):
    """Overall triage decision and supporting verification checks."""

    triage_status: TriageStatus
    summary_reason: str
    checks: list[CheckResult]
    flagged_fields: list[str] = Field(default_factory=list)
    duplicate_matches: list[dict] = Field(default_factory=list)
