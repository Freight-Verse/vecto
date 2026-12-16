# Task 0022: Carriers — list, form and manual compliance, built as parts
Issue: #173 · Branch: `feat/0022-carriers` · Phase: v0.1.0 · Modules: Carrier (`carrier/`), Vecto
(`services/carrier.py`, `vecto.api.carrier`, `services/tendering.py`), UI (`frontend/`)
Depends on: 0012 (list framework), 0013 (form pattern), 0017 (tendering), 0021 (Customers: list and form parts to
reuse), ADR-0005 (carrier compliance), ADR-0010 (parts with stable IDs).
Canvas: 15 Carrier List View, 27 Carrier Form · FMCSA Check (manual until FMCSA), Carrier Form body.

## Goal
Carrier managers and dispatchers find a carrier, see whether it is compliant and why, and create or edit it,
including equipment, insurance, authority and documents, without Desk. Compliance is entered by hand until the FMCSA
integration (ADR-0005); tendering warns about a carrier out of compliance and lets an authorised user override with
a reason.

## Decisions (maintainer, 2026-12-16)
- **Manual compliance fields:** insurance (auto liability and cargo: amount and expiry), operating authority status,
  safety rating, and documents on file (W-9, Carrier Agreement, Certificate of Insurance, Operating Authority Letter)
  with expiry.
- **Out of compliance: warn, allow override.** Tendering to a carrier in **Review** shows the reasons; Carrier Manager
  or TMS Admin can tender anyway with a reason, which is logged. **Blocked** (status Do Not Use) stays a hard block
  (brief 0017).
- **One PR** (AGENTS.md §5: soft cap about 1,500 lines excluding tests, docs and generated JSON; if it runs well over,
  stop and ask before splitting).
- **ADR-0010:** every tab, section, rail card, preview block and list column has a stable, namespaced ID
  (`vecto.carrier.list.<field>`, `vecto.carrier.form.<tab>`, `vecto.carrier.rail.<card>`).

## Data (Carrier DocType and children)
- Carrier gains: `authority_status` (Select: Not Checked, Active, Inactive, Revoked; default Not Checked),
  `safety_rating` (Select: Not Rated, Satisfactory, Conditional, Unsatisfactory; default Not Rated),
  `auto_liability_amount` (Currency), `auto_liability_expiry` (Date), `cargo_insurance_amount` (Currency),
  `cargo_insurance_expiry` (Date), `documents` (Table: Carrier Document Detail). Section "Compliance".
- New master **Carrier Document Type** (configurable vocabulary, ADR-0006): `document_type_name` (title, unique),
  `is_required` (Check), `has_expiry` (Check), `is_active` (Check), `description`. Defaults inserted by `install.py`
  only when missing (never fixtures, never overwritten): W-9 (required), Carrier Agreement (required), Certificate of
  Insurance (has expiry), Operating Authority Letter. Users add, rename or change requirements in the app or Desk.
- New child **Carrier Document Detail:** `document_type` (Link to Carrier Document Type, active only), `file`
  (Attach), `expiry_date` (Date), `notes` (Data).
- Equipment rows (Carrier Equipment Type Detail) gain `units` (Int) and `notes` (Data) (board 27).
- TMS Settings: `insurance_warning_days` (Int, default 30). Required documents are the active document types with
  `is_required`; code reads the flags and never compares document type names.
- Before v0.1.0: no patch; existing carriers start Not Checked / Not Rated.

## Service and tools
- **`services/carrier.py`:**
  - `compliance(carrier)`: `{state, reasons: [{code, message, field}], insurance: {auto, cargo}: {amount, expiry,
    days_left, state}, documents: [{type, on_file, expiry, state}]}`. States:
    - `blocked`: status Do Not Use (the only hard block);
    - `review`: carrier status Inactive, any insurance expired or missing an expiry, authority not Active, safety
      Unsatisfactory, or a required document type (`is_required`) missing, or a document whose type `has_expiry`
      expired;
    - `expiring`: compliant, but an insurance or document expires within `insurance_warning_days`;
    - `compliant`: otherwise.
    Reason codes: `INSURANCE_EXPIRED`, `INSURANCE_MISSING`, `AUTHORITY_NOT_ACTIVE`, `SAFETY_UNSATISFACTORY`,
    `DOCUMENT_MISSING`, `DOCUMENT_EXPIRED`, `INSURANCE_EXPIRING`, `DOCUMENT_EXPIRING`, `CARRIER_INACTIVE`, `DO_NOT_USE`.
  - `search_carriers(query, filters, sort, cursor, limit)`: board 15 columns that have data today: name, MC, USDOT,
    compliance, insurance expiry (earliest of the two), equipment, home base (city, state), top lane, loads (90 days),
    on-time % (null until stops record actuals), dispatch contact, phone. Filters: compliance (Is / Is Not),
    equipment, home base, insurance expiry (Expired, Within 30 Days, Next 90 Days). Counts from loads the user may
    read; paginated (limit ≤ 50, cursor). Claims and Last FMCSA Check columns come with their epics.
  - `get_carrier(name)`: details, equipment, compliance, documents, links (ERPNext Supplier, portal user), summary
    (loads 90 days, on-time %, average buy rate per mile, top lanes), recent loads (buy rate, on time), activity;
    `editable`.
  - `create_carrier(values, dry_run)` and `update_carrier(name, changes, modified, dry_run)`: details, equipment,
    compliance fields and documents (full lists, as in 0021); `CARRIER_CHANGED` for stale forms. Compliance fields
    need Carrier Manager or TMS Admin; other fields follow Carrier write permission.
  - Errors: `REQUIRED`, `LINK_NOT_FOUND`, `INVALID_NUMBER`, `INVALID_OPTION`, `CARRIER_CHANGED`,
    `NOT_PERMITTED_FIELD`, `NO_CHANGE`, `ROW_NOT_FOUND`, `VALIDATION`.
- **Tendering (`services/tendering.py`):** `carrier_options` returns the compliance state and reasons per carrier
  (replacing the status-only `COMPLIANCE` map). `create_tender` to a carrier in `review` returns
  `COMPLIANCE_REVIEW` with the reasons unless `override_reason` is given by Carrier Manager or TMS Admin
  (`OVERRIDE_NOT_PERMITTED` otherwise); the reason is stored on the Tender (`compliance_override_reason`, read-only)
  and shows in the load's activity. `blocked` is refused as today.
- **Tools** (`vecto/api/carrier.py`): `vecto.api.carrier.search` (R), `.get` (R), `.compliance` (R), `.create` (W),
  `.update` (W). `vecto.api.tender.create` gains `override_reason`. Writes: `dry_run` defaults to true,
  `idempotency_key` on commit, field-by-field preview.

## UI
- **Carriers list** `/vecto/carriers` (Operations, after Customers), on the list framework: board 15 columns with IDs
  `vecto.carrier.list.<field>`, compliance badge (Compliant, Expiring, Review, Blocked; tones from the state), the
  filters above, group by Compliance or Home Base, column settings, paging, CSV export; default App layout hides
  nothing and sorts by name. Preview: compliance and its reasons, insurance, equipment, loads (90 days); actions View
  Loads and Open. Empty, loading and error states. **New Carrier** (`N`): name, MC, USDOT, phone, email.
- **Carrier Form** `/vecto/carriers/<carrier>/<tab?>`, tabs (`vecto.carrier.form.<tab>`): **Compliance** (board 27
  without the FMCSA parts: authority, safety, the two insurances with amount, expiry and days left, reasons list;
  editable by Carrier Manager or TMS Admin), **Details**, **Equipment** (type, units, notes), **Loads** (recent, with
  buy rate and on time; Open in Loads), **Documents** (type, file, expiry, state; upload with Frappe's file upload).
  Rail (`vecto.carrier.rail.<card>`): Summary, Linked Records, Activity. Save with the shared preview, conflict and
  discard behaviour (`createRecordSave`, `SavePreviewDialog`, `EditableRows` from 0021).
- **Tender and Dispatch tab:** carrier options show the compliance badge and reasons; tendering to a carrier in
  Review opens a confirm with the reasons and a required **Override Reason** for permitted users; others see why they
  can't. The Load Form rail and Loads list link carriers to the Carrier Form.

## Out of scope (do NOT build)
- FMCSA checks, check history and fraud signals (ADR-0005 integration); claims; carrier portal; scorecards report;
  compliance regions (board 100); expiry reminders by email.

## Acceptance criteria
- [ ] The Carriers list shows the board 15 columns that have data, with compliance badges, filters, sort, group,
      preview and New Carrier.
- [ ] Compliance follows the rules above; the warning days come from TMS Settings and required documents from the
      Carrier Document Type flags; a new type marked required is enforced without a code change.
- [ ] Tendering to a Review carrier warns with reasons; Carrier Manager or TMS Admin can override with a reason that
      is stored and shown in activity; a Dispatcher cannot override; Blocked is refused.
- [ ] A carrier manager creates and edits a carrier, its equipment, compliance and documents in the app with a
      preview; compliance fields are refused for others.
- [ ] Every tab, section, rail card and column has a stable ID.
- [ ] Dry runs write nothing; commits replay with the same key.

## Tests to write
- `vecto/tests/test_carrier.py`: compliance states and every reason code (dates around the warning days, a custom
  document type marked required, a renamed default type), search columns, filters and permissions, create and update with dry run, rows replace,
  stale `modified`, compliance-only fields, tool contract.
- `vecto/tests/test_tendering.py`: Review needs an override reason, permitted roles only, reason stored; Blocked
  still refused; carrier options carry compliance.
- Frontend: list columns, badge and filters; form tabs and URLs; compliance tab editable or read-only; override
  dialog in the Tender tab.

## Notes for the implementer
- Reuse the 0021 parts (`ToneBadge`, `EditableRows`, `SavePreviewDialog`, `createRecordSave`, the Customers list
  page structure) rather than copying; extract a shared list page only if it removes real duplication.
- Demo data: give demo carriers a spread of compliance (one expiring, one in Review, one Blocked) so screenshots show
  every state; USD; America/Chicago.
