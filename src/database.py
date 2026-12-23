"""SQLite persistence and duplicate invoice detection."""

from contextlib import closing
from datetime import UTC, datetime
from difflib import SequenceMatcher
import hashlib
import json
import re
import sqlite3
from typing import Optional

from src.models import ExtractedInvoice


def compute_file_hash(file_bytes: bytes) -> str:
    """Return SHA-256 hex digest of raw uploaded bytes."""
    return hashlib.sha256(file_bytes).hexdigest()


def normalize_vendor(name: Optional[str]) -> str:
    """Normalize vendor name for matching (lowercase, strip legal suffixes & punctuation)."""
    if not name:
        return ""
    cleaned = re.sub(r"[^a-z0-9\s]", " ", name.lower())
    tokens = [
        t
        for t in cleaned.split()
        if t not in {"pty", "ltd", "limited", "inc", "llc", "co", "corp", "plc", "the"}
    ]
    return " ".join(tokens).strip()


def normalize_invoice_number(inv_num: Optional[str]) -> str:
    """Normalize invoice number by stripping whitespace and common separators."""
    if not inv_num:
        return ""
    return re.sub(r"[^a-z0-9]", "", inv_num.lower())


def init_db(db_path: str) -> None:
    """Create the invoices ledger table if it does not exist."""
    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS invoices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                vendor_name TEXT,
                vendor_normalized TEXT,
                invoice_number TEXT,
                invoice_number_normalized TEXT,
                po_number TEXT,
                issue_date TEXT,
                due_date TEXT,
                currency TEXT,
                grand_total REAL,
                decision TEXT NOT NULL,
                triage_status TEXT NOT NULL,
                file_hash TEXT,
                filename TEXT,
                reviewer_notes TEXT,
                raw_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.commit()


def seed_demo_history(db_path: str) -> None:
    """Insert a small baseline of previously paid council invoices if ledger is empty."""
    init_db(db_path)
    with closing(sqlite3.connect(db_path)) as conn:
        count = conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0]
        if count > 0:
            return

        baseline = [
            {
                "vendor_name": "Metro Civil Works Pty Ltd",
                "invoice_number": "MCW-2026-0891",
                "po_number": "PO-44102",
                "issue_date": "2026-12-01",
                "due_date": "2026-12-31",
                "currency": "AUD",
                "grand_total": 4850.00,
                "decision": "APPROVED",
                "triage_status": "SAFE_TO_APPROVE",
                "filename": "mcw_0891_paid.pdf",
                "reviewer_notes": "Approved in November batch — road patching.",
            },
            {
                "vendor_name": "GreenScape Parks & Maintenance",
                "invoice_number": "GS-7742",
                "po_number": "PO-44019",
                "issue_date": "2026-11-18",
                "due_date": "2026-12-18",
                "currency": "AUD",
                "grand_total": 1925.00,
                "decision": "APPROVED",
                "triage_status": "SAFE_TO_APPROVE",
                "filename": "greenscape_7742.pdf",
                "reviewer_notes": "Approved for payment.",
            },
        ]

        now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        for row in baseline:
            conn.execute(
                """
                INSERT INTO invoices (
                    vendor_name, vendor_normalized, invoice_number, invoice_number_normalized,
                    po_number, issue_date, due_date, currency, grand_total,
                    decision, triage_status, file_hash, filename, reviewer_notes, raw_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row["vendor_name"],
                    normalize_vendor(row["vendor_name"]),
                    row["invoice_number"],
                    normalize_invoice_number(row["invoice_number"]),
                    row["po_number"],
                    row["issue_date"],
                    row["due_date"],
                    row["currency"],
                    row["grand_total"],
                    row["decision"],
                    row["triage_status"],
                    None,
                    row["filename"],
                    row["reviewer_notes"],
                    json.dumps(row),
                    now,
                ),
            )
        conn.commit()


def find_duplicate_candidates(
    db_path: str,
    vendor_name: Optional[str],
    invoice_number: Optional[str],
    grand_total: Optional[float],
    issue_date: Optional[str],
    file_hash: Optional[str] = None,
) -> list[dict]:
    """Search the ledger for exact or near-duplicate invoices."""
    init_db(db_path)
    v_norm = normalize_vendor(vendor_name)
    inv_norm = normalize_invoice_number(invoice_number)
    matches: list[dict] = []

    with closing(sqlite3.connect(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM invoices WHERE decision != 'REJECTED' ORDER BY id DESC"
        ).fetchall()

    for row in rows:
        match_reasons: list[str] = []
        severity = "WARN"

        if file_hash and row["file_hash"] and file_hash == row["file_hash"]:
            match_reasons.append("Exact same file bytes (SHA-256) already recorded")
            severity = "FAIL"

        row_v = row["vendor_normalized"] or ""
        row_inv = row["invoice_number_normalized"] or ""

        vendor_match = bool(v_norm and row_v and (v_norm == row_v or SequenceMatcher(None, v_norm, row_v).ratio() >= 0.85))

        if vendor_match and inv_norm and row_inv:
            if inv_norm == row_inv:
                match_reasons.append(f"Same vendor & invoice number ({row['invoice_number']})")
                severity = "FAIL"
            elif SequenceMatcher(None, inv_norm, row_inv).ratio() >= 0.8:
                match_reasons.append(
                    f"Same vendor & very similar invoice number ({row['invoice_number']} vs {invoice_number})"
                )

        if vendor_match and grand_total is not None and row["grand_total"] is not None:
            if abs(float(grand_total) - float(row["grand_total"])) <= 0.02:
                if not match_reasons:
                    match_reasons.append(
                        f"Same vendor & identical total ({row['currency'] or ''} {row['grand_total']:.2f})"
                    )
                elif issue_date and row["issue_date"] == issue_date:
                    match_reasons.append("Same issue date & grand total")

        if match_reasons:
            matches.append(
                {
                    "id": row["id"],
                    "severity": severity,
                    "vendor_name": row["vendor_name"],
                    "invoice_number": row["invoice_number"],
                    "grand_total": row["grand_total"],
                    "issue_date": row["issue_date"],
                    "decision": row["decision"],
                    "created_at": row["created_at"],
                    "reasons": match_reasons,
                }
            )

    return matches


def save_invoice(
    db_path: str,
    invoice: ExtractedInvoice,
    decision: str,
    triage_status: str,
    filename: str,
    file_hash: Optional[str] = None,
    reviewer_notes: str = "",
) -> int:
    """Persist a reviewed invoice decision to the SQLite ledger."""
    init_db(db_path)
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    with closing(sqlite3.connect(db_path)) as conn:
        cursor = conn.execute(
            """
            INSERT INTO invoices (
                vendor_name, vendor_normalized, invoice_number, invoice_number_normalized,
                po_number, issue_date, due_date, currency, grand_total,
                decision, triage_status, file_hash, filename, reviewer_notes, raw_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                invoice.vendor_name,
                normalize_vendor(invoice.vendor_name),
                invoice.invoice_number,
                normalize_invoice_number(invoice.invoice_number),
                invoice.po_number,
                invoice.issue_date,
                invoice.due_date,
                invoice.currency,
                invoice.grand_total,
                decision,
                triage_status,
                file_hash,
                filename,
                reviewer_notes,
                invoice.model_dump_json(),
                now,
            ),
        )
        conn.commit()
        return int(cursor.lastrowid)


def list_invoices(db_path: str, limit: int = 100) -> list[dict]:
    """Return recent invoices from the ledger."""
    init_db(db_path)
    with closing(sqlite3.connect(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT id, vendor_name, invoice_number, po_number, issue_date, due_date,
                   currency, grand_total, decision, triage_status, filename, reviewer_notes, created_at
            FROM invoices
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]
