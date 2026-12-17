# Task 0021: Customers — list, form and credit, built as parts
Issue: #165 · Branches: `feat/0021a-customer-service`,
`feat/0021b-customers-list`, `feat/0021c-customer-form` · Phase: v0.1.0 · Modules: Vecto (`services/customer.py`,
`vecto.api.customer`), UI (`frontend/`)
Depends on: 0012 (list framework), 0013 (form pattern), 0020 (invoices), ADR-0010 (parts with stable IDs).
Canvas: 45 Customers, 46 Customer Form, 47 Customer · Credit and Terms, 116 Customers Empty, 117 Customers Loading,
113 Customer Form Dark.

## Goal
Account managers and dispatchers find a customer, see its loads, revenue and credit at a glance, and create or edit
it, including contacts and shipping addresses, without Desk. Credit used against the limit is visible everywhere
a load is made for that customer. "Customer" is the UI word for the Shipper DocType (DECISION_LOG 2026-12-14).

## Decisions (maintainer, 2026-12-15)
- Customers first; Carriers follow in brief 0022 (with manual compliance fields until FMCSA).
- **Credit: warn only** in v0.1.0. Show credit used against the limit and a warning; nothing is blocked. An approval
  workflow comes later.
- **Edit in Vecto:** new, edit details, contacts and shipping addresses in the app, with a preview and Save, like the
  Load Form; agent tools do the same.
- **ADR-0010:** every tab, section, rail card, preview block and list column has a stable, namespaced ID and is
  built from a list of parts, so the registry can take it over later.

## Part a — service and tools (`feat/0021a-customer-service`)
- **`services/customer.py`:**
  - `search_customers(query, filters, sort, cursor, limit)`: the board 45 columns. Name, code, credit status,
    billing city, payment terms, open loads, credit used, credit limit, revenue (90 days), last pickup. Revenue
    and counts come from Load Orders the user may read; paginated (limit ≤ 50, cursor).
  - `get_customer(name)`: details, contacts, shipping addresses, links (ERPNext Customer, portal user), credit,
    last-90-days summary (loads, revenue, average margin, on-time delivery when stop actuals exist, else null),
    top lanes, recent loads, activity; `editable`.
  - `credit(shipper)`: limit, **open loads** (total sell of the customer's loads that have no *submitted* Sales
    Invoice yet and aren't cancelled, unless the cancellation is billable; a load with only a draft invoice still
    counts here), **unpaid invoices** (outstanding of submitted ERPNext Sales Invoices for the linked Customer, in
    the load currency), used, available, percent. Each load counts exactly once: as open until its invoice is
    submitted, then through the invoice's outstanding amount; status (`good` < 90%, `near` 90–100%, `over` > 100%; no limit →
    `none`). Thresholds live in TMS Settings (`credit_warning_percent`, default 90), not in code.
  - `create_customer(values, dry_run)` and `update_customer(name, changes, modified, dry_run)`: details, billing
    address, payment terms, credit limit, contacts and shipping addresses (full list, like stops), with
    `LOAD_CHANGED`-style `CUSTOMER_CHANGED` for stale forms. Credit limit and payment terms need TMS Finance or TMS
    Admin (finance owns credit); other fields follow Shipper write permission.
  - Errors: `REQUIRED`, `LINK_NOT_FOUND`, `INVALID_NUMBER`, `CUSTOMER_CHANGED`, `NOT_PERMITTED_FIELD`, `NO_CHANGE`.
- **Tools** (`vecto/api/customer.py`): `vecto.api.customer.search` (R), `vecto.api.customer.get` (R),
  `vecto.api.customer.credit` (R), `vecto.api.customer.create` (W), `vecto.api.customer.update` (W). Writes:
  `dry_run` defaults to true, `idempotency_key` on commit, field-by-field preview.
- **Credit on loads:** `vecto.api.load.get` and the New Load preview carry the customer's credit status, so the UI
  can warn.

## Part b — Customers list (`feat/0021b-customers-list`)
- `/vecto/customers` on the list framework (same toolbar, filters, column settings, saved layouts, preview, bulk
  export, keyboard as Loads). Columns and default widths from board 45 with IDs `vecto.customer.list.<field>`.
- Credit badge: Good / Near Limit / Over Limit / No Limit (labels translatable; tones from the status, not names).
- Filters: Credit Status, Payment Terms, Billing City. Group by Credit Status or Payment Terms. Saved view
  "Near Credit Limit" as a default App layout.
- Preview panel (right): credit used and limit, open loads, revenue, terms, last pickup; actions New Load (opens
  New Load with this customer) and Open.
- Empty and loading states (boards 116, 117). **New Customer** button and `N` shortcut open a short New Customer
  dialog (name, code, phone, email, payment terms) with a preview.
- Sidebar: Customers under Operations.

## Part c — Customer form (`feat/0021c-customer-form`)
- `/vecto/customers/<customer>` with tab URLs like the Load Form (`/contacts`, `/addresses`, `/credit`, `/loads`).
- Tabs (`vecto.customer.form.<tab>`):
  - **Details:** Customer (name, code, phone, email), Billing Address, Links (ERPNext Customer, portal user).
  - **Contacts:** a table with add, edit, remove.
  - **Shipping Addresses:** a table with add, edit, remove and one default.
  - **Credit and Terms:** stat cards (limit, open loads, unpaid invoices, available), the credit meter, and the terms
    (credit limit, payment terms). Editable only for finance; others see them read-only.
  - **Loads:** recent loads with status, lane, pickup and sell; "Open in Loads" opens the Loads list filtered to the
    customer.
- Rail cards (`vecto.customer.rail.<card>`): Last 90 Days, Top Lanes, Activity (comments and changes, like loads).
- Credit banner at 90% (board 46): "Open loads and unpaid invoices are at N% of the credit limit." with Review
  Credit. Warn only.
- Save with the same preview, conflict and discard behaviour as the Load Form.
- **Credit warnings elsewhere:** the New Load dialog and the Load Form show the customer's credit status when near
  or over the limit.

## Out of scope (do NOT build)
- Blocking or approving loads over the credit limit; customer portal; quotes and rate sheets; merging duplicates;
  importing customers (the import boards); Carriers (brief 0022).

## Acceptance criteria
- [ ] The Customers list shows the board 45 columns from real data, with filters, sort, saved views and the preview.
- [ ] A customer's credit used = open loads without a submitted invoice + unpaid submitted invoices, in the right
      currency; creating a draft invoice doesn't change it, submitting moves the amount from open loads to unpaid
      invoices, and a payment lowers it.
- [ ] At 90% the customer, the New Load dialog and the Load Form warn; nothing is blocked.
- [ ] An account manager creates and edits a customer, contacts and addresses in the app with a preview; credit
      limit and payment terms are refused for non-finance users.
- [ ] Every tab, section, rail card and column has a stable ID; hiding one through a layout works for the list.
- [ ] Dry runs write nothing; commits replay with the same key.

## Tests to write
- `vecto/tests/test_customer.py`: search columns and permissions, credit maths (open loads, unpaid invoices, no
  limit, thresholds from settings; draft invoice → unchanged, submit → moved, payment → lower, billable
  cancellation counted), create and update with dry run, contacts and addresses list replace, stale
  `modified`, finance-only fields, tool contract.
- Frontend: list columns and credit badge, form tabs and tab URLs, credit banner, editing contacts.

## Notes for the implementer
- Reuse the Loads list framework and Load Form patterns; extract shared parts rather than copying.
- Unpaid invoices read through the billing service (the ERPNext Customer may be missing: then only open loads).
- Screenshots in USD on the demo data (America/Chicago).
