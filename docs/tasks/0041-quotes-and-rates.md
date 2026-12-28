# Task 0041: Quotes and Rates
Issue: F-023 (Rating and quotes) · Phase: v0.2 · Modules: Vecto Rating (new: Rate Sheet, Rate Zone, FSC Table, Diesel
Price, Quote, Quote Status), Vecto (TMS Settings, Load Order), `services/`, `api/`, `frontend/`
Depends on: 0038 (charge codes), 0033 (margin bands), 0037 (Settings, document numbers), 0029/0031 (realtime updates).
Boards: `quotes-and-rates` 62–70, 111, 227–243. Board 70 (Accessorials) is already built as Settings → Charge Codes
(0038).
Parts (each starts after the one before is merged):
- **Part 1a: Rate Sheets and fuel surcharge, backend** (branch `feat/0041-rate-sheets-backend`).
- **Part 1b: Rate Sheets and fuel surcharge, screens** (branch `feat/0041-rate-sheets-screens`): boards 67–69,
  227–243.
- **Part 2: Quotes, backend** (branch `feat/0041-quotes-backend`).
- **Part 3: Quotes, screens** (branch `feat/0041-quotes-screens`): boards 62–66, 111.

## Goal
Sales prices a quote from the customer's rate sheet, recent loads on the lane or by hand, sees the margin against the
company's bands, sends it to the customer by email, and turns an accepted quote into a Load Order in one step. Rate
sheets and the fuel surcharge table give the same price on quotes and on new loads.

## What exists today (facts)
- Loads carry `sell_rate`, `fsc_sell`, `buy_rate`, `fsc_buy`, `rate_override`, totals and margin; rates are typed by
  hand. Charges and charge codes (Accessorial) exist with a customer and a carrier rate (0038).
- Margin bands: TMS Settings `margin_low_below` (default 10) and `margin_good_from` (default 15), `services/margin.py`.
- Load Order: `shipper`, `origin`, `destination` (TMS Location), `equipment_type` (Link Equipment Type), `load_type`
  (FTL, LTL, Partial), `commodity`, `weight` + `weight_uom`.
- Document numbers come from TMS Settings → Document Numbers (ADR-0008). Roles: Account Manager, Dispatcher, TMS
  Admin, TMS Finance and others; there is no "Operations Manager".
- Nothing about rate sheets, fuel tables or quotes exists in code. PHASE_SPEC Phase 3 has a first field list.

## Decisions (maintainer, 2026-12-28)
1. Rate Sheets and fuel first, then the Quote backend, then the Quote screens. Part 1 is split by layer (1a, 1b)
   because boards 227–243 (Import Lines, Edit Dates, line dialogs, states) put it over the size cap.
2. A quote below the minimum margin needs approval from a **TMS Admin** (or System Manager). No new role.
3. The **minimum** is the margin band's `margin_low_below`, the **target** its `margin_good_from`. No per-customer
   minimum for now.
4. **Send Quote emails it from Vecto**: the previewed email with the quote PDF, through the site's outgoing email
   account, recorded on the quote. Without an outgoing account Send is refused with a hint.
5. Quote statuses are **configurable, like freight bills**: a **Quote Status** DocType with fixed categories the rules
   use (Draft, Sent, Won, Lost, Expired); names, colours and order editable in Settings → Quote Statuses.
6. **Per Mile** lines price from a **Miles** value typed on the quote (or in the lane test). Without miles a Per Mile
   line shows "needs miles" and gives no price. A mileage provider can fill miles later.
7. **Who edits:** quotes: Account Manager, Dispatcher and TMS Admin create, price and send. Rate sheets and the fuel
   table: Account Manager and TMS Admin edit; other Vecto roles read.

## Part 1: Rate Sheets and fuel surcharge (boards 67, 68, 69)
**DocTypes** (module Vecto Rating, UUIDv7 names, `track_changes`):
- **Rate Sheet**: as PHASE_SPEC, plus `currency` (Link Currency, required; default the company's). `is_active`
  defaults to 0: **a new sheet is a Draft** and prices nothing until **Activate Sheet** (boards 232, 241), which needs
  at least one line and is refused while an active sheet for the same party and rate type overlaps its dates. The
  status is shown as Draft, Active, Expiring (within 30 days of `expiry_date`) or Expired, worked out when read.
  `rate_type` follows `party_type` (Customer → Customer Sell, Carrier → Carrier Buy), read-only. `rate_sheet_number`
  from Document Numbers (RS-). A Customer sheet with no `shipper` is the company's general tariff, used when the
  customer has no sheet of its own. A Carrier sheet needs its `carrier`.
- **Rate Line Detail**: as PHASE_SPEC; `equipment_type` links Equipment Type and `mode` uses the Load Order's
  `load_type` values, so lines match loads. Per CWT and Per Hundredweight are the same unit: keep one, Per CWT.
  Values are checked as typed (board 233): Zip 5 digits, State a 2-letter code, Zone an existing Rate Zone; rate above
  0; `min_charge` only for Per Mile and Per CWT. **One line per lane, equipment and mode**: a duplicate is refused and
  names the line that has it.
- **Dates** (boards 239–240): Edit Dates previews the change and names the party's other sheets it overlaps; an
  overlap with an active sheet is refused, one with a Draft is allowed with a warning that the Draft can't be
  activated until fixed. Changing dates or lines never reprices quotes already sent or loads already priced.
- **Rate Zone**: a named set of states and/or 3-digit zip prefixes (board 68's "Zone Texas Triangle"). Lines with
  `Zone` origin or destination name one.
- **FSC Table** and **FSC Line Detail**: as PHASE_SPEC. One active table at a time: activating one turns the other off
  (in the service, previewed).
- **Diesel Price**: `price_date` (the week), `price` ($/gal), `source` (Entered, or later a provider). The latest price
  picks the FSC row.

**Rating service** (`services/rating.py`):
- `rate_lane(origin, destination, equipment_type, mode, weight=None, miles=None, shipper=None, carrier=None,
  on_date=None)`: finds the customer sheet (the shipper's, then the general tariff) and the carrier sheet in force on
  the date (a load's first pickup date), then the line: each end matches by its own type, a line must also match
  equipment and mode, and among matching lines the most specific wins (zip over state over zone, both ends counted;
  board 68's "zip, then state, then zone"). It returns for each side the sheet,
  the line, which levels matched or didn't, the linehaul (Flat; Per Mile × miles; Per CWT × weight / 100), the
  minimum charge applied, the fuel surcharge (percent of linehaul from the active FSC table and the latest diesel
  price) and the total. No match returns `matched: false` and no amounts; screens show it as $0 with "No matching
  line, price by hand" (boards' wording), and nothing is ever priced at 0 from it.
- Money with `flt(x, precision)` and the sheet's currency; a sheet in another currency than the quote or load is
  skipped with a reason.
- `fuel_now()`: the latest diesel price, its row and percent, and the counts on board 69.

**Tools** (`vecto/api/rate_sheet.py`, `vecto/api/fuel.py`): `rate_sheet.search`, `rate_sheet.get`, `rate_sheet.save`
(new sheet or header, dry run + idempotency key, RECORD_CHANGED on a stale `modified`), `rate_sheet.save_line` and
`rate_sheet.remove_line` (boards 233–236), `rate_sheet.set_dates` (239–240), `rate_sheet.activate`,
`rate_sheet.import_lines` (237–238), `rate_sheet.copy` (Copy to New Sheet, a Draft), `rate_sheet.test_lane` (board
68's Test a Lane; read), `rate_zone.search`/`rate_zone.save`, `fuel.get`, `fuel.save_table`, `fuel.set_price`.
- **Import Lines** (237–238): a CSV or XLSX file with the columns Origin Type, Origin, Destination Type, Destination,
  Equipment, Mode, Base Rate, Unit, Min Charge, matched by header. The dry run is the row-by-row result (New line,
  Updates line N old → new, Same as line N, or the error) with counts; error rows are skipped and can be downloaded
  with the error added. **Add and Update** keeps lines not in the file; **Replace All Lines** removes them and names
  them first. A row updates the line with the same lane, equipment and mode, never by position.
Catalog rows in `docs/MCP_AND_CHAT.md`.

**Screens (part 1b):** Sales → Rate Sheets list (67) with its empty, loading, error and no-access states (227–230);
New Rate Sheet and its preview (231–232); the rate sheet page with lines, Used (90 days), History and Test a Lane (68),
Add, Edit and Remove Line with previews (233–236), Import Lines (237–238), Edit Dates (239–240), a new sheet with no
lines and How Lanes Match (241), loading and Couldn't Load (242–243); Settings → Rating → Fuel Surcharge (69) with the
price history bars and Enter Price.

## Part 2: Quotes, backend
**DocTypes:**
- **Quote**: as PHASE_SPEC, with these changes: `origin`/`destination` required; `equipment_type` links Equipment
  Type; add `load_type`, `pickup_date`, `miles`, `weight_uom`, `currency`, `contact` (Link Contact, the email's To),
  `price_source` (Contract, Recent Loads, Entered), `rate_sheet_sell`/`rate_sheet_buy` (Links), `valid_until` (the
  spec's `expiry_date`), `status` (Link Quote Status), `lost_reason` (Small Text), `approval` (read-only: Pending,
  Approved, Rejected), `approved_by`, `approval_note`, `approved_sell`/`approved_buy` (the totals approved),
  `sent_on`, `won_on`, and **Quote Accessorial Detail** rows (accessorial, description, quantity, rate, carrier_rate,
  billable_to, totals).
- **Quote Status**: like Freight Bill Status (categories Draft, Sent, Won, Lost, Expired; one default per category).

**Rules** (`services/quote.py`):
- Totals: sell = linehaul + fuel + customer charges; buy = linehaul + fuel + carrier charges; margin and percent, band
  from `services/margin.py`.
- **Price sources** (board 63): Contract (from `rate_lane`), Your recent loads on this lane (same origin and
  destination facility, else state pair, same equipment, last 90 days: count and average linehaul each side), Entered.
  Picking one fills the rates; they stay editable. Carrier quote and Market rate are shown as not available (no email
  intake or market data yet).
- **This Lane, Last 90 Days** (board 63): quotes, percent won, average sell, buy and margin.
- **Send** (board 65): refused below the minimum unless approved for these exact totals. Preview shows To, Subject and
  body; commit sends through Frappe email with the PDF (print format "Quote"), records the Communication, moves the
  quote to the Sent category's default status and sets `sent_on`.
- **Request Approval** (board 64): below the minimum, sets `approval` Pending and notifies TMS Admins; Approve or
  Reject (reason required) by a TMS Admin. Any change to price after the request cancels it (board 64).
- **Mark Won** (Customer Accepted) from Sent; **Mark Lost** (reason) from Draft or Sent.
- **Create Load Order** (board 66): from Won only, once (the quote row is locked and `load_order` set in the same
  transaction; a second request is refused). The load gets shipper, both stops with the pickup date, equipment, mode,
  weight, commodity, linehaul and fuel both sides, and the quote's charges as planned approved charges.
- **Expiry**: a daily job moves Draft and Sent quotes past `valid_until` to the Expired category (board 63: "expires 16
  Dec if not sent").
- Plain saves in Desk or REST may change only what the screen may change in that state (allow-list, like Freight
  Bill and Tender); status, approval, sent and won fields, totals and `load_order` change only through the actions.

**Tools** (`vecto/api/quote.py`): `quote.search`, `quote.get`, `quote.price_sources`, `quote.save` (create or edit,
dry run, RECORD_CHANGED), `quote.send`, `quote.request_approval`, `quote.decide_approval`, `quote.mark_won`,
`quote.mark_lost`, `quote.create_load`. Writes take `dry_run` and `idempotency_key`. Catalog rows.

## Part 3: Quotes, screens (boards 62–66, 111)
Sales → Quotes list (62) on the list framework; the quote page (63) with Lane and Freight, Price Sources, Accessorials,
Pricing with the margin bar and Set Sell to Margin (12 / 15 / 18%), Valid Until, and This Lane; the below-minimum notice
with Set to Target (64); Send Quote preview (65); Create Load Order preview (66); Settings → Quote Statuses; dark mode
(111). Previews before every write, one idempotency key per confirm.

## Out of scope (do NOT build)
- Reading quote requests or carrier prices from email, and the "read by Vecto AI" source lines.
- Market rate data (shown as "Needs a market data provider (planned)").
- Automatic weekly diesel price reading (board 69's "read automatically"): the price is entered for now. Reading it
  from a provider needs a key and comes with Integrations.
- Mileage engines. Per-customer minimum margins. Quotes for several loads or LTL rating by class.
- Rating new loads automatically when created: the load gets a "Price from Rate Sheet" suggestion later (PHASE_SPEC's
  deliverable check), not in this brief.

## Acceptance criteria
- [ ] Rate lane: a zip line wins over a state line, a state line over a zone line; Per Mile without miles gives "needs
      miles"; a minimum charge raises a low linehaul; fuel is the active table's percent for the latest diesel price.
- [ ] One FSC table active; activating another turns the first off, shown in the preview.
- [ ] A quote below `margin_low_below` can't be sent without approval for its exact totals; a price change cancels a
      pending request.
- [ ] Send emails the preview with the PDF and moves the quote to Sent; without an outgoing email account it's refused.
- [ ] Create Load Order works once from Won; a second request (or two at the same moment) is refused.
- [ ] Draft and Sent quotes past Valid Until become Expired by the daily job.
- [ ] Roles: a Dispatcher can quote but not edit rate sheets; a Website User reads nothing.
- [ ] Every write previews with `dry_run` and replays with the same idempotency key.

## Tests to write
- `vecto/tests/test_rating.py`: matching order, units, minimum, fuel, currency skip, dates, general tariff,
  activation and overlaps, duplicate lines, import (add/update, replace, errors).
- `vecto/tests/test_quote.py`: totals, price sources, approval rules, send (mocked email), won/lost, create load once,
  expiry job, plain-save allow-list, permissions.
- `vecto/tests/test_mcp_contract.py`: each new tool's result keys, dry run and error shape.
- Frontend: the pricing panel's margin and Set Sell to Margin, list modules, previews.

## Notes for the implementer
- PHASE_SPEC Phase 3 changes from this brief (Quote fields, Rate Line units, Rate Zone, Diesel Price, Quote Status) are
  written into PHASE_SPEC in part 1 and part 2 (maintainer: "you update it").
- Margin percent bands compare amounts, as `services/margin.py` does; Set Sell to Margin solves the linehaul that gives
  the percent after fuel and charges, like `dispatch.suggest_offer`.
- Board 63's "Draft · not sent · expires 16 Dec" line and board 66's "Won 13 Dec 11:02 · no load order yet" come from
  the quote's fields.

## Open questions
- None at approval.
