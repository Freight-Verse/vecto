# Task 0037: Settings
Issue: #61 (Settings area, part) · Branch: `feat/0037-settings` · Phase: v0.2 · Modules: Vecto (TMS Settings, Load Status,
Vecto Layout), Vecto Carrier (Carrier Document Type), `services/`, `api/`, UI (`frontend/`)
Depends on: 0009 (layouts), 0023 (Spaces), 0029 (Carrier Compliance settings), 0033 (margin bands).
Canvas: boards 29 (Load Statuses), 30 (Layouts and Locks), 101 (Document Requirements), 102 (Vecto Settings), 204
(Margin Bands), `SettingsBody`, `SettingsMoreBody`.
Parts: one PR: services, tools and the Settings screens.

## Goal
An admin sets Vecto up without opening Desk: load statuses, document numbers, carrier document types, role layouts
and the TMS Settings values, each with a preview before it is saved.

## What exists today (facts)
- **TMS Settings** (single): company, currency, accounts, invoice line Items, FSC update frequency, Document Numbers
  (TMS Number Format rows: Load Order, Tender, Trip; prefix, digits, suffix), credit warning, Home thresholds, margin
  bands, refresh interval, auto invoice on delivery, idempotency retention, map style and key, API keys (Password),
  default weight UOM. Only Desk edits it today.
- **Load Status** (named by `status_name`, renamable): category (fixed list), color, sequence, default for category,
  active, billable cancellation, customer and carrier labels. The controller keeps one default per category and at
  least one active status per category.
- **Carrier Document Type** (named by `document_type_name`): required, has expiry, active, description. Required
  documents missing on a carrier need review before a tender (brief 0022).
- **Vecto Layout** rows per App, Role and User; a Role row can lock dotted paths (brief 0009). Users save their own
  layout from the SPA; nothing edits App or Role rows outside Desk.
- **Carrier Compliance** is the only Settings screen in the SPA (`/settings/compliance`, brief 0029).
- Number sequences are MariaDB sequences with no cache (ADR-0008), so the next number can be read without using it.

## Decisions
Answered on 2026-12-23.
1. **Who edits.** TMS Admin and System Manager (and Administrator) change every section here, as for Carrier
   Compliance. Others with read access see the sections read-only. The tools check this role rule as well as the
   DocType permission.
2. **A status in use keeps its category.** Once any load has a status, its category can't change: rename it, turn it
   off or add a new status. Renaming uses Frappe's rename, so loads, logs and transition rules follow.
3. **Transition Rules** get their own PR when the canvas has the board (brief 0034 part 2).
4. **Sections without data yet are left out**: Fuel Surcharge and Accessorials (with rating), Integrations, the AI
   sections (with chat) and Customize (Studio). The Billing tolerance comes with the Billing PR.

## In scope
- **Settings screen**: a section list beside the content (board 29), one Space page per section:
  Load Statuses (`/settings`), Number Formats (`/settings/numbers`), Carrier Compliance (`/settings/compliance`,
  exists), Document Requirements (`/settings/documents`), Layouts and Locks (`/settings/layouts`), Vecto Settings
  (`/settings/vecto`). The sidebar's Settings item opens Load Statuses and stays active on every section.
- **Load Statuses** (board 29): the table grouped by category; a side form to add or edit a status (name, category,
  color, sequence, default for category, customer and carrier labels, active, billable cancellation for a Cancelled
  status). Preview, then Save.
- **Number Formats**: prefix, digits and suffix per document, with the format and the next number.
- **Document Requirements** (board 101), carrier documents only: document type, required, has expiry, active,
  description; add and edit with a preview.
- **Layouts and Locks** (board 30): the App or a Role layout of a page: each setting's value and, for a Role, whether
  it is locked; the role's priority; how many users of that role have their own layout. Preview, then Save.
- **Vecto Settings** (boards 102, 204): Company and Accounting (company, currency, accounts, invoice Items, FSC
  update), Automation (auto invoice on delivery, idempotency retention), Margin Bands (the slider and both limits),
  Operations (credit warning, Home thresholds, refresh interval, default weight UOM), Maps (style URL) and API Keys
  (Vecto, DAT, Truckstop, Map: Set or Not Set; Add, Replace or Clear; never shown).

## Out of scope (do NOT build)
- Transition Rules, Fuel Surcharge, Accessorials, Integrations, AI sections, Customize (Studio), Billing tolerance.
- Load document requirements (Rate Confirmation, BOL, POD rules per customer): no DocType yet.
- Editing another user's own layout (the User scope on board 30).
- Deleting statuses or document types: turn them off instead.

## Design
- **Services**
  - `services/settings.py`: `overview()` → the sections' values with `can_edit`; `update(changes, modified, dry_run)`
    for TMS Settings fields (an allowlist), `number_formats` rows and API keys (write-only: Set, Replace, Clear).
    Margin limits keep low ≤ good. `can_manage()` = TMS Admin, System Manager or Administrator.
  - `services/load_status.py`: `statuses()` (with how many loads use each), `save(status, values, modified,
    dry_run)` (new when `status` is empty; `status_name` renames). Refuses CATEGORY_IN_USE. `reorder(order, dry_run)`
    (boards 29a, 29b): a status moves only within its category; each category's sequence numbers follow the new order.
  - `services/layout.py`: `admin_view(page, scope, role)` (settings flattened from the App default with labels, value,
    locked, priority, users with their own layout) and `save_admin_layout(page, scope, role, values, locks, priority,
    modified, dry_run)`.
  - Carrier Document Types through `record_edit` with a spec (in `services/carrier.py`).
- **Tools** (`vecto.api.settings`, `vecto.api.load_status`, `vecto.api.role_layout`, `vecto.api.carrier_document_type`;
  a user's own layout stays in `vecto.api.layout`):
  reads `get` / `search`; writes `update` / `save` with `dry_run` (default true) and `idempotency_key`; errors
  NOT_PERMITTED, FIELD_NOT_EDITABLE, INVALID_VALUE, CATEGORY_IN_USE, RECORD_CHANGED, NO_CHANGE and the record_edit
  codes.
- **UI**: `SettingsFrame` (the section list) shared by every section (Carrier Compliance's own nav moves to it); one component per
  section, registered in `registry/core.ts`; Space pages in `vecto/ui/spaces/vecto.json`; routes in `router.ts`.
- **Patches**: none (no schema change).

## Acceptance criteria
- [ ] A TMS Admin renames a status, changes its color and labels, and loads show the new name.
- [ ] Changing the category of a status a load uses is refused with CATEGORY_IN_USE.
- [ ] A Dispatcher sees the sections read-only; a write returns NOT_PERMITTED.
- [ ] An API key is never returned; the preview says Set, Replaced or Cleared.
- [ ] Locking a path on a Role layout drops users' values at that path on their next read.
- [ ] Every write previews with dry_run and replays with the same idempotency key.

## Tests to write
- `vecto/tests/test_settings_screen.py`: settings overview, update, keys, margin limits, number formats; statuses
  (add, rename, CATEGORY_IN_USE, refusals); document types; role layouts (locks, priority); permission denied.
- Tool contract tests in `vecto/tests/test_mcp_contract.py`; frontend tests per section.
