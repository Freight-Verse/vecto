# Task 0014: Load data the canvas screens need
Issue: #TBD · Branch: `feat/0014-load-data` · Phase: M0 follow-up · Module: Vecto
Depends on: nothing. Needed by: 0012 (list columns), 0013 (form fields and stops), 0015 (calendar, kanban).

## Goal
Load Order and its stops store the facts the canvas load screens show (boards 01, 11, 13, 14): equipment, miles,
weight with its unit, and stop appointment windows with an appointment status.

## In scope
- **Load Order** (fields per PHASE_SPEC conventions, Title Case labels):
  - `equipment_type` Link → the equipment type master Carrier already uses (Carrier Equipment Type Detail's
    options; create a small master if it is a Select today).
  - `miles` Float (loaded miles, entered or calculated later), `weight_uom` Link → UOM (default from TMS
    Settings, "LB"), keeping `weight` as the value (AGENTS §4: value + UOM).
- **Load Stop Detail:**
  - `window_start`, `window_end` Datetime (the appointment window; `scheduled_datetime` stays as the planned time
    and is filled from `window_start` when empty).
  - `appointment_status` Link → **Appointment Status** (new configurable master, ADR-0006: names users can
    rename, with a fixed `category`: Not Needed, Needed, Requested, Confirmed). Defaults seeded on install and
    migrate.
- `vecto.api.load.search` / `get` return the new fields; the tool catalog is updated.
- No data patches: no site runs Vecto in production yet (DECISION_LOG 2026-12-12; AGENTS §4 before v0.1.0).

## Out of scope (do NOT build)
- Mileage calculation from a routing service; appointment requests to facilities (email) and facility hours.
- UI changes (0012, 0013, 0015 use the fields).

## Acceptance criteria
- [ ] New fields exist with Title Case labels, permissions as the parent DocType, `track_changes` kept.
- [ ] `window_end` before `window_start` is refused; a stop without a window keeps working.
- [ ] Appointment Status ships four defaults with categories; renaming one doesn't break rules that use categories.
- [ ] Search and get return the new fields; contract tests pass.

## Tests to write
- `vecto/tests/test_load_data.py`: field presence, UOM default, window validation, appointment status seeding
  and category rules; tool output.

## Open questions (Anupam)
- Equipment type: reuse Carrier's equipment list as a master (assumed), or a separate list for loads?
- Weight unit default: LB for the US-first preview, configurable in TMS Settings?
