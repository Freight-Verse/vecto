# Task 0019: Demo data — load and clear a tagged US broker data set
Issue: #74 (demo data part; the setup wizard and spreadsheet import stay open) · Branch: `feat/0019-demo-data` ·
Phase: v0.1.0 · Modules: Vecto (`services/demo.py`, new DocType Vecto Demo Record, TMS Settings), CLI
Depends on: 0016 (create_load), 0017 (tendering, dispatch), 0018 (currency, facility time zones, roles).

## Goal
One command or one button fills a site with a believable US brokerage — customers, facilities in four time zones,
carriers, loads in every status, tenders and trips — so preview users see every screen working. Clear removes
exactly what was loaded and nothing else.

## Decisions (maintainer, 2026-12-15)
- **Entry points:** `bench --site <site> vecto-demo load|clear` and "Load Demo Data" / "Clear Demo Data" buttons
  in TMS Settings (System Manager or TMS Admin). Both call the same service; the setup wizard (#74) will too.
- **Tagging:** a `Vecto Demo Record` log (reference DocType + name) per created record. No `is_demo` fields.
- **Dev site:** the prototype set (`DEMO-1040`–`DEMO-1048` and its masters) is replaced by the generated set;
  the `demo.dispatcher@example.com` user stays. The dev site runs on America/Chicago.

## In scope
- **DocType `Vecto Demo Record`:** `reference_doctype` (Link DocType), `reference_name` (Dynamic Link), `batch`
  (Data: one id per load run). UUIDv7 names, read-only, permissions System Manager and TMS Admin (read, delete).
- **Service `vecto/services/demo.py`:**
  - `load_demo(*, today=None) -> {ok, batch, counts: {doctype: n}, errors}`: refuses with `DEMO_EXISTS` when a
    batch is already loaded. Creates through the normal services (`create_load`, `update_load`, tendering,
    `assign_dispatch`, `load_lifecycle`) so the data obeys every rule; masters by insert. Every created record
    is logged. Runs in one transaction: any failure rolls everything back.
  - `clear_demo() -> {ok, deleted: {doctype: n}, kept: [{doctype, name, reason}]}`: deletes logged records in
    reverse creation order. A record that a non-demo record links to is kept and reported (`LINKED`), never
    force-deleted. Removes the log rows of what it deleted.
  - Permission: System Manager or TMS Admin, else `PermissionError`.
- **Data set (fictional, USD, dates relative to `today`):**
  - 6 customers (Shippers), 10 facilities in Chicago, Dallas, Atlanta, Denver, Phoenix, Los Angeles, Newark… with
    IANA zones (Central, Eastern, Mountain, Arizona, Pacific) and the matching city/state.
  - 5 carriers: 3 Active, 1 Inactive (Review), 1 Do Not Use (Blocked); equipment on each; 3 drivers with phones,
    3 vehicles.
  - Commodities and equipment types: reuse existing ones by name; create (and log) only missing ones.
  - About 30 loads from today−14 to today+14 days, spread over every status category, with sell rates, accessorials
    on a few, stop windows in local time with appointment statuses, tenders (pending, accepted, rejected, expired),
    dispatch on covered loads, and 2 trips.
  - Names and phone numbers are clearly fictional (555 numbers, `example.com` emails).
- **CLI:** `vecto/commands.py` registers `vecto-demo` (`load`, `clear`); prints the counts.
- **TMS Settings:** two buttons (Desk), each with a confirm dialog, calling whitelisted `vecto.api.demo.load` and
  `vecto.api.demo.clear`. These are admin actions, not agent tools: no `@vecto_tool`, not in the MCP catalog.

## Out of scope (do NOT build)
- Users and passwords (no demo users are created).
- Business-type or region variants (waits for the business-types ADR); non-US data.
- The setup wizard and spreadsheet import (#74 stays open for them).

## Acceptance criteria
- [ ] On an empty site, `vecto-demo load` creates the set; every screen (list, report, kanban, calendar, load form,
      tender tab) shows data in USD with facility-local times.
- [ ] A second `load` returns `DEMO_EXISTS` and creates nothing.
- [ ] `clear` removes exactly the logged records; a real load that uses a demo customer keeps that customer and
      reports it as `LINKED`.
- [ ] A Dispatcher (not TMS Admin) can't load or clear.
- [ ] A failure halfway leaves no partial data.

## Tests to write
- `vecto/tests/test_demo.py`: load counts and logging, every status category present, dates relative to a frozen
  `today`, `DEMO_EXISTS`, clear removes exactly, `LINKED` kept, permission denied, rollback on failure.

## Notes for the implementer
- Pass `today` in tests so dates are deterministic.
- Prefer the services over raw inserts for loads, tenders and dispatch: the demo must never show a state the app
  itself couldn't reach.
- After merge, replace the dev site's prototype set (see Decisions) and retake screenshots from the generated data.
