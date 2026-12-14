# Task 0017: Tender and Dispatch in the SPA, with tender hardening
Issue: #TBD (closes #140, #141; part of #23, #28) · Branch: `feat/0017-tender-dispatch` · Phase: v0.1.0 ·
Modules: UI (`frontend/`), Vecto (`vecto.api.tender`, `vecto.api.load`)
Depends on: 0013 (Load Form, read-only Tender and Dispatch tab), ADR-0009. Canvas: board 23 Load Form · Tender and
Dispatch (`FormBody.dc.html`), 44 Dispatch Board · Tender Preview, 36 (preview pattern).

## Goal
From a load's Tender and Dispatch tab, a dispatcher picks a carrier from ranked options, tenders with a preview,
records the carrier's answer, and assigns the driver, vehicle and trailer. Every step goes through a Vecto tool
with a dry run, so agents follow the same rules. The tender gaps G2 and G4 are fixed on the way.

## In scope
- **Carrier Options** (board 23): carriers ranked for this load.
  - Columns: carrier, last offer for this lane, margin at that offer, status as compliance ("Active" / "Review" for
    Inactive / "Blocked" for Do Not Use; FMCSA data comes with #54), lane history ("N loads on this lane").
  - A Tender button per row; blocked carriers can't be tendered.
- **Tender preview** (board 44): Assigned Carrier, Total Buy, Margin and Status as now → after, then Confirm Tender
  or Cancel. Confirm creates the tender and moves the load to Tendering through the lifecycle.
- **Tenders table:** the existing table, plus per-row actions **Record Accept**, **Record Reject** (with a reason)
  and **Cancel Tender**, each through a preview.
- **Accept:** copies the carrier and the offered rate as Total Buy, and moves the load to Covered. A second accept
  on a covered load is refused, and so is an accept after expiry.
- **Dispatch** (board 23): Assigned Driver and Assigned Vehicle (filtered to the carrier), Driver Phone (read from
  the driver) and Trailer Number. Editable once a carrier is assigned and until the load is Delivered.
- **Hardening:**
  - **G2 (#140):** no `ignore_permissions` on accept; "Do Not Use" carriers refused (`CARRIER_BLOCKED`). When every
    tender has expired or been rejected, the load goes back to the Planning category through the lifecycle, not
    `db.set_value`.
  - **G4 (#141):** `assigned_carrier` changes only through the tender service; a guard refuses it on every other path
    (`CARRIER_FROM_TENDER`).

## Out of scope (do NOT build)
- The automatic waterfall, load-board posting, rate confirmation documents and email (#25, #29, #45).
- FMCSA compliance data and checks (#54–#58); market rates (#81).
- The Dispatch Board page (boards 43–44 as a page; #30).

## Design
- **DocType:** Load Order gains `trailer_number` (Data). Tender is unchanged.
- **Services**, `vecto/services/tendering.py` (new):
  - `carrier_options(load) -> [{carrier, carrier_title, status, compliance, last_offer, margin, lane_loads,
    blocked_reason}]`
  - `create_tender(load, carrier, offered_rate, expiry_hours=2, *, dry_run)`
  - `respond(tender, answer: "accept" | "reject", reason=None, *, dry_run)`
  - `cancel_tender(tender, *, dry_run)`
  - `expire_pending()`: the scheduler entry point.
- **Dispatch service**, `vecto/services/load_edit.py`:
  `assign_dispatch(load, driver=None, vehicle=None, trailer_number=None, *, modified=None, dry_run)`.
  - Errors: `NO_CARRIER`, `NOT_CARRIER_DRIVER`, `NOT_CARRIER_VEHICLE`, `DISPATCH_LOCKED` (Delivered and later),
    `LOAD_CHANGED`.
- **Tools:**
  - Read: `vecto.api.tender.carrier_options`.
  - Write, all `dry_run` + `idempotency_key`: `vecto.api.tender.create`, `vecto.api.tender.respond`,
    `vecto.api.tender.cancel`, `vecto.api.load.assign_dispatch`.
  - `vecto.api.v1.loads.tender_load` stays as a thin wrapper over `create_tender` for existing Desk users, and is
    marked deprecated.
- **Guard:** `guards.carrier_from_tender(doc)` with the code `CARRIER_FROM_TENDER`. It allows the tender service only,
  by a flag, the way `via_lifecycle` works.
- **UI:**
  - `LoadTenderTab.vue` gets the Carrier Options table, the preview dialog (the `ChangeStatusDialog` preview layout)
    and row menus.
  - Dispatch fields use `LinkValue` filtered by carrier.
  - Assign Carrier in the header keeps opening this tab.
- **Patches:** none before v0.1.0 (DECISION_LOG 2026-12-12).

## Acceptance criteria
- [ ] Tender → preview → Confirm makes one tender (a double click is safe) and moves the load to Tendering.
- [ ] Record Accept assigns the carrier and buy rate and moves the load to Covered. A second accept is refused with a
      reason, and so is an expired one.
- [ ] A "Do Not Use" carrier shows Blocked and can't be tendered, from the SPA or MCP.
- [ ] Setting `assigned_carrier` in Desk or REST is refused (`CARRIER_FROM_TENDER`).
- [ ] All tenders expired or rejected → the load is back in Planning, with a status log row (source System).
- [ ] Driver and vehicle accept only the carrier's own and are locked from Delivered on.

## Tests to write
- `vecto/tests/test_tendering.py`:
  - options ranking and blocked carriers;
  - create, accept, reject and cancel, each with a dry run;
  - a second accept refused; expiry back to Planning;
  - the guard on direct `assigned_carrier` writes;
  - permission denial; idempotent replay.
- `vecto/tests/test_load_update.py` (or a new file): `assign_dispatch` rules.
- MCP contract tests for the four new write tools and the read tool.
- Vitest: the options table, the preview → confirm call, row actions, dispatch fields filtered by carrier.

## Notes for the implementer
- Lane history: count of this carrier's loads with the same origin and destination; the last offer is its latest
  tender on that lane.
- Margin at offer = Total Sell − (offer + `fsc_buy` + carrier accessorials): what `compute_load_totals` gives once
  the offer becomes `buy_rate` on accept. Compute it with that function on a copy of the load, with the offer as
  `buy_rate`, so the preview, the options table and the load after acceptance always agree.
