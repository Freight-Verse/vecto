# Task 0040: Billing Queue and Freight Bills
Issue: #61 (Billing area, part) · Phase: v0.2 · Modules: Vecto Billing (new: Freight Bill), Vecto (TMS Settings),
`services/`, `api/`, `frontend/`
Depends on: 0020 (invoices from loads), 0038 (charge codes, approval, tolerance settings), 0037 (Settings).
Boards: `billing-and-freight-bills` 28, 205–212 (the first app version: entered by hand, nothing read by AI).
Boards 71–75 and 112 are the AI-era design and are not built here.
Parts: **part 1: Billing Queue** (branch `feat/0040-billing-queue`). **Part 2: Freight Bills**
(branch `feat/0040-freight-bills`), after part 1 is merged.

## Goal
Finance works from two lists. The Billing Queue shows delivered loads still to invoice and makes their customer
invoices in one step. Freight Bills records each carrier invoice, audits it line by line against what was agreed on
the load, and turns an approved bill into the carrier's Purchase Invoice in ERPNext.

## What exists today (facts)
- `services/billing.py` makes a load's Sales Invoice (`sales_invoice`) and Purchase Invoice (`purchase_invoice`, with
  an optional bill total checked against `bill_tolerance_amount` / `bill_tolerance_percent` on the whole bill). One open
  invoice per side per load; supplemental invoices for charges approved later (0038).
- Charges have a customer and a carrier rate; unplanned charges wait for approval (`services/charges.py`).
- A load has `pod_received` (0032). The customer invoice does not require it today; Invoice Automatically on Delivery
  does.
- Load statuses are configurable with fixed categories (ADR-0006): Delivered, then Billing once a customer invoice
  exists.

## Decisions (maintainer, 2026-12-24)
1. Two PRs: Billing Queue first, then Freight Bills.
2. Freight bill statuses are **configurable, like load statuses**: a **Freight Bill Status** DocType with fixed
   categories the rules use (Received, Disputed, Approved, Posted, Cancelled), names, colours and order editable.
3. Tolerance is checked **per line**, as the boards show: a billed line with an agreed amount is within tolerance when
   its difference is at most the larger of `bill_tolerance_amount` and `bill_tolerance_percent` of the agreed amount.
   The existing whole-bill check in `purchase_invoice` moves to the same per-line rule.
4. **Accept** on a billed charge the load doesn't have (board 206b) adds that charge to the load's carrier side as an
   approved charge (0038), approved by the person who accepted it, so the load's cost, margin and the Purchase Invoice
   agree.
5. A submitted customer invoice is shown as **Submitted**, not "Sent" (board 28): Vecto doesn't send it.
6. A freight bill's **due date** is filled from the carrier's payment terms (the ERPNext Supplier's Payment Terms
   Template, from the bill date) when left empty; an entered date wins.

## Part 1: Billing Queue (boards 28, 210, 210a, 210b, 209, 209a)
- **Billing Queue** page under Finance in the sidebar, on the list framework (`components/list/`), module definition
  `src/modules/billingQueue.ts`. Rows: loads whose status category is Delivered or Billing.
  Columns as board 28: Load Number, Customer, Delivered (the last stop's actual arrival, facility time zone), Documents
  (POD Received / POD Missing), Customer Rate (total sell), Carrier Cost (total buy), Margin, Margin %, Invoice Status,
  and Carrier Bill (part 2 fills it; part 1 shows the carrier's Purchase Invoice if any, else Waiting).
  Default view **Ready to Invoice**: no open customer invoice. Page totals: revenue and margin of the page.
- **Invoice Status** is computed, not stored: Waiting for POD, No Customer Rate, Ready to Invoice, Draft (a draft Sales
  Invoice), Submitted (a submitted one; decision 5), each from the invoice in ERPNext.
- **Create Invoices** on selected rows: a preview listing Will Create (load, customer, amount, new draft or submitted
  Sales Invoice by `invoice_submit`) and Will Skip with the reason (No POD received, No customer rate, Already invoiced
  with its number), a button naming the count (Create 3 Invoices), then the result (210a). Each load goes through
  `billing.sales_invoice` on its own; one failure doesn't stop the rest. One idempotency key per run.
- **POD before invoicing:** the customer invoice requires `pod_received` (boards 209, 210b skip a load without it),
  in `billing.sales_invoice` so it holds for the Billing tab, the tools and Desk, with code `NO_POD`. The Billing tab
  shows the blocked state (209) and the no-rate state (209a).
- Empty state (210): "Nothing to invoice", with what puts a load here.
- Service `services/billing_queue.py`: `queue(filters, sort, page)` (permission-checked list with the computed
  columns, one query for invoices and POD), `create_invoices(loads, dry_run, idempotency_key)`. Tools:
  `vecto_billing_queue` (read) and `vecto_billing_create_invoices` (write, dry_run, idempotency_key).

## Part 2: Freight Bills (boards 205–208b, 211–211c, 212)
- **Freight Bill** (module **Vecto Billing**, new): UUIDv7 id, document number from Number Formats (FB-0412),
  `track_changes`. Fields: carrier (Link TMS Carrier), load (Link Load Order; only loads with that carrier),
  carrier invoice number, bill date, due date (decision 6), currency, status (Link Freight Bill Status), billed total, agreed total,
  approved total, entered by and on, attached PDF (optional), purchase invoice (Link, read-only), dispute reason and
  amount we'll pay, and child table **Freight Bill Line**: charge (Linehaul, Fuel Surcharge or a charge code), billed,
  agreed, approve, check, decision (Accepted / Cut for a Not Agreed line).
- **Freight Bill Status** (module Vecto Billing): like Load Status (name, category, default per category, colour,
  order); a starting set on install; Settings gets a Freight Bill Statuses section like Load Statuses.
- **New Freight Bill** (205): carrier, load, invoice number, dates, charge lines, optional PDF; Preview (205c), then
  Confirm. Refused: the same carrier invoice number from the same carrier (205a). Warned: the load already has a bill
  from this carrier (205b).
- **Audit** (206–206c): Agreed comes from the load's carrier side (linehaul, fuel, approved carrier charges), named in
  the table's source line. Checks per line: Matches, Within Tolerance, Over Agreed, Not Agreed, Missing From Bill.
  Approve starts at Agreed and can be edited per line; above Agreed needs a reason. A Not Agreed line must be Accepted
  (decision 4) or Cut before Approve is enabled. Checks panel: POD Received, Duplicate Invoice Number, Within Tolerance.
- **Approve** (206c, 208): preview, then a Purchase Invoice through `billing.purchase_invoice` with the lines and
  amounts approved on the bill (draft or submitted by `invoice_submit`). The bill moves to the Approved category; to
  Posted when the Purchase Invoice is submitted in ERPNext (doc event); payment (Unpaid, Part Paid, Paid) is read from
  ERPNext on the bill and the load's Carrier Pay (208a, 208b).
- **Dispute** (207–207b): records the reason and the amount we'll pay; sends nothing (Copy Message and the note
  "Vecto sends nothing to the carrier; tell them by phone or email"). Resolved by Record Corrected Bill (audited again)
  or Accept As Billed.
- **Freight Bills** page under Finance (board 208a list, 211 empty, 211b preview panel): views To Review and All Bills.
  **Approve Matched** on selected rows: preview of approved and skipped bills (211c), then the result (211a).
- Settings → Billing (212): the tolerance wording per line; a note that TMS Finance and TMS Admins approve.
- Services `services/freight_bill.py` (create, audit, approve, dispute, resolve, approve_matched). Tools
  `vecto_freight_bill_search`, `_get`, `_create`, `_approve`, `_dispute`, `_resolve`, `_approve_matched` (writes with
  dry_run and idempotency_key).
- Permissions: TMS Finance and TMS Admin create, approve, dispute; Dispatcher reads.

## Out of scope (do NOT build)
- AI-era boards (28's AI column, 71–75, 112): reading emailed invoices, suggested amounts, bank account verification.
- Sending anything to carriers or customers (Request POD by email, dispute emails).
- Credit notes from Vecto; New Invoice button on the Billing Queue (the boards' first version has none).
- Carrier portal settlements.

## Acceptance criteria
- [ ] Part 1: the queue lists delivered loads with the computed columns; Create Invoices previews, then creates and
      reports per load; a load without POD or customer rate is skipped with its reason; `NO_POD` also holds in Desk
      and the tools.
- [ ] Part 2: a bill entered by hand is audited per line with the tolerance per line; duplicate invoice numbers are
      refused; a Not Agreed line blocks Approve until accepted or cut; Accept adds an approved carrier charge; Approve
      creates the Purchase Invoice from the bill's approved lines; Posted and payment follow ERPNext; Dispute sends
      nothing.
- [ ] Every write previews first and takes an idempotency key; statuses come from Freight Bill Status categories.

## Tests to write
- Part 1: `test_billing_queue.py` (columns, invoice status from ERPNext, skip reasons, one failure doesn't stop the
  run, permissions, Website User refused, idempotent replay), `NO_POD` through `doc.save()` paths; SPA
  `billingQueue.test.ts`, the preview and result dialogs.
- Part 2: `test_freight_bill.py` (audit states, tolerance per line at the edge, duplicate number, accept and cut,
  approve lines, status category moves, Posted on submit, dispute and resolve, approve matched), contract tests for
  each tool; SPA tests for the entry dialog, audit table and list.

## Open questions
- None at approval.
