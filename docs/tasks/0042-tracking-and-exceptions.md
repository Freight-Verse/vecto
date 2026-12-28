# Task 0042: Tracking and Exceptions
Issue: F-025 (Tracking: check calls, ETA, exceptions) · Phase: v0.2 · Modules: Vecto Tracking (new: Load Event, Load Event Type,
Load Exception, Exception Type, Exception Reason), Vecto (TMS Settings, Load Order), `services/`, `api/`, `frontend/`
Depends on: 0013 (load page tabs), 0029/0031 (realtime updates), 0037 (Settings, document numbers), 0041 (email send
pattern).
Boards: `load-management` 24 (Tracking tab), `exceptions` 79, 80, 115.
Parts (each starts after the one before is merged):
- **Part 1: Tracking** (branch `feat/0042-tracking`): check calls, ETA and the load's Tracking tab (board 24, without
  the map), backend and screen.
- **Part 2: Exceptions, backend** (branch `feat/0042-exceptions-backend`).
- **Part 3: Exceptions, screens** (branch `feat/0042-exceptions-screens`): boards 79, 80, 115, and Settings →
  Exception Types and Exception Reasons.

## Goal
Dispatchers log check calls on a load and see its progress and ETA. Vecto opens an exception when a load is at risk,
from the data it has, and the Exceptions workbench lists them by time left to act, so someone owns each one, snoozes
it or resolves it with a reason that the On-Time report can use later.

## What exists today (facts)
- Load Order with stops (Load Stop Detail): `stop_type`, `location`, `window_start`, `window_end`,
  `scheduled_datetime`, `actual_datetime` (arrival), `actual_departure`, `appointment_status`. Facilities carry
  `free_time_minutes` (default in `services/facility.py`) and a time zone.
- Status changes go through `services/load_lifecycle.py` and write a Load Status Log row. Tenders record accept,
  reject and cancel.
- The load page shows Details, Tender and Dispatch and Billing; Tracking and Documents tabs are not built.
- No GPS, ELD, temperature or map provider exists. Vecto AI has no providers or chat yet.
- PHASE_SPEC Phase 6 has a first Load Event field list with `event_type` as a fixed Select.
- AGENTS.md §3a lists Vecto Tracking (check calls, events, ETA) as planned.

## Decisions (maintainer, 2026-12-28)
1. Tracking first, then the exceptions backend, then the exceptions screens. The map, Share Tracking Link and GPS or
   ELD feeds are out of scope.
2. Exceptions open **from a rules job and by hand**. A scheduled job every 5 minutes opens them from data Vecto has.
   Reefer temperature waits for a temperature feed.
3. **Exception Type** and **Exception Reason** are DocTypes, edited in Settings (ADR-0006):
   - Exception Type: name, color, severity, act-within minutes, active, and a fixed **rule** the job uses.
   - Exception Reason: name, active, and a fixed **category** for the On-Time report.
4. The **Vecto AI suggested steps** panel keeps a stable slot and shows nothing until Vecto AI exists. No made-up
   steps.

## Proposals (for approval with this brief)
- **Module:** a new **Vecto Tracking** module (`vecto_tracking/`), added with its first DocType (AGENTS.md §3a).
- **Load Event Type** is a DocType too (configurable vocabulary), with a fixed category: Check Call, Arrival,
  Departure, Delay, Note. Sources (Driver Call, Text Reply, Shipper, Carrier, ELD Ping) are a fixed Select of where the
  event came from, so a later feed can set it.
- **ETA** is typed on a check call (date and time, in the next stop's facility time zone). The load's ETA is the latest
  check call's ETA for the next open stop. No mileage or map calculation.
- **Check call cadence:** TMS Settings `check_call_every_hours` (default 2) while a load is In Transit. "Next due" is
  the last check call plus that interval.
- **Rules** (Exception Type `rule`), each opens at most one open exception per load and rule, enforced by a unique
  key (rules 10):
  - `late_pickup`: a pickup stop's window end has passed with no arrival.
  - `late_delivery`: the load's ETA is after the delivery stop's window end.
  - `missed_appointment`: a stop's window end has passed with no arrival, and the stop has an appointment.
  - `check_call_overdue`: In Transit and no check call within the cadence.
  - `carrier_fell_off`: an accepted tender was cancelled while the load is not yet delivered.
  - `detention`: arrived, not departed, past the facility's free time.
  - `pod_missing`: delivered and no POD received after TMS Settings `pod_due_hours` (default 24).
  - `manual`: opened by hand only.
  A rule closes its exception by itself when its cause is gone (an arrival is recorded, a new tender is accepted), with
  the fixed reason "Cleared".
- **Exception fields:** load, type, severity (from the type), title, detail, opened at, act by (opened at + the type's
  act-within), owner (User), snoozed until, status (Open, Snoozed, Resolved: a fixed lifecycle, labels translatable),
  resolved at, resolved by, reason, note.
- **Snooze** keeps it open and counted (board 79); it comes back when the time passes. **Resolve** needs a reason and
  writes the note to the load's timeline as a Load Event.
- **Email the customer** on resolve is optional and separate (board 80): it sends through the outgoing email account,
  as quote Send does, and is logged on the load. Without an account the option is off with a hint.
- **Who:** Dispatcher, Account Manager, Tracking Rep and TMS Admin log check calls and work exceptions; TMS Admin edits types and
  reasons; others read.
- **Exception numbers:** X-0001, set in Settings → Number Formats (ADR-0008).
- **Spec updates:** PHASE_SPEC Phase 6 (Load Event, Load Exception) is updated in parts 1 and 2, with the event type as
  a Link, not a Select.

## Part 1: Tracking (board 24)
- Load Event, Load Event Type with their Settings rows; `services/tracking.py`; tools `vecto.api.tracking.events`
  (R), `log_check_call` (W, dry run), `progress` (R: stops with planned and actual times, ETA, next due).
- The load page's **Tracking** tab: Progress (stops with times and the ETA pill), Check Calls (table, Log Check Call
  dialog with preview), Next due. No map: the Live Location panel is left out.
- A check call with an arrival or departure at a stop can record the stop's actual time through the existing stop
  rules.

## Part 2: Exceptions, backend
- Load Exception, Exception Type, Exception Reason; default types and reasons on install.
- `services/exceptions.py`: the rules job (every 5 minutes, idempotent, one transaction per load), open by hand,
  assign (to me or a user), snooze, resolve, the optional customer email, the plain-save allow-list (rules 10).
- Tools: `vecto.api.exception.search` (R: filters by type, owner, status; sorted by act by), `get` (R), `open`,
  `assign`, `snooze`, `resolve` (W, dry run); `vecto.api.exception_type.*` and `exception_reason.*` (search, save).
- Realtime: an opened, changed or resolved exception updates the workbench.

## Part 3: Exceptions, screens (boards 79, 80, 115)
- **Exceptions** in the sidebar (Operations): the left list of types with counts, Everyone / Assigned to Me /
  Unassigned, the list sorted by time left to act, the side panel (facts, the empty AI slot, timeline, Assign to Me,
  Snooze 1 h, Open Load, Resolve with reason and the optional email).
- Settings → Exception Types and Exception Reasons.

## Out of scope (do NOT build)
- The map, live location, Share Tracking Link, GPS Log, ELD, telematics webhooks, temperature feeds.
- Vecto AI suggestions.
- Customer notifications on pickup and delivery events (Phase 6 `send_notifications`).
- The On-Time report (Reports brief).
- Documents tab and POD upload (only `pod_received` is read).

## Acceptance criteria
- A check call logged on an In Transit load shows on the Tracking tab with its source, location and note, and moves
  "next due" and the ETA.
- The rules job opens one exception per load and rule, never two, and closes it when the cause is gone.
- The workbench lists open exceptions by act-by time; Assign to Me, Snooze and Resolve each preview, then confirm.
- Resolve needs a reason; its note shows on the load's timeline; the customer email is sent only when chosen.
- Types and reasons are renamed in Settings without code changes; rules use the fixed rule and category.
- Every write supports `dry_run` and an `idempotency_key`; every read checks permission.

## Tests to write
- Service tests for each rule (opens, doesn't repeat, closes), each action, permissions (Website User, read-only role),
  time zones (a window in the facility's zone), ties in act-by order.
- Contract tests for every new tool.
- Frontend tests for the workbench filters, stale responses and live refresh during a resolve.

## Notes for the implementer
- Follow the Freight Bill pattern for the allow-list and the quote Send pattern for email.
- Time: compare in the system time zone; show windows in the facility's time zone.
- Keep the job cheap: one query for candidate loads per rule, no N+1.

## Open questions
- None at approval (maintainer approved the proposals, 2026-12-28).
