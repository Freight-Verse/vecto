# Task 0036: Dispatch Board
Issue: #30 (load board view), #241 (Dispatch fix) · Branch: `feat/0036-dispatch-board` · Phase: v0.2 · Modules: Vecto Dispatch (`vecto/vecto_dispatch/`, new), `services/`, `api/`, UI (`frontend/`)
Depends on: 0017 (Tender and Dispatch), 0022 (carrier compliance), 0032 (What's Missing), 0033 (margin bands), 0035 (facilities).
Canvas: boards 43 (Dispatch Board), 44 (Tender preview), 110 (dark), 118 (empty day), 119 (loading), `DispatchBody`;
boards 200 and 201 for #241.
Parts: one PR: the module and its DocType, service and tools, the board.

## Goal
One screen for a dispatcher's day: which loads still need a carrier, what picks up when and in what state, and which
trucks are free to take them. Tendering a load from the board shows the same preview as the load page.

## What exists today (facts)
- **Load Order** has `pickup_date`, `dispatcher`, `assigned_carrier`, `total_sell`, `currency`, `equipment_type`,
  stops with facility-local windows (brief 0018); statuses have fixed categories (ADR-0006).
- **Tenders** (brief 0017): `tendering.create_tender` (dry run, compliance gate, override reason for a carrier in
  review), `cancel_tender`, `respond` (accept or reject); `carrier_options(load)` ranks carriers by compliance,
  equipment and loads on the lane, with the last offer and its margin band.
- **What's Missing** (brief 0032): `load_missing.missing_many(loads)` gives each load's items with a severity
  (danger, warning) and a fix.
- **Margin bands** (brief 0033): `margin.limits()` gives the Low and Good percent limits from TMS Settings.
- **Trip** (Trip Sheet Detail rows, Planned / In Progress / Completed), **TMS Driver** and **TMS Vehicle** exist in the
  Vecto module; a driver or vehicle with no `carrier` belongs to the company.
- A read-only Desk page `dispatch` (F-009) lists loads by status. The SPA has no dispatch screen.
- On a Covered load, What's Missing's "not dispatched" fix opens the Tender and Dispatch tab, where saving can't clear
  the item (#241).

## Decisions
Answered on 2026-12-23.
1. **Truck posts by hand.** A new DocType, **Carrier Capacity**, the first of the Vecto Dispatch module: a carrier's
   free truck (carrier, empty in city and state, equipment, free from, trucks, notes). Dispatchers add posts from the
   board; each open post is matched to the day's loads that need a carrier. Portal, email and API posting stay in #80.
2. **Own Fleet** lists the company's drivers (no carrier) with their vehicle and the day's Trip: Available or On Trip.
   Plan Trip creates a Planned Trip for a chosen load, preview first. No hours of service, location or shop status.
3. **Problems from What's Missing.** A load with a danger item is a Problem on the timeline; the header counts
   Problems instead of Missed Check Calls. Check calls come with Tracking.
4. **Target buy from the Good margin band.** Target = sell × (1 − Good %). Tender offers the carrier's last rate on
   the lane, or the target when there is none; the preview shows the margin.
5. **#241** (decided 23 Dec): the "not dispatched" fix opens Change Status with Dispatched chosen, at its preview.

## In scope
- **Module** Vecto Dispatch (`vecto/vecto_dispatch/`) with **Carrier Capacity**; Trip, Trip Sheet Detail and the Desk
  page `dispatch` move into it (AGENTS §3a: trips belong to Dispatch).
- **Carrier Capacity** fields: `carrier` (Link Carrier, required), `equipment_type` (Link Equipment Type),
  `empty_city`, `empty_state` (required), `free_from` (Datetime, required), `trucks` (Int, default 1), `notes`,
  `closed` (Check). UUIDv7 names, `track_changes`. Dispatcher, Carrier Manager and TMS Admin write; Tracking Rep reads.
- **Service** `vecto/services/dispatch.py`:
  - `board(day, mine)`: KPIs (pickups, needs a carrier, not dispatched, problems); Needs a Carrier (loads picking up
    that day with no accepted carrier, pending tenders included; soonest pickup first) with sell, target, the best
    carrier and a pending tender if any; the timeline (pickups by local hour, each with a state: No Carrier, Tender
    Pending, Covered, Dispatched or later, Problem).
  - `fleet(day)`: own drivers with vehicle and the day's trip.
  - Capacity: `search_capacity(day)` with the compliance state and the loads each post fits (same city and state as
    the load's origin, same equipment, free by the pickup window start) or is near (same state);
    `create_capacity`, `close_capacity`.
  - `plan_trip(load, driver, vehicle)` creates a Planned Trip, dry run first.
  - `tendering.carrier_options_many(loads)` gives `carrier_options` for many loads in a fixed number of queries.
- **Tools:** `vecto.api.dispatch.board`, `fleet`, `plan_trip`; `vecto.api.capacity.search`, `create`, `close`.
  Writes take `dry_run` and `idempotency_key`.
- **UI** (boards 43, 44, 110, 118, 119): Dispatch Board in the sidebar after Loads; day tabs (today and the next five
  days), All Loads / My Loads, KPI chips; Needs a Carrier with Find Carriers (opens the load's Tender and Dispatch tab),
  Tender with the inline preview, and Withdraw / Mark Accepted on a pending tender; Pickups by Time with coloured
  cards that open the load; the side panel with Carriers (posts, Offer, Add Post, Close) and Own Fleet (Plan Trip).
  Loading and empty states; refreshes on load and tender changes.
- **#241:** the fix opens Change Status with Dispatched chosen.

## Out of scope
- Truck posts from the carrier portal, email or API; carrier quotes on posts; preferred lanes (#80).
- Check calls, ETAs and missed check calls (Tracking).
- Driver location, hours of service, shop status; drag and drop.
- Find Carriers in Vecto AI (the board says it opens there): it opens the load's Tender and Dispatch tab until the chat
  exists.

## Open questions
- A load moved by an own-fleet Trip has no carrier, so What's Missing and the board still count it as needing one.
  Should company trucks count as covering a load (an "own fleet" carrier, or a rule on drivers)? Until decided, Plan
  Trip only creates the Trip.

## Acceptance
- The board shows the day's loads by state, with counts that match the lists, for All Loads and My Loads.
- Tender from the board previews the carrier, rate, margin and compliance, then sends the tender once per key; a
  carrier in review needs a reason from a Carrier Manager or TMS Admin, as on the load page.
- A post lists the loads it fits; Offer opens the tender preview for that load and carrier.
- Own Fleet lists company drivers; Plan Trip previews then creates a Planned Trip once.
- The "not dispatched" fix opens Change Status at Dispatched.

## Tests
- `vecto/tests/test_dispatch.py`: board contents and counts per state and scope, target, best carrier, problems;
  capacity match (fits, near, blocked carrier, closed post); fleet; plan trip preview and commit once; permissions.
- `test_mcp_contract.py`: dispatch and capacity tools; `test_ui_registry.py`, `test_modules.py`.
- Frontend: `modules/dispatch.test.ts` (states, colours, KPIs), component tests for the board parts.
