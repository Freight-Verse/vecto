# Task 0020: Invoices from loads — ERPNext Sales and Purchase Invoices
Issues: #37 (customer Sales Invoice), #38 (carrier Purchase Invoice), #142 (G5, party links) · Branches:
`feat/0020a-invoice-service`, `feat/0020b-billing-tab` · Phase: v0.1.0 · Modules: Billing (`services/billing.py`),
Vecto (`vecto.api.invoice`), UI (Load Form → Billing), demo data
Depends on: 0017 (tendering), 0018 (currency, roles), 0019 (demo data). Canvas: 26 Load Form · Billing, 28 Billing
Queue (later), 36 (preview pattern).

## Goal
From a delivered load, finance or a dispatcher creates the customer's draft Sales Invoice and the carrier's draft
Purchase Invoice in ERPNext, one click each with a preview. Lines add up to the load's totals exactly. ERPNext stays
the ledger; Vecto adds no invoice documents of its own.

## Decisions (maintainer, 2026-12-15)
- **ERPNext invoices directly:** draft Sales Invoice (customer) and Purchase Invoice (carrier) with a Load Order
  link. No Freight Invoice or Carrier Settlement DocTypes. PHASE_SPEC Phase 5 needs updating to match; that edit is
  the maintainer's.
- **G5, party links:** created on first use. Billing creates the ERPNext Customer (from the Shipper) or Supplier
  (from the Carrier) when the link is empty, saves the link, and shows it in the preview.
- **Billing category:** creating the draft Sales Invoice moves the load to Billing (money locks). Cancelling or
  deleting that draft, with no other open Sales Invoice for the load, moves it back to Delivered.
- **Permissions (follow-up, same day):** Vecto ships **Role Profiles** instead of changing ERPNext's permissions:
  **Vecto Finance** = TMS Finance + the ERPNext roles that create Sales/Purchase Invoices, Customers and Suppliers.
  **Finance only:** dispatchers see invoices read-only; the service relies on invoice create permission, not on
  role names.
- **PHASE_SPEC Phase 5** is rewritten to this model (maintainer approved, 2026-12-15).
- **Company:** the demo data creates a fictional US company in USD with a standard chart of accounts and sets TMS
  Settings → Default Company when it is empty. The dev site's India company is untouched.

## Part a — service and tools (`feat/0020a-invoice-service`)
- **Custom fields** (created in `install.py`, not fixtures): `vecto_load_order` (Link Load Order, read-only, in
  standard filter) on Sales Invoice and Purchase Invoice.
- **TMS Settings:** `linehaul_item`, `fsc_item`, `accessorial_item` (Link Item). Install creates three non-stock
  service Items (Freight Linehaul, Fuel Surcharge, Accessorial Charge) when missing and fills the fields; users can
  point them at their own Items. Income/expense accounts come from the existing TMS Settings account fields when set,
  else ERPNext's defaults.
- **Service `vecto/services/billing.py`:**
  - `sales_invoice(load, *, dry_run=True)`: allowed in the Delivered category, or Cancelled with a billable
    cancellation status. Lines: Linehaul (`sell_rate`), FSC (`fsc_sell`), one line per accessorial billed to
    Customer or Both (description from the row). With `rate_override`, one Linehaul line for `total_sell`. Currency
    is the load's; company from TMS Settings; posting date today; due date from the customer's payment terms. Saves
    as **draft** (never submits), then moves the load to Billing through `load_lifecycle`.
  - `purchase_invoice(load, *, bill_no=None, bill_date=None, dry_run=True)`: allowed from Delivered on (Delivered,
    Billing, Closed) when a carrier is assigned. Lines: Linehaul (`buy_rate`), FSC (`fsc_buy`), accessorials
    Carrier or Both; `rate_override` → one line for `total_buy`. Draft only; no status change.
  - Party: `ensure_customer(shipper)` / `ensure_supplier(carrier)` create and link on first use (customer group,
    territory and supplier group from ERPNext defaults).
  - Totals check: the invoice net total equals `total_sell` / `total_buy`, else `TOTALS_MISMATCH` (nothing saved).
  - Errors: `NOT_BILLABLE`, `ALREADY_INVOICED` (an open — draft or submitted, not cancelled — Sales Invoice links
    the load), `ALREADY_BILLED` (same for Purchase Invoice), `NO_CARRIER`, `BILLING_SETUP` (no company or items),
    `TOTALS_MISMATCH`.
  - Permissions: Sales Invoice create (and Customer create when one is made); Purchase Invoice create (and Supplier
    create). No role names in code.
- **Role Profile "Vecto Finance"** (created in `install.py`): TMS Finance plus the ERPNext roles needed for the
  above (verify against ERPNext's DocPerms in a test, e.g. Accounts User, and Sales User / Purchase User if party
  creation needs them). ERPNext DocPerms are not changed. A test user with only the profile can bill; a Dispatcher
  can't.
  - `load_invoices(load)`: Sales and Purchase Invoices linking the load that the user may read: name, status,
    docstatus, grand total, outstanding amount, currency, url.
- **Hooks:** Sales Invoice `on_cancel` and `on_trash` → back to Delivered when no other open Sales Invoice links the
  load (source System).
- **Tools** (`vecto/api/invoice.py`): `vecto.api.invoice.create_sales` (W), `vecto.api.invoice.create_purchase` (W),
  `vecto.api.invoice.for_load` (R). Writes: `dry_run` defaults to true, `idempotency_key` on commit. The preview lists
  each line, the totals, the party created (if any) and the status change.
- **`vecto.api.load.get`:** `can_invoice` and `can_bill_carrier` (permission + category), and `invoices` (from
  `load_invoices`).
- **Demo data:** the US company (kept by Clear, reported as `COMPANY`), and draft invoices for demo loads in Billing
  and Closed, created through the service.

## Part b — Billing tab (`feat/0020b-billing-tab`)
- Load Form → **Billing** tab (board 26): the customer and carrier invoices with status, amounts and outstanding;
  **Create Customer Invoice** and **Create Carrier Bill** (carrier bill number and date inputs) through
  `WritePreviewDialog`; links open the invoice in Desk. Buttons follow `can_invoice` / `can_bill_carrier`.

## Out of scope (do NOT build)
- Submitting invoices from Vecto, payments, credit notes, the Billing Queue (board 28), auto-invoice on delivery,
  freight bill audit, taxes beyond ERPNext's templates.

## Acceptance criteria
- [ ] A Delivered load creates a draft Sales Invoice whose net total equals `total_sell`, linked to the load; the load
      moves to Billing; its rates lock.
- [ ] A second Sales Invoice is refused (`ALREADY_INVOICED`) until the first is cancelled; cancelling returns the load
      to Delivered.
- [ ] A customer without an ERPNext Customer gets one, linked, shown in the preview.
- [ ] A Delivered load with a carrier creates a draft Purchase Invoice equal to `total_buy`; no carrier → `NO_CARRIER`.
- [ ] A user with the Vecto Finance Role Profile can create both drafts; a Dispatcher is refused.
- [ ] Dry run writes nothing; a commit replays with the same key.

## Tests to write
- `vecto/tests/test_billing.py`: lines and totals (with accessorials, FSC, rate override), draft only, Billing move,
  cancel back to Delivered, `ALREADY_INVOICED`, party creation, `NOT_BILLABLE`, `NO_CARRIER`, permissions (Vecto Finance profile allowed, Dispatcher refused), idempotent
  replay. Uses a test company in USD.
- MCP contract: the three tools are listed.
- Frontend (part b): Billing tab rendering and the dialogs.

## Notes for the implementer
- Use ERPNext's own APIs to build invoices (`frappe.new_doc("Sales Invoice")`, `set_missing_values`,
  `calculate_taxes_and_totals`); don't write GL entries.
- Tests must not leave a company or invoices behind (class rollback).
