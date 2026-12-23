# Task 0034: transition rules
Issue: #6 (F-006, Known Gap G3) · Branch: `feat/0034-transition-rules` · Phase: v0.2 · Modules: Vecto (`services/`,
`api/`, a new DocType), UI (`frontend/`)
Depends on: 0003 (Load Status), 0013 (Change Status), 0032 (what's missing).
Canvas: boards 29 (Settings · Load Statuses), 35–38 (Change Status) exist; boards for the rules screen and the refused
move are to request (see "Boards"). The UI part waits for them.
Parts: 1 the DocType, the rules in `load_lifecycle` and the tools (no new UI); 2 the rules screen in Settings and the
Change Status dialog showing why a move is refused, after part 1 is merged and the boards exist.

## Goal
A company decides who may move a load from one status to another and what the load must have first (a reason, fields,
nothing missing), without code. Every path obeys the same rules: the SPA, Desk, REST, MCP and the chat.

## What exists today (facts)
- **Load Status** rows (data) with a fixed `category`, `is_default_for_category`, `sequence`, `is_active`, `color`,
  `billable_cancellation`, `customer_label`, `carrier_label`. Defaults are seeded by `vecto/install.py`.
- **`services/load_lifecycle.py`** is the only way a status changes: `allowed_transitions`, `blocked_transitions`,
  `transition` (dry run, idempotency key, `modified`, compliance gate into Dispatched) and `move_to_category` (used by
  tendering and billing with source System). `_validate` applies the fixed category guards (`status.check_category_move`),
  STOPS_REQUIRED out of Draft and REASON_REQUIRED into Cancelled.
- The fixed guards (PHASE_SPEC): forward at most one category; Billing only from Delivered (or a billable
  cancellation); Closed only from Billing; back only Tendering → Planning and Covered → Planning; Cancelled only before
  In Transit. Guard 4 says a move within a category needs a transition row; today any same-category move is allowed.
- **What's missing** (brief 0032) gives each load's items by code (NO_POD, NO_CUSTOMER_INVOICE…); they inform only, and
  that brief left blocking to these rules.
- Sources: User, API, MCP, Assistant, System. System moves are Vecto's own: a tender accepted (→ Covered), rejected or
  expired (→ Planning), an invoice made or cancelled (→ Billing, or back).
- Change Status (SPA and Desk) lists `allowed_transitions` and shows `blocked_transitions` with the guard's reason.

## Decisions (accepted as proposed, 2026-12-23)
1. **What a rule is.** **Decided:** a **Load Status Transition** row: `from_status` and `to_status` (Links to Load Status;
   a blank `from_status` means any status), `allowed_roles` (Table MultiSelect of Role; empty means anyone who can edit
   the load), `requires_reason` (Check), `required_fields` (a child table picking from a fixed list of Load Order
   fields), `blocking_missing` (a child table picking 0032 codes that refuse the move), `is_active`, `description`.
2. **No row means allowed.** **Decided:** rules only add limits. A move with no matching row follows the category guards
   alone, as today, so existing sites behave the same until someone adds a row. Guard 4 (same-category moves need a
   row) stays relaxed; a setting to allow only listed moves can come later.
3. **Which row applies.** **Decided:** the most specific active row: exact `from_status` before a blank one; scoped rows
   before unscoped (decision 4). Only one row applies to a move; it never adds up with others.
4. **Scope.** **Decided:** optional `customer` (Shipper) and `load_type` on a row; resolution customer → load type →
   default, as ARCHITECTURE §4 says ("customer → mode → default"; Vecto's mode today is `load_type`).
5. **System moves.** **Decided:** rows apply to User, API, MCP and Assistant moves. System moves (tender answers and
   expiry, invoices) skip `allowed_roles` and `requires_reason` (no person chose them) but still obey the category
   guards. Required fields and blocking missing items **do** apply to them, and the action that caused the move fails
   with the rule's reason (e.g. accepting a tender is refused when the rule into Covered needs a field the load lacks).
6. **Reasons on backward moves.** **Decided:** shipped default rows require a reason for Tendering → Planning and Covered
   → Planning by a person, as the Change Status board asks; Cancelled keeps its built-in reason rule. The reason goes in
   the Load Status Log as today.
7. **Default rows.** **Decided:** seeded by `install.py` and a patch for existing sites (rows are configuration people
   edit, so not fixtures), only the two of decision 6. Nothing else is restricted by default.
8. **Who edits rules.** **Decided:** TMS Admin and System Manager create and change rows; everyone who reads loads may
   read them (so Change Status can explain a refusal).

## In scope
- The DocType and its child tables; rule resolution; enforcement in `transition` and `move_to_category`.
- `allowed_transitions` drops moves the user's roles can't make and marks `requires_reason` and what's required;
  `blocked_transitions` gives the rule's reason per status as well as per category.
- Error codes ROLE_NOT_ALLOWED, REASON_REQUIRED, FIELDS_REQUIRED (with the fields), MISSING_BLOCKS (with the items).
- Read and write tools for rules; the default rows and their patch.

## Out of scope (do NOT build)
- Conditions as expressions and auto-actions (ARCHITECTURE §4); tracking events per change (#31); customer and carrier
  labels and EDI 214 codes (#43).
- A setting to allow only listed moves (decision 2).
- Approval flows (someone else approves a refused move).

## Design
### Part 1: service and tools
- **DocType** Load Status Transition (module Vecto, `track_changes`, UUIDv7 IDs per ADR-0008), with child tables Load
  Status Transition Role (`role`), Load Status Transition Field (`fieldname`, Select from a fixed list in
  `services/transition_rules.py`: shipper, po_number, equipment_type, sell_rate, buy_rate, assigned_carrier,
  assigned_driver, assigned_vehicle, trailer_number, pod_received…), Load Status Transition Missing (`code`, Select of
  the 0032 codes). Validation: from and to differ, the move passes the category guards (a row can't open a move the
  guards forbid), no two active rows with the same from, to and scope.
- **`services/transition_rules.py`:** `rule_for(load, from_status, to_status)` (decisions 3–4), `check(load, rule,
  *, source, reason) -> list[error]`, `describe(rule) -> {roles, requires_reason, fields, missing}`. Reads rows in one
  query per call, cached per request.
- **`load_lifecycle`:** `_validate` calls `transition_rules.check` after the category guards; `allowed_transitions` and
  `blocked_transitions` use it; `move_to_category` applies decision 5.
- **Tools:** `vecto.api.transition_rule.list` (READ), `get` (READ), `save` (WRITE, dry run and idempotency key, TMS
  Admin), `delete` (WRITE). `vecto.api.load.allowed_transitions` and `transition` document the new codes.
- **Patches:** create the default rows of decision 6 on existing sites.

### Part 2: the UI (boards)
- Settings → Load Statuses gains a Transitions section: a list of rules (from → to, roles, reason, fields, missing),
  and an editor with a preview of what changes, then Save Rule.
- Change Status: moves the user can't make show the rule's reason; a reason box appears when the rule requires one;
  required fields and blocking missing items are listed with links to fix them (0032's fix buttons).

## Boards
Request from vecto-UI-mockup: the Transitions list and the rule editor in Settings; Change Status with a move refused by
a rule (role, required field, missing item) and with a required reason; light and dark.

## Acceptance criteria
- [ ] With no rows, every move allowed today is still allowed (existing tests stay green).
- [ ] A row limited to a role refuses others (ROLE_NOT_ALLOWED) and hides the move from their `allowed_transitions`.
- [ ] A row requiring fields or blocking missing items refuses the move with each one named; filling them in allows it.
- [ ] The most specific row wins: customer, then load type, then default; exact from before any.
- [ ] Renaming a status keeps its rows working (they link to the record, not the name).
- [ ] System moves follow decision 5; a tender accept refused by a rule leaves the tender Pending.
- [ ] Only TMS Admin and System Manager can save rules; the rule tools preview first and commit once per key.

## Tests to write
- `vecto/tests/test_transition_rules.py`: resolution order, each check, role refusal, system moves, renamed status,
  validation of rows, permissions.
- `test_load_lifecycle.py` and `test_tendering.py`: still green with no rows; with a rule into Covered, accept refused.
- Tool contract tests for the rule tools and the new transition codes.
- Part 2, Vitest: the Transitions list and editor, Change Status reasons.

## Notes for the implementer
- Rules use Load Status records and categories, never status names in code (ADR-0006).
- Keep `check` free of queries per load in lists: `allowed_transitions` resolves all rows for the load once.
- MISSING_BLOCKS reuses `load_missing.missing` so the codes and messages match the Missing list.
