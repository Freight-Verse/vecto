# Task 0003: Status categories and the load lifecycle service
Issue: #6 · Branch: `feat/0003-load-lifecycle` · Phase: M0 · Module: Vecto
Depends on: nothing new (builds on the Phase 1–2 code on `develop`).

> Re-cut 2026-12-11 against `develop`. Uses the canonical names in `docs/PHASE_SPEC.md` (Load Order,
> Load Status Log, TMS Settings). Configurable transition rows (`Load Status Transition`) move to a
> follow-up brief; this one enforces the fixed category guards only, as PHASE_SPEC allows.

## Goal
Every change to `Load Order.status` goes through `vecto/services/load_lifecycle.py`, which applies the fixed
category guards (ADR-0006) and writes a Load Status Log row. Code never compares status names. A direct
edit of `status` from Desk, REST or `/api/v2/mcp` `update_document` is rejected.

## In scope
- **Load Status** fields: `category`, `is_default_for_category`, `customer_label`, `carrier_label`,
  `billable_cancellation` (per PHASE_SPEC "Phase 2 → Load Status").
- `vecto/services/status.py` and `vecto/services/load_lifecycle.py`.
- Move `vecto/utils/load.py` to `vecto/services/load.py` (totals + status log); delete `vecto/utils/load.py`.
- Remove hard-coded status names from `api/v1/loads.py`, `doctype/tender/tender.py`, `doctype/load_order/load_order.py`.
- Seed statuses from `install.py` plus a patch; **drop** `fixtures/load_status.json` and its `hooks.py` entry.
- Guard against direct `status` edits on Load Order.
- `vecto.api.load.transition` and `vecto.api.load.allowed_transitions` (plain `@frappe.whitelist`, thin).
- Desk "Change Status" button on Load Order.

## Out of scope (do NOT build)
- `Load Status Transition` rows (roles, required fields, conditions, mode/customer scope): follow-up brief.
- `@vecto_tool` registration and MCP audit (brief 0005/0006 wrap this service).
- Tender fixes from Known Gaps (second accept overwrites carrier, `ignore_permissions` in `tender.py`,
  "Do Not Use" carrier check, expiry leaving the load in Tendering, `db.set_value` in `expire_pending_tenders`)
  and guards on `assigned_carrier` / `buy_rate`: separate brief. This brief only replaces the status names they use.
- Load Event / Tracking Event DocType (Phase 6). Status changes write Load Status Log rows.
- Notifications, EDI 214, portal updates.

## Design

### Load Status: new fields
| fieldname | fieldtype | notes |
|---|---|---|
| category | Select | `Draft\nPlanning\nTendering\nCovered\nDispatched\nIn Transit\nDelivered\nBilling\nClosed\nCancelled`; required |
| is_default_for_category | Check | at most one active row per category (validate) |
| customer_label | Data | defaults to `status_name` on save |
| carrier_label | Data | defaults to `status_name` on save |
| billable_cancellation | Check | only allowed when category = Cancelled |

Controller validation (shape only): one default per category; the last active status of a category can't be
disabled; `billable_cancellation` only on Cancelled.

### `vecto/services/status.py`
```python
STATUS_CATEGORIES = ("Draft", "Planning", "Tendering", "Covered", "Dispatched",
                     "In Transit", "Delivered", "Billing", "Closed", "Cancelled")

def category_of(status: str) -> str: ...
def default_status(category: str) -> str:
    """Name of the active default status for a category; raises STATUS_NOT_CONFIGURED if none."""
def check_category_move(from_cat: str, to_cat: str, *, to_status: str) -> dict | None:
    """None if allowed, else {code: "CATEGORY_GUARD", message, hint}."""
```
Fixed guards (PHASE_SPEC "Load Lifecycle — Status Categories"):
1. Forward move skips at most one category. Billing only from Delivered, or from Cancelled into a
   `billable_cancellation` status. Closed only from Billing.
2. Backward only Tendering → Planning and Covered → Planning.
3. Cancelled only from categories before In Transit; nothing leaves Cancelled except the TONU path in rule 1.
4. Same-category moves are allowed (no transition rows yet).

### `vecto/services/load_lifecycle.py`
```python
def allowed_transitions(load_name: str) -> list[dict]:
    """[{status, category, color}] the current user can move this load to (active statuses passing the guards)."""

def transition(load_name: str, to_status: str, *, reason: str | None = None,
               dry_run: bool = False, idempotency_key: str | None = None,
               source: str = "User") -> dict:
    """Returns {ok, dry_run, load, from_status, to_status, from_category, to_category,
    status_log, errors: [{code, message, hint}]}."""

def move_to_category(load_name: str, category: str, **kwargs) -> dict:
    """For internal callers (tendering, tender accept): resolve default_status(category), then transition()."""
```
Behaviour of `transition`:
1. `frappe.has_permission("Load Order", "write", load_name)` (and `submit` rights are not required; status is `allow_on_submit`).
2. `to_status` must exist and be active → `STATUS_NOT_FOUND` / `STATUS_INACTIVE`.
3. Same status → `NO_CHANGE`. Guard check → `CATEGORY_GUARD`. Cancelled category requires `reason` → `REASON_REQUIRED`.
4. `dry_run=True`: return the result; write nothing.
5. Idempotency: if a Load Status Log row on this load has the same `idempotency_key` and `status`, return the
   earlier result with no write; same key with another status → `IDEMPOTENCY_CONFLICT`.
6. Apply: set `load.flags.via_lifecycle = True`, set `status`, append the log row (`notes` = reason, plus
   `source` and `idempotency_key`), save. One transaction; any error rolls back.

### Load Status Log: new fields
`source` Select `User\nAPI\nMCP\nAssistant\nSystem` · `idempotency_key` Data (indexed). Both read-only.

### Direct-edit guard
`LoadOrder.validate`: on insert, set `status` to `default_status("Draft")` (replacing the literal `"Draft"`).
On update, if `status` changed and `not self.flags.via_lifecycle` → throw `frappe.ValidationError` with
code `USE_LIFECYCLE` and a hint naming `vecto.api.load.transition`. Same check in `before_update_after_submit`.

### Callers to change
- `api/v1/loads.tender_load`: if the load's category is Draft or Planning → `move_to_category(load, "Tendering", source="API")`.
- `tender.sync_load_order_status`: `move_to_category(load, "Covered", source="System")`; keep its carrier/rate
  copy as it is today (its fixes are in the tender brief).
- `tasks.expire_pending_tenders`: unchanged here.

### API (`vecto/api/load.py`, thin)
`transition(load, to_status, reason=None, dry_run=0, idempotency_key=None)` (POST) and
`allowed_transitions(load)` (GET). Parse, call the service with `source="API"`, return its dict.
`vecto/api/v1/loads.py` stays where it is for now.

### Desk
"Change Status" button on a submitted Load Order: lists `allowed_transitions`, asks for a reason for Cancelled,
calls `transition` with `dry_run=1`, shows from → to, then calls again for real.

### Seeding (install + patch, insert if missing, never overwrite)
Existing defaults get categories: Draft→Draft, Quoting→Planning, Tendered→Tendering, Confirmed→Covered,
In Transit→In Transit, Delivered→Delivered, Invoiced→Billing, Cancelled→Cancelled (each default for its category).
Add: Dispatched (Dispatched), Closed (Closed), TONU (Cancelled, `billable_cancellation`, not default).
- `vecto.patches.v0_1.set_load_status_categories`: for existing rows **with no category**, set it from the
  list above by name (the only place names are used: matching records the installer created). Rows it can't
  match get `Planning` and a message in the migrate log.
- Remove `{"dt": "Load Status"}` from `hooks.fixtures`; delete `vecto/fixtures/load_status.json`.

## Acceptance criteria
- [ ] Every allowed category move works; each guard blocks its illegal move with `CATEGORY_GUARD`.
- [ ] Editing `status` directly via Desk form save, `frappe.client.set_value` and `/api/v2/mcp` `update_document` fails with `USE_LIFECYCLE`.
- [ ] Dry run writes nothing (no status change, no log row).
- [ ] Same idempotency key twice → one log row, same result; same key + other status → `IDEMPOTENCY_CONFLICT`.
- [ ] Renaming "Confirmed" to "Booked" keeps tender accept working (category lookup).
- [ ] A user without write on the load gets a permission error.
- [ ] `grep -rn '"Draft"\|"Quoting"\|"Tendered"\|"Confirmed"' vecto --include=*.py` finds only `install.py` and the patch.
- [ ] Migrate on a site that has the old fixture rows sets their categories and keeps user edits.

## Tests to write
- `vecto/tests/test_load_lifecycle.py`: each guard; dry run; idempotency replay and conflict; reason required;
  permission denied; direct-edit rejection (form save and `frappe.client.set_value`); rename safety;
  rollback when save fails.
- `vecto/vecto/doctype/load_status/test_load_status.py`: one default per category; last active can't be disabled;
  `billable_cancellation` only on Cancelled.
- Update `test_phase2.py` where it sets `status` directly.

## Notes for the implementer
- Keep the returned dict stable: it becomes the MCP tool output in 0006.
- The guard flag is set only inside `transition`; don't expose a way to set it from REST.
- Diff budget: < 400 lines excluding DocType JSON. If it grows, split the Desk button into its own PR.
