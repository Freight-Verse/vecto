# Task 0035: Facilities
Issue: — · Branch: `feat/0035-facilities` · Phase: v0.2 · Modules: Vecto Facility (`vecto/vecto_facility/`, new), Vecto (Load Stop Detail, TMS Settings), `services/`, `api/`, UI (`frontend/`)
Depends on: 0018 (facility time zones), 0021 (Customers list and form), 0023 (Spaces), 0032 (Record Actual Time).
Canvas: boards 81 (Facilities list) and 82 (Facility · Hours and Appointment Rules), `FacilityBody`.
Parts: one PR: DocType changes, service and tools, the list and the form.

## Goal
Dispatchers keep each pickup and delivery place in one record: where it is, when it receives and ships, how to book
it, what drivers need to know and who to call. The list shows how long trucks wait there.

## What exists today (facts)
- **TMS Location** (`vecto/vecto/doctype/tms_location`): `location_name` (required), `location_type` (Terminal,
  Warehouse, Port, Customer, Residential), `address_line_1`, `city`, `state`, `zip_code`, `time_zone` (IANA, brief
  0018), `latitude`, `longitude`, `contact_name`, `phone`, `operating_hours` (free text), `notes`. Dispatcher and
  TMS Admin write; the other Vecto roles read.
- **Load Stop Detail** has `location`, `stop_type` (Pickup, Delivery, Stop), `scheduled_datetime`, `window_start`,
  `window_end` and one `actual_datetime`, set by Record Actual Time (brief 0032) and used for on-time figures on
  customers and carriers.
- No Facilities screen in the app: locations are edited in Desk or picked in the load's stops.
- `record_edit` (briefs 0021, 0022) creates and edits a master with child tables, with a preview and the full-list
  rule for rows.

## Decisions
Answered on 2026-12-23.
1. **Hours.** One weekly schedule: per day, receiving from–to and shipping from–to, in the facility's time zone. A
   "to" earlier than "from" runs past midnight; a day with no row is closed. No dated versions: a change applies to
   stops scheduled after it, and booked stops keep their times. (Board 82 shows Effective From; left out.)
2. **Contacts.** A child table, TMS Location Contact Detail (name, role, phone, email), like customers. The single
   `contact_name` and `phone` fields move into it by patch and are removed. ERPNext Contact for every master is a
   later decision.
3. **Wait time.** Stops get an actual departure: `actual_datetime` is labelled Actual Arrival and a new
   `actual_departure` field is added. Record Actual Time asks for arrival and, optionally, departure. Wait = departure
   − arrival.
4. **Map.** MapLibre GL JS (BSD-3) with OpenFreeMap tiles (OpenStreetMap data, no key) by default. TMS Settings
   holds a Map Style URL and an optional Map API Key, so a company can use its own tile server or another provider.
   The map lives in one Vecto component so the library can be swapped.
5. **Pin by hand.** On the form the pin is placed by clicking the map or dragging it; coordinates can be typed. No
   geocoding in this brief; a provider setting (Nominatim first) can come later.
6. **Closed days warn.** Saving a load whose stop window falls on a closed day, outside the facility's hours or on
   a holiday of its Holiday List returns a warning in the preview; nothing is blocked.

## In scope
- **TMS Location fields:** `shipper` (Link Shipper, label Customer), `holiday_list` (Link Holiday List), `hours`
  (Table TMS Location Hours Detail), `pickup_appointments` and `delivery_appointments` (Select: Required, First
  Come, First Served), `booking_method` (How to Book), `booking_notice_hours` (Book At Least, hours),
  `free_time_minutes` (Free Time, default 120), `late_after_minutes` (Late Arrival: rescheduled after),
  `dock_notes` (Dock Notes for Drivers), `contacts` (Table TMS Location Contact Detail). `operating_hours`,
  `contact_name` and `phone` are removed after the patch moves them.
- **Child tables:** TMS Location Hours Detail (`day`, `receiving_from`, `receiving_to`, `shipping_from`,
  `shipping_to`; one row per day; from and to set together) and TMS Location Contact Detail.
- **Service** `vecto/services/facility.py`: `search_facilities`, `get_facility`, `create_facility`,
  `update_facility` (through `record_edit`), `validate_location` (the DocType's validate), `stop_warnings`.
- **Figures** (loads the user may read, stops scheduled in the last 90 days up to today): stops, average wait,
  share over free time, on-time arrivals (arrival by window end).
- **Tools:** `vecto.api.facility.search`, `get`, `create`, `update`; `record_stop_time` takes `departure`.
- **Load writes:** `update_load` and `create_load` return `warnings` with FACILITY_CLOSED, OUTSIDE_HOURS and
  FACILITY_HOLIDAY for stop windows.
- **UI:** Facilities in the sidebar after Carriers; the list (board 81) with search, Customer and Type filters,
  group by Customer or Type, sort, column settings, preview and New Facility; the Facility Form (board 82):
  Location, Hours (week grid, Edit Hours with a preview), Appointment Rules, Dock Notes, and the rail with the map,
  Last 90 Days Here and Contacts. Record Actual Time gains Actual Departure. The load's save preview shows the
  stop warnings.
- **TMS Settings:** Map Style URL and Map API Key (Password).

## Out of scope (do NOT build)
- Dated hours versions, geocoding, detention charges (board 82's "Detention paid" waits for accessorials), the
  "Active" badge (facilities have no status), dock notes on the rate confirmation (waits for the rate confirmation
  PDF), driver app delivery.

## Design
- Facility time zone: hours and the stop warnings use `time_zones.location_zones`.
- Figures: one `get_list` on Load Order for readable loads, then one `get_all` on their stops; no per-row queries.
- Map settings reach the SPA in the boot; `{key}` in the style URL is replaced by the key.
- Patch `vecto/patches/v0_2/facility_contacts_and_hours.py`: each location's `contact_name` / `phone` becomes a
  contact row; a non-empty `operating_hours` is appended to `notes` ("Operating hours: …") for someone to turn into
  rows.

## Acceptance criteria
- [ ] A Dispatcher creates and edits a facility with hours and contacts, with a preview first; a Carrier Manager can
      read but not edit.
- [ ] Two hours rows for one day, or a from without a to, are refused with a clear message.
- [ ] A stop window on a closed day, outside hours or on a holiday returns a warning; the load still saves.
- [ ] Recording arrival and departure on a stop gives the facility's average wait and over-free-time share.
- [ ] The map shows the pin from the coordinates; clicking or dragging moves it; another Map Style URL changes the map.
- [ ] Existing sites keep their contact names and phones after migrate.

## Tests to write
- `vecto/tests/test_facility.py`: search, filters, sort, figures, get, create and update with rows, hours validation,
  stop warnings, permissions, the patch.
- `test_load_missing` / `test_load_edit`: departure recorded and validated.
- Tool contract tests for the four facility tools and the changed `record_stop_time`.
- Frontend: hours grid and text, wait formatting, columns and search args.
