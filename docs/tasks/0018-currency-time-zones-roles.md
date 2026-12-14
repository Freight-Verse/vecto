# Task 0018: Load currency, facility time zones and the missing roles
Issue: #143, #144, #139 (Known Gaps G6, G1) · Branches: `feat/0018a-load-currency`, `feat/0018b-facility-time-zones`,
`feat/0018c-roles` · Phase: v0.1.0 · Modules: Vecto (`load_order`, `tms_location`, roles), UI (`frontend/`)
Depends on: ADR-0009 (details editable until Dispatched), 0014 (stop windows), 0015 (Report, Kanban, Calendar).
Canvas: 11 Load Form (Totals, Stops), 12 Report View, 14 Calendar View, 30 and 33 (roles and layouts).

## Goal
Every load says which currency its money is in, every stop window shows in the facility's own time, and the roles
ARCHITECTURE names exist with narrow permissions. Three small PRs, in this order: a, b, c.

## Decisions (maintainer, 2026-12-14)
- **Currency source:** the shipper's linked ERPNext Customer `default_currency` when set, else the site default
  currency. Editable only while details are editable (ADR-0009).
- **Mixed currencies:** subtotals and totals are per currency ("$12,400 · €3,100"); nothing is converted.
- **Calendar clock:** events sit on the grid in the site time zone; each label shows the facility's local time with
  its abbreviation. The Load Form always shows and takes facility-local time.
- **Roles:** narrow defaults (below). Vecto Agent has no permissions of its own (ADR-0007).

## Part a — Load currency (#143, G6)
- **DocType:** `Load Order.currency` (Link Currency, required) near the rates; every Currency field on Load Order and
  its child tables uses `options: "currency"`.
- **Service:** `load_edit.default_currency(shipper)`; `create_load` sets it, `update_load` accepts `currency` while
  details are editable. Totals are unchanged (same currency, no conversion).
- **Tools:** `vecto.api.load.get` and `search` return `currency` per load; `summary` returns totals per currency
  (`groups[].by_currency` and `total.by_currency`, each `{currency, total_sell, total_buy, margin}`); `create` and
  `update` accept `currency`. Errors: `INVALID_CURRENCY`.
- **UI:** money on the Load Form, preview, list, Kanban, Report and Tender tab uses the load's currency; Report and
  Kanban totals show one amount per currency. The boot `currency` stays as the fallback only.
- **Patches:** none (no data patches before v0.1.0); dev sites set the field with `bench migrate` + the default.

## Part b — Facility time zones (#144)
- **DocType:** `TMS Location.time_zone` (Autocomplete of IANA names, default the site time zone).
- **Service:** `load_query.get_load` returns each stop's `time_zone` and the window in facility-local ISO time;
  `update_load` accepts stop windows in facility-local time and stores system time as Frappe does.
  `stop_events` returns `time_zone` per event.
- **UI:** Stops show "Mon 14 Dec, 08:00–10:00 CST" and the edit inputs take local time with the zone shown; Calendar
  events sit in site time with the local-time label.
- **Errors:** `INVALID_TIME_ZONE`.

## Part c — Roles (#139, G1)
Names follow PHASE_SPEC's mapping. Fixtures in `vecto/fixtures/role.json`; permissions in the DocType JSON.

| Role | Gets |
|---|---|
| Account Manager | Shipper: read, write, create. Load Order: read, write, create (no tendering: Tender read only). TMS Location: read, create. |
| Tracking Rep | Load Order, Trip, Tender, TMS Location: read. Write on check calls and stop events comes with those DocTypes. |
| Vecto Agent | No DocType permissions. Marks automation users; they act with the person's other roles (ADR-0007). |

Tender writes check `frappe.has_permission("Tender", "create")`, so Account Manager can't tender.

## Out of scope (do NOT build)
- Exchange rates and conversion; invoice currency (comes with #37, #38).
- Facility hours and appointment rules (board 82, #79).
- Portal roles (Carrier, Customer users); per-role layouts (board 33).

## Acceptance criteria
- [ ] A new load for a shipper whose Customer bills in EUR has currency EUR; otherwise the site currency.
- [ ] Changing currency after Dispatched is refused with `DETAILS_LOCKED`.
- [ ] Report with USD and EUR loads shows a total per currency and no converted sum.
- [ ] A Chicago stop entered as 08:00 shows "08:00 CST" on the form and sits at the right moment on a site-time
      calendar.
- [ ] Account Manager can create a load but `vecto.api.tender.create` is refused; Tracking Rep can read but not edit
      a load; a Vecto Agent-only user can read nothing.
- [ ] Every write keeps dry run and idempotency.

## Tests to write
- `vecto/tests/test_load_currency.py`: default from Customer and site, lock, summary per currency, tool contract.
- `vecto/tests/test_facility_time_zone.py`: round trip local → system → local across DST, invalid zone, stop_events.
- `vecto/tests/test_roles.py`: each role's allowed and refused actions.
- Frontend: money formatting per load currency, per-currency totals, local-time labels.

## Notes for the implementer
- `formatMoney(value, currency)` already takes the currency; pass the load's.
- Use `zoneinfo` for conversions; never hand-rolled offsets.
- Screenshots in USD (and one EUR load where per-currency totals are shown).
