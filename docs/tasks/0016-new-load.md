# Task 0016: New Load from the SPA
Issue: #TBD · Branch: `feat/0016-new-load` · Phase: v0.1.0 · Modules: UI (`frontend/`), Vecto (`vecto.api.load`)
Depends on: 0013 (Load Form), 0015 (list views). Canvas: "Vecto UI foundation prototype", boards 39 New Load and
40 New Load · Missing and Wrong Fields (`Dialogs.dc.html`).

## Goal
Dispatchers create a load from the SPA in one short dialog. Vecto assigns the number, the load starts in the
Draft category, and the Load Form opens for stops, rates and documents.

## In scope
- **New Load** button (primary) in the Loads header, and the **N** key on the load screens (not while typing).
- **Dialog** (board 39), 640 px:
  - Header: "New Load" and "The load number is assigned when you create it. Add stops, rates and documents on the
    full form."
  - Fields in two columns: Customer* (Shipper picker), Load Type (FTL / LTL / Partial segmented), Origin* and
    Destination* (TMS Location pickers), Pickup Date, Delivery Date, Commodity (picker), Weight (in the default
    weight unit), PO Number, Sell Rate (site currency).
  - Footer: Open Full Form, Cancel, Create Load.
- **Errors** (board 40): the server's field errors on their fields plus a summary ("2 fields need attention before
  the load can be created."). Delivery before pickup is refused.
- **Create Load** checks with a dry run, then creates the load with one idempotency key (a double click creates one
  load). A toast confirms with an Open action, the list refreshes, and the new row is shown in the Record Preview.
- **Open Full Form** creates the load the same way, then opens its Load Form.
- **New write tool `vecto.api.load.create`.**

## Out of scope (do NOT build)
- Fill From Document (AI intake from a rate confirmation or email; epic #76).
- Import (boards 52–54) and Shipment Orders (76–78).
- Several stops or accessorials in the dialog: the Load Form adds them.

## Design
- **Service** `vecto/services/load_edit.py`:
  `create_load(values: dict, *, dry_run: bool = True) -> dict`.
  - **Allow-list:** shipper, load_type, origin, destination, pickup_date, delivery_date, commodity, weight,
    po_number, sell_rate. Anything else returns `FIELD_NOT_EDITABLE`.
  - **Stops:** a Pickup at the origin and a Delivery at the destination. The dates go on the load (Pickup Date,
    Delivery Date); stop windows are set on the Load Form, since a date alone isn't an appointment. The status is
    the Draft category's default (ADR-0006); the weight unit comes from TMS Settings.
  - **Dry run:** the same checks without inserting, so no document number is used up (numbers come from a
    sequence; ADR-0008).
  - **Errors** with a `field`: `REQUIRED`, `LINK_NOT_FOUND`, `INVALID_OPTION`, `INVALID_NUMBER`,
    `DELIVERY_BEFORE_PICKUP`.
  - **Permission:** create on Load Order.
- **Tool** `vecto.api.load.create(…fields, dry_run=True, idempotency_key=None)`:
  - Write, POST, `@vecto_tool(read_only=False, idempotent=True)`.
  - Returns `{ok, dry_run, replayed, load, load_number, url, preview: {changes}, errors}`.
  - The dry run returns the field-by-field preview and creates nothing.
- **UI:** `NewLoadDialog.vue` built from Frappe UI controls (`LinkValue`, `TabButtons` for Load Type, `DatePicker`,
  `TextInput`) and a Frappe UI `Dialog`. Every label goes through `__()`.
- **Patches:** none (no schema change).

## Acceptance criteria
- [ ] Creating with only Customer, Origin and Destination makes a Draft load with two stops; the dialog closes and
      the toast names the load number.
- [ ] Missing or wrong fields show on the fields with the summary, and nothing is created.
- [ ] A double click on Create Load creates one load (one idempotency key).
- [ ] A user without create permission on Load Order doesn't see New Load, and the tool refuses.
- [ ] The dry run over MCP returns the preview and creates nothing.

## Tests to write
- `vecto/tests/test_load_create.py`: the allow-list, required fields and links, delivery before pickup, the stops
  that are built, the Draft status, the weight unit default, permission denial, dry run vs commit, idempotent replay.
- MCP contract test: `vecto.api.load.create` dry run, then commit, then replay.
- Vitest: dialog errors and summary, one call on a double click, Open Full Form navigates.

## Notes for the implementer
- Reuse `LinkValue` (filters) for pickers and `errorsByField` (`loadEdit.ts`) for errors.
- `apply_lane_from_stops` already keeps Origin and Destination in line with the stops (#134).
