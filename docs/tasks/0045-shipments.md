# Task 0045: Shipments
Issue: F-033 (Shipments: customer orders with several stops, split into loads; new row) · Phase: v0.2 ·
Modules: Vecto (Shipment Order, Equipment Type, Load Order), `services/`, `api/`, `frontend/`
Depends on: 0002 (loads, stops, statuses), 0041 (rate sheets and the rating service).
Boards: `shipments` 76 (Shipments list), 77 (Shipment Order: Split Into Loads), 78 (Shipment Order: before splitting).
One PR (maintainer's choice), branch `feat/0045-shipments`.

## Goal
Operations staff record a customer's order with one pickup and several deliveries, look it over, and split it into
loads, one truck per delivery or trucks filled to the equipment's payload, after a preview that shows exactly the
loads to be created. The order then follows its loads to Delivered.

## What exists today (facts)
- Load Order: `shipper`, `load_type`, `origin`, `destination`, `pickup_date`, `delivery_date`, `po_number`,
  `commodity`, `weight` with `weight_uom`, `pieces`, `equipment_type`, `miles`, `currency`, `sell_rate`, `fsc_sell`,
  stops (Load Stop Detail: `sequence`, `stop_type`, `location`, `window_start`, `window_end`, …; no weight or
  reference per stop). A load's status changes only through `services/load_lifecycle.py`.
- A Won quote creates one Draft load (`services/quote.py` `create_load`), which is the pattern for building a load
  from another record.
- `services/rating.py` `rate_lane` prices a lane from the shipper's rate sheet (else the general tariff) plus fuel,
  and says what's missing (for example miles for a Per Mile line).
- Equipment Type has only `equipment_name`, `is_active` and `description`: no payload.
- PHASE_SPEC's Name Mapping says a separate Shipment Order "is deferred until a customer needs it". ARCHITECTURE lists
  "Shipment Order: customer's request; can produce 1..n Loads".
- Configurable statuses with fixed categories exist for loads, freight bills, quotes and claims (ADR-0006), with a
  shared Settings screen.

## Decisions (maintainer, 2026-12-29)
1. **Add Shipment Order now**, in the Vecto module next to Load Order. A DECISION_LOG row records that the deferral in
   PHASE_SPEC ends (PHASE_SPEC itself stays the maintainer's to edit). Loads made without an order work as today.
2. **Statuses are configurable** (Shipment Order Status, fixed categories Received, Planned, In Progress, Delivered,
   Cancelled, with a Settings page), and **Vecto moves the order by category as its loads move**.
3. **Max Payload on Equipment Type**, with its weight UOM. Fill Trucks is refused with a hint when the order's
   equipment has none.
4. **Fill Trucks** adds deliveries to a truck **in stop order** until the next one would go over the payload, then
   starts a new truck. A delivery is never split; one heavier than the payload gets its own truck with a warning.
5. **Each planned load is priced by `rate_lane`** for its lane and equipment; a load with no matching rate is created
   without a price, and the preview says so.
6. **Source** field on the order (Manual, Email, EDI 204, Portal); orders made in Vecto or by a tool are Manual.
7. **Quotes keep creating a single load**; "quote → shipment order" is a follow-up.
8. **One PR** for backend and screens.

## Proposals (for the maintainer's OK)
- **DocTypes (module Vecto):**
  - **Shipment Order** (track_changes, UUIDv7, number from Vecto Numbering `SO-.####`): `shipper` (required),
    `customer_po` (Data), `commodity` (Link Commodity), `equipment_type` (Link, required to split), `temperature`
    (Data, for example "Reefer −10 °F"), `currency` (default the company's), `source` (Select, decision 6), `status`
    (Link Shipment Order Status), `owner_user` (Link User, "owner" on board 78's activity), `notes`, and child table
    `stops`. Read-only totals: `total_weight` with `weight_uom`, `total_pieces`, `deliveries`, `loads_count`,
    `loads_covered`, `loads_delivered`, `total_sell`.
  - **Shipment Order Stop** (child): `sequence`, `stop_type` (Pickup, Delivery), `location` (Link TMS Location),
    `window_start`, `window_end`, `weight`, `pieces` (shown as Pallets), `reference` (Data, the PO on board 78),
    `load` (Link Load Order, read-only, set by the split).
  - **Shipment Order Status**: same shape as Claim Status (`status_name`, `category`, `color`, `sort_order`,
    `is_default_for_category`, `is_active`), seeded with one per category, through the shared status service.
  - **Load Order** gets `shipment_order` (Link, read-only), shown on the load page.
  - **Equipment Type** gets `max_payload` (Float) and `payload_uom` (Link UOM).
- **Rules:**
  - An order has **exactly one Pickup, first, and at least one Delivery**; deliveries' weights are in the order's
    weight UOM; Weight on the pickup row is the sum of the deliveries (read-only).
  - Stops and header fields are edited only while the order is in the Received category (before splitting).
  - **Split** (dry run → confirm) with `mode` = `per_delivery` or `fill_payload`: the dry run returns the plan
    (trucks with their stops, weight, pieces, percent of payload, sell price and its source or the reason it has
    none, warnings) and a `confirm` token; confirm refuses a changed plan (`PLAN_CHANGED`), like quote send. Each
    load: shipper, equipment, commodity, currency, pickup then its deliveries with their windows, `pickup_date`
    and `delivery_date` from the windows, `weight` and `pieces` summed, `po_number` the joined references,
    `shipment_order` set, priced from `rate_lane` (pickup → last delivery; extra deliveries add no stop-off charge
    in this brief). Loads start in the Draft category. The order moves to Planned and each delivery stop records
    its load. A repeated idempotency key replays.
  - **Follow loads** (a Load Order `on_update` hook through a service): Planned once split; In Progress once any
    load is in the In Transit category or later; Delivered once every load is in Delivered, Billing or Closed.
    "Loads Covered" counts loads with an assigned carrier. A cancelled load is left out of the counts.
  - **Cancel** (dry run → confirm) a Received order moves it to Cancelled; a split order can't be cancelled while
    it has open loads (`HAS_LOADS`).
- **Tools (`vecto.api.shipment_order`):** `list` (READ: status category, shipper, search; `limit`/`cursor`), `get`
  (READ: the order with stops, loads, totals, progress and activity), `create`, `update` (header and stops), `split`
  (WRITE, the plan in the dry run), `cancel`; `vecto.api.shipment_order_status.list` and `.save` like claim statuses.
  Every write has `dry_run` and `idempotency_key`.
- **Who can do what:** Dispatchers, Account Managers and TMS Admins create, edit and split orders (splitting also
  needs Load Order create); Tracking Reps and TMS Finance read. Reads go through `frappe.get_list` /
  `has_permission`, so User Permissions on Shipper limit orders too; a Website User is refused.
- **Screens:**
  - **Shipments** in the sidebar under Operations, above Loads (board 76): the list on the shared DataTable with
    Order, Status, Customer, Pickup, Deliveries, Weight, Pickup Date, Loads Covered and Came From; Open Orders and
    All views; New Shipment Order.
  - **Order page** (board 78): the header strip, Stops on This Order (editable before splitting, with Add Stop),
    Loads (with links), Order Totals, Progress (Received, Planned Into Loads, Covered, Delivered) and Activity
    (the record's timeline). **Split Into Loads** opens the plan inline (board 77) with One Truck per Delivery /
    Fill Trucks to Payload Limit, truck cards with the payload bar, Cancel and Confirm and Create N Loads.
  - **Settings → Shipment Order Statuses** on the shared statuses screen; **Max Payload** on the equipment types
    settings screen.

## Out of scope (do NOT build)
- Intake, email, EDI 204 or portal channels (only the Source value); quote → shipment order; several pickups;
  splitting a delivery across trucks; best-fit packing; route optimisation; stop-off charges for extra deliveries;
  re-splitting after loads exist (cancel the loads, then the order can be edited again: a follow-up).

## Acceptance criteria
- [ ] Board 78's order splits per delivery into 3 loads, each with the pickup and one delivery, priced from the
      customer's rate sheet; the loads created are exactly the plan previewed.
- [ ] Fill Trucks with a 44,000 lb payload groups deliveries in stop order and never splits one; an oversize
      delivery gets its own truck with a warning; no payload on the equipment is refused with a hint.
- [ ] The order moves Received → Planned → In Progress → Delivered as its loads move.
- [ ] Stops can't change after splitting; a repeated key doesn't create loads twice; a changed plan is refused.
- [ ] A Tracking Rep reads but can't split; a Website User is refused.

## Tests to write
- `vecto/tests/test_shipment_order.py`: stop rules, both split modes (exact fit, oversize, one delivery), pricing with
  and without a matching rate, replay and changed plan, status following loads (cancelled loads left out),
  permissions per role.
- Tool contract tests for every tool; frontend tests for the plan cards, the payload percent and the list module.

## Notes for the implementer
- Never compare status names: use the category (ADR-0006). Load status changes stay in `load_lifecycle.py`.
- Build loads like `quote.create_load`; validate the loads in the dry run without inserting (no numbers used).

## Open questions
- None at approval (maintainer, 2026-12-29: brief and proposals approved).
