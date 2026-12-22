# Task 0032: what's missing on each load
Issue: #204 · Branch: `feat/0032-whats-missing` · Phase: v0.2 · Modules: Vecto (`services/`, `api/`), UI (`frontend/`)
Depends on: 0013 (load page), 0014 (Load Preview), 0020 (billing), 0025 (Home and Needs Attention), 0028 (compliance
gate), 0030 (compliance policies).
Canvas: boards to request in vecto-UI-mockup (see "Boards"); the UI part waits for them.
Parts: 1 the service, the tool and Needs Attention (no new UI); 2 the Missing list on the load page and in the Load
Preview, after part 1 is merged and the boards exist.

## Goal
Every load says what it still lacks for its next step, so a dispatcher can fix it without checking each tab. The same
answer feeds Home's Needs Attention and the chat ("What's blocking L-13728?").

## What exists today (facts)
- **Status categories** (`services/status.py`): Draft, Planning, Tendering, Covered, Dispatched, In Transit,
  Delivered, Billing, Closed, Cancelled. Status names are configurable (ADR-0006); rules use the category.
- **Load Order** has `shipper`, `equipment_type`, `sell_rate`, `buy_rate`, `assigned_carrier`, `assigned_driver`
  (TMS Driver), `assigned_vehicle` (TMS Vehicle), `trailer_number`, `pod_signature` (Attach), `pickup_date`,
  `delivery_date` and the `stops` table. A stop has `stop_type`, `location`, `scheduled_datetime`, `window_start`,
  `window_end`, `actual_datetime` and `appointment_status` (Appointment Status, with a category: Not Needed, Needed,
  Requested, Confirmed).
- **Compliance:** `carrier.compliance_map` gives a carrier's state (compliant, warning, review, blocked), its reasons
  and its insurance expiry dates; `compliance_gate` refuses tender, accept and dispatch by that state.
- **Billing** (`services/billing.py`): a load's Sales Invoices (customer) and Purchase Invoices (carrier bill), linked
  by `vecto_load_order`.
- **Needs Attention** (`services/load_overview.attention`, brief 0025): NO_CARRIER and NOT_DISPATCHED (pickup due
  within TMS Settings `attention_pickup_hours`), CARRIER_COMPLIANCE (carrier in review or blocked on a moving load or
  an open tender) and NOT_INVOICED (delivered more than `attention_uninvoiced_days` ago). Each rule is written there.
- **The load page** has the tabs Details, Tender and Dispatch, and Billing (`/loads/<number>/<tab>`); the Load Preview
  opens from the lists.
- No transition rules yet (#6): moving a load checks the category order, the compliance gate and the cancel reason,
  nothing else.

## Decisions
Answered on 2026-12-22.
1. **Where it shows.** **Decided:** a Missing list in the load page header and in the Load Preview; each item links
   to the tab or action that fixes it. Home's Needs Attention uses the same service. Not on the Loads list in this
   brief (a Missing column and filter can come later).
2. **Which checks.** **Decided:** a fixed default set per status category (below), in code. Turning checks on or off
   per category in settings comes later, with transition rules (#6).
3. **Missing items don't block.** Proposal: they inform only; nothing refuses a status change because of them (that
   is #6). The compliance gate keeps refusing what it refuses today.

## The checks (default set)
"Next step" is the next category on the main path. Each item has a `code`, a `severity` (`danger` or `warning`), a
`message` naming what's missing, and a `fix` (`tab` and, where there is one, `action`).

| Category now | Code | Missing when | Severity | Fix |
|---|---|---|---|---|
| Draft, Planning | `NO_SHIPPER` | no shipper | danger | details |
| Draft, Planning | `NO_PICKUP` / `NO_DELIVERY` | no Pickup / no Delivery stop with a location | danger | details |
| Draft, Planning | `STOP_NOT_TIMED` | a Pickup or Delivery stop with no scheduled time and no window | warning | details |
| Draft, Planning | `NO_EQUIPMENT` | no equipment type | warning | details |
| Draft, Planning, Tendering | `NO_SELL_RATE` | sell rate empty or 0 | warning | details |
| Draft, Planning, Tendering | `NO_CARRIER` | no carrier assigned (shown on the load only in Tendering; Draft and Planning use it for Needs Attention) | warning | tender · Tender |
| Tendering | `NO_OPEN_TENDER` | no tender waiting for an answer | warning | tender · Tender |
| Covered | `NOT_DISPATCHED` | the load is Covered and its first pickup time has passed | danger | tender · Dispatch |
| Covered | `CARRIER_NOT_ELIGIBLE` | the carrier is Blocked or needs a review | danger | tender · the carrier |
| Covered, Dispatched, In Transit | `INSURANCE_ENDS_BEFORE_DELIVERY` | the carrier's auto liability or cargo insurance ends before the last delivery | danger | tender · the carrier |
| Covered | `NO_BUY_RATE` | buy rate empty or 0 | warning | tender |
| Covered | `NO_DRIVER` / `NO_TRUCK` | no driver / no truck | warning | tender · Dispatch |
| Covered, Dispatched | `APPOINTMENT_NOT_CONFIRMED` | a stop not yet done whose appointment is Needed or Requested | warning | details |
| In Transit | `NO_PICKUP_TIME` | a Pickup stop with no actual time | warning | details |
| Delivered | `NO_DELIVERY_TIME` | a Delivery stop with no actual time | warning | details |
| Delivered | `NO_POD` | no proof of delivery (`pod_signature`) | danger | details |
| Delivered, Billing | `NO_CUSTOMER_INVOICE` | no Sales Invoice that isn't cancelled | danger | billing · create the customer invoice |
| Delivered, Billing | `NO_CARRIER_BILL` | no Purchase Invoice that isn't cancelled | warning | billing · create the carrier bill |

Closed and Cancelled loads have no missing items. The invoice checks only run for users who may read the invoice
DocType; otherwise they're left out, not reported as missing.

## Design
### Part 1: the service, the tool and Needs Attention (no new UI)
- **`vecto/services/load_missing.py`** (new):
  - `missing(load: str) -> dict`: read permission on the load; returns `{load, load_number, category, next_category,
    items: [{code, severity, message, fix: {tab, action}}], count}`, danger first.
  - `missing_many(loads: list[str]) -> dict`: `{load: the same}`, in a few queries (no query per load); the loads
    the user can't read are left out. `missing` calls it.
  - Each check is a small function from the load row (plus its stops, carrier compliance and invoices, read in
    bulk) to an item or nothing; a table `CHECKS = {category: [check, …]}` holds the default set. No status names.
- **Shared predicates.** `load_missing` exposes the facts Needs Attention needs as plain functions over the rows it
  reads in bulk, separate from which items a load shows: `lacks_carrier(load)`, `pickup_overdue(load, now)` and
  `lacks_customer_invoice(loads)` (the set of loads with no Sales Invoice that isn't cancelled). The `NO_CARRIER`,
  `NOT_DISPATCHED` and `NO_CUSTOMER_INVOICE` checks in the table use them.
- **Needs Attention** (`load_overview.py`): keeps its own timing and wording: NO_CARRIER when `lacks_carrier` and the
  pickup is within `attention_pickup_hours`, NOT_DISPATCHED when Covered and `pickup_overdue`, NOT_INVOICED when
  `lacks_customer_invoice` and delivered more than `attention_uninvoiced_days` ago. Each predicate is written once, in
  `load_missing`. CARRIER_COMPLIANCE stays per carrier. No new Home items in this brief; its existing tests
  (`test_covered_but_not_dispatched` and the others) stay green unchanged.
- **Tool** `vecto.api.load.missing` → `vecto_load_missing`, READ: `load_id` (one) or `load_ids` (up to 50); returns
  `{items: [missing result + url]}`. Read-only, idempotent. Errors: LOAD_NOT_FOUND, INVALID_LIMIT. For "what's
  missing on my loads delivering today?" the agent lists the loads with the existing list tool, then calls this.
- **Docs:** a row in the MCP_AND_CHAT tool catalog.

### Part 2: the Missing list (boards)
- **Load page header:** a "Missing" summary (count and the worst severity) that opens the list; each item's link
  goes to its tab and, where there is one, starts the action (Tender, Dispatch, the billing tab's create actions).
- **Load Preview:** the same list, compact.
- Both update with the load (brief 0031 realtime): they read `missing` with the load and refresh with it.
- Empty state: nothing shown, or "Nothing missing" where the boards put it.

## Boards
Request from vecto-UI-mockup: the Missing summary in the load page header (none, warnings only, with danger items),
the list open, and the Load Preview's version, in light and dark.

## Out of scope (do NOT build)
- Refusing a status change because something is missing (#6).
- Settings to turn checks on or off, or custom checks (later, with #6).
- A Missing column or filter on the Loads list; new Home blocks.
- Documents per customer (#35): proof of delivery is the `pod_signature` field only.
- Tracking and check calls (#86).

## Acceptance criteria
- [ ] A Planning load with no shipper and no delivery stop lists NO_SHIPPER and NO_DELIVERY, danger first.
- [ ] A Covered load whose carrier's cargo insurance ends before the delivery date lists
      INSURANCE_ENDS_BEFORE_DELIVERY.
- [ ] A Delivered load with a POD and both invoices lists nothing; without a carrier bill it lists NO_CARRIER_BILL.
- [ ] A Closed or Cancelled load lists nothing.
- [ ] Renaming a Load Status doesn't change any result (categories only).
- [ ] A user who can't read the load gets LOAD_NOT_FOUND from the tool; `missing_many` leaves the load out.
- [ ] A user who can't read Sales Invoices sees no invoice items rather than a false "missing".
- [ ] `missing_many` over 50 loads runs a fixed number of queries.
- [ ] Needs Attention gives the same items as before for the existing tests, with its carrier, dispatch and invoice
      facts read from `load_missing`'s predicates.
- [ ] A Covered load whose pickup time has passed lists NOT_DISPATCHED, even with its driver, truck, appointments and
      insurance complete.
- [ ] Part 2: the boards' summary and list on the load page and preview, links that open the right tab or action,
      light and dark.

## Tests to write
- `vecto/tests/test_load_missing.py`: each check, the category table, permissions (load, invoices), renamed status,
  query count for many loads.
- `test_load_overview.py`: still green; NO_CARRIER and NOT_INVOICED come from the shared checks.
- Tool contract test for `vecto_load_missing` (schema, one and many, errors).
- Part 2, Vitest: the summary and list, links per `fix`, empty state.

## Notes for the implementer
- Insurance dates: `compliance_map` already reads them (`insurance.auto.expiry`, `insurance.cargo.expiry`); compare
  with the last Delivery stop's scheduled time, else the window end, else `delivery_date`.
- A stop is "done" when it has an `actual_datetime`.
- Reuse `load_overview`'s category helpers and `billing.py`'s invoice lookups rather than new queries.
