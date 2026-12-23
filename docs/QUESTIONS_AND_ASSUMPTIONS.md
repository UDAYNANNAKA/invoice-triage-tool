# Questions & Assumptions — City Council Accounts Payable

Because a city council's accounts team operates under strict audit, budget, and compliance rules, I documented the questions I would ask the council before rolling this out to production, along with the assumptions I made to scope and build this MVP.

## Questions I Would Ask the Council

1. **Duplicate Payment Root Cause & Scope**
   - *Question:* Last month's duplicate payment — was it the exact same PDF uploaded twice, the same invoice emailed to two departments, or a supplier resending with a slightly altered invoice number (e.g., `INV-1042` vs `INV-1042-A`)?
   - *Why it matters:* Determines whether file-hash checks are enough or whether we need normalized `(vendor, invoice_number)` + fuzzy amount/date matching across all historical payments.
   - *Question:* Does the council's ERP/payment system already have an API or CSV export of historical paid invoices we should check against?

2. **Purchase Order (PO) & Approval Policy**
   - *Question:* Are all supplier invoices required to reference a valid Purchase Order number, or are utilities/emergency repairs exempt below a certain dollar threshold (e.g., under \$500)?
   - *Question:* What is the tolerance for rounding differences (e.g., \$0.01–\$0.05) on GST/tax calculations?

3. **Data Privacy, Retention & Hosting Constraints**
   - *Question:* Supplier invoices contain bank account numbers (BSB/account), ABNs, and sometimes staff names. Does the council's IT policy allow sending invoice images to a commercial US-hosted LLM API (OpenAI), or does it require a regional/enterprise endpoint (e.g., Azure OpenAI in Australia) or an on-premise model?
   - *Question:* How long must audit logs and original PDFs be retained for local government financial audits?

4. **Document Volume & Formats**
   - *Question:* What percentage of the "hundreds of invoices a week" are multi-page PDFs (e.g., 10+ page construction progress claims) vs. 1-page PDFs or mobile phone photos?
   - *Question:* Do you receive credit notes, statements, or pro-forma quotes in the same inbox that should be separated from payable tax invoices?

5. **Output & Integration**
   - *Question:* What exact format does your payment system expect for import (CSV, JSON, or manual copy-paste from a structured form)?

---

## Assumptions I Made for This MVP

1. **Human-in-the-Loop Always:** The tool is a **triage & verification assistant**, not an auto-payer. A clerk always sees the original document side-by-side with extracted fields and makes the final Approve / Hold / Reject click.
2. **Never Trust AI Math:** LLMs are great at reading messy layouts, but deterministic Python code must check `quantity * unit_price == line_total`, `sum(lines) == subtotal`, `subtotal + tax == grand_total`, and date ordering (`due_date >= issue_date`).
3. **Rounding Tolerance:** A `±0.05` tolerance is allowed on line-item and total reconciliation to accommodate per-line GST rounding.
4. **Duplicate Detection Window:** Exact file hashes (SHA-256) and exact normalized `(vendor, invoice_number)` matches trigger `HOLD_DO_NOT_PAY`. Similar invoice numbers or identical `(vendor, grand_total)` trigger `NEEDS_HUMAN_LOOK`.
5. **Currency & Dates:** Dates are normalized to `YYYY-MM-DD`. Missing `po_number` or `due_date` triggers a `NEEDS_HUMAN_LOOK` warning rather than a hard block (assuming emergency/small works may lack a PO), while missing `vendor_name`, `invoice_number`, `issue_date`, or `grand_total` triggers `HOLD_DO_NOT_PAY`.
6. **Lightweight Persistence:** SQLite (`invoices.db`) is used for the payment ledger and audit trail in this MVP, seeded with 2 baseline paid invoices so duplicate detection works out of the box. In production, this would connect to the council's ERP/AP database.
7. **Max Pages:** PDF rendering defaults to the first 5 pages per document at 180 DPI to keep latency and token cost predictable.
