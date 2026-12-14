# ADR-0009: Load Order isn't submittable; the status category decides what can change
Status: **Accepted** (2026-12-14) · Proposed: 2026-12-14 · Decider: Anupam

**Context.**
- Load Order was a submittable DocType (PHASE_SPEC). Frappe's submit freezes a document: after submit only
  `allow_on_submit` fields change, and anything else needs Cancel and Amend, which creates a new record
  with a new ID.
- A load keeps changing after it's booked: appointment windows move, weight is corrected, a stop is added,
  the PO number arrives late. Freezing it means flagging most fields `allow_on_submit` (which removes the
  point of submitting) or amending, which breaks the links from tenders, trips, check calls and EDI
  messages that point at the old ID.
- docstatus (Draft, Submitted, Cancelled) duplicated the status lifecycle (ADR-0006): a submitted load
  could still be in a Draft-category status, and "cancelled" existed both as docstatus 2 and as the
  Cancelled category.
- The protections submit gave already exist without it: `track_changes` records every edit, the status
  log is append-only, the load number is fixed and money locks in Billing and Closed (ADR-0007 §6 guards).
- The documents that must be frozen are the financial ones: ERPNext Sales and Purchase Invoices (and later
  Freight Invoice, Carrier Settlement), which stay submittable.
- Nobody runs Vecto in production yet, so the change needs no data patch (DECISION_LOG 2026-12-12).

**Decision.**
1. **Load Order is a regular DocType** (`is_submittable: 0`, no `amended_from`). Its state is its Load
   Status and that status's fixed category (ADR-0006); there is no docstatus state machine beside it.
2. **Details and stops are editable while the category is Draft, Planning, Tendering or Covered.** From
   Dispatched on they are locked on every path (Desk, REST, MCP, chat) by a guard; changes after that come
   from specific actions (check calls, a status change), not from editing the load. Money keeps its own
   lock (Billing, Closed).
3. **Leaving Draft needs a complete load:** the lifecycle refuses to move a load out of the Draft
   category without at least one stop (`STOPS_REQUIRED`); Shipper, Origin and Destination are already
   mandatory fields. This replaces the old `before_submit` checks.
4. **Tendering doesn't wait for submit:** `tender_load` relies on the lifecycle's category rules.
5. **Cancelling is a status change** to a Cancelled-category status (with a reason), never docstatus 2.

**Consequences.**
+ One state machine: the status category answers "what can happen to this load now".
+ Loads are corrected in place, keeping their ID, number and every link to them; Version history shows
  each change.
+ The editable window is one place (`services/guards.py`) and can later become configurable per company.
− No Frappe "Submitted" freeze to lean on: every lock is our guard, so each new field must be classified
  (editable detail, money, or lifecycle-owned).
− Desk's Submit, Cancel and Amend buttons disappear from Load Order; users change the status instead.
− Existing dev sites with submitted loads must be reset or have their Load Order docstatus set to 0.
