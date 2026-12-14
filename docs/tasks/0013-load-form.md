# Task 0013: Load form to the Design canvas
Issue: #TBD · Branch: `feat/0013-load-form` · Phase: M0 follow-up · Modules: UI (`frontend/`), Vecto (`vecto.api.load`)
Depends on: 0012 (list framework: Record Preview opens the form). Canvas: "Vecto UI foundation prototype",
boards 11, 23, 34, 35, 36, 41, 42 (`FormBody.dc.html`, `Main.dc.html`, `Dialogs.dc.html`).

## Goal
`/vecto/loads/:load` is the canvas Load Form: a header with status and actions, tabs, an editable Details tab with
stops, and a right rail with totals, related records and activity. Edits are saved through one Vecto write tool
with a preview, so Desk, the SPA, MCP and chat follow the same rules.

## In scope
- **Header** (board 11): breadcrumb Operations / Loads / L-00042, status badge, "Unsaved changes" marker; actions
  Assign Carrier (opens Tender and Dispatch), Change Status, ⋯ More (Open in Desk, Cancel Load when allowed),
  Save (⌘S, disabled until something changes).
- **Tabs:** Details and Tender and Dispatch. Tracking, Documents and Billing appear with their M1 epics (only
  built screens show, as in the sidebar).
- **Details** (board 11): Load Details grid (Customer, PO Number, Load Type, Commodity, Weight, Pieces,
  Dispatcher, Created; required marks as on the board); Stops table (Stop Type, Location, Scheduled, Contact,
  Instructions) with Add Stop, reorder and remove while the load is editable. The Route Map slot is out of scope.
- **Tender and Dispatch** (board 23), read-only in this brief: assigned carrier, driver and vehicle; the load's
  tenders (carrier, offer, status, expiry). Carrier Options, the waterfall and Confirm Tender come with the tender
  brief (PHASE_SPEC Known Gaps G2).
- **Right rail:** Totals (Total Sell, Total Buy, Margin, Margin %), Related (Customer, Tenders, Trip), Activity
  (status log and document changes, newest first) and Add a Comment (Frappe comments).
- **Save:** new write tool `vecto.api.load.update(load, changes, dry_run=True, idempotency_key=None)`:
  - `changes` limited to an allow-list of Details fields and `stops`; status, numbers and locked money are refused
    by the existing guards (ADR-0007 §6) with their codes.
  - `dry_run` returns the field-by-field diff; the SPA shows it in the Save preview, then commits with one key.
  - Optimistic check: the call carries the `modified` the user loaded; a newer one returns `LOAD_CHANGED`
    (board 34 "Load Being Edited by Someone Else").
  - Contract test and tool catalog row.
- **Change Status** dialog restyled to boards 35 and 36 on the existing transition tool; board 38 (someone changed
  it first) via `LOAD_CHANGED`.
- **Errors and leaving** (boards 41, 42): field errors from the server shown on the fields with a summary;
  leaving with unsaved changes asks to Discard or Keep Editing.

## Out of scope (do NOT build)
- Tracking, Documents and Billing tabs; Carrier Options and Confirm Tender; Route Map.
- New Load dialog (boards 39, 40): its own brief.
- Print previews (57–59).

## Acceptance criteria
- [ ] Matches boards 11 and 23 by measurement at 1440 px; the right rail overlays below 1366 px.
- [ ] Editing a field marks Unsaved changes; Save shows the preview, then commits once (double click safe).
- [ ] Saving after someone else saved shows the board 34/38 message and keeps the user's edits.
- [ ] Guards hold from the SPA: status, load number and locked money can't change.
- [ ] Leaving with unsaved changes asks first.

## Tests to write
- `vecto/tests/test_load_update.py`: allow-list, dry-run diff, commit idempotency, `LOAD_CHANGED`, guard codes,
  permission denial; MCP contract test for `vecto.api.load.update`.
- Vitest / `@vue/test-utils`: dirty tracking, save flow (preview → confirm → one call), leave guard.

## Open questions (Anupam)
- **Stops:** the board shows an appointment window and an appointment status (Confirmed / Required / Not
  Requested); Load Stop Detail has one scheduled time and no status. Add them in a data-model brief?
- **Weight unit:** `weight` has no UOM (AGENTS §4). Same data-model brief?
- **Which tabs show:** only built tabs (as proposed), or all five with "Coming with M1" placeholders?
