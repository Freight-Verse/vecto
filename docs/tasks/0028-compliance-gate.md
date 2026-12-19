# Task 0028: compliance gate for tender, accept and dispatch
Issue: #58 (closes #22; part of epic #54) · Branch: `feat/0028-compliance-gate` · Phase: v0.2 ·
Modules: Vecto (`services/`, `vecto.api.tender`, `vecto.api.load`), Vecto Carrier (Compliance Region), UI (`frontend/`)
Depends on: 0027 (FMCSA check), 0022 (carriers and manual compliance), 0017 (tendering), ADR-0005 (regional
compliance) §4, [`CARRIER_COMPLIANCE.md`](../integrations/CARRIER_COMPLIANCE.md) "Tender and dispatch gate",
ADR-0003 (preview and idempotency), ADR-0006 (status categories).
Canvas: no board covers the gate yet; the UI reuses the tender dialog's compliance message and the status change
dialog (see UI).

## Goal
A load is never tendered to, accepted by or dispatched with a carrier that isn't compliant for that load, judged on
an FMCSA check that is recent enough. When the check is out of date, Vecto checks again before deciding, so a
dispatcher doesn't have to remember to click Check FMCSA first.

## What exists today (facts)
- `services/tendering.py` refuses a **Blocked** carrier (`CARRIER_BLOCKED`) and asks for an override reason from a
  Carrier Manager or TMS Admin for a **Review** carrier (`COMPLIANCE_REVIEW`, `OVERRIDE_NOT_PERMITTED`). This runs on
  create tender, on accept (#207) and in the Tender controller (`check_compliance`), for every way a tender is saved.
- The state comes from `carrier.compliance_map()`: manual fields (0022) plus the last FMCSA answer stored on the
  carrier (0027). **How old that answer is plays no part.** A carrier checked a year ago, or never, passes.
- **Moving a load to Dispatched** (`load_lifecycle.transition`) and assigning a driver (`load_edit.assign_dispatch`)
  don't look at compliance at all.
- `TMS Location` has `state` but **no country**. Only the US Compliance Region exists, and it is off until a key is
  entered.
- A check calls FMCSA synchronously: up to two calls of `timeout_seconds` (10 s by default) each.

## Decisions (maintainer: please answer; each has a proposal)
1. **Out-of-date check at tender and accept.** When the US region is enabled and the carrier's last Found check is
   older than `freshness_hours` (or there is none):
   - **Proposal:** check inline and decide on the fresh answer, keeping preview then confirm (ADR-0003). The dry
     run of create tender asks FMCSA through `check_carrier(dry_run=True)`: nothing is written, and the answer is
     kept in the preview cache 0027 already has (10 minutes). Its preview shows "Checked FMCSA just now" and the
     carrier changes the check would make. The commit runs `check_carrier(dry_run=False)` first, which reuses the
     cached answer, stores the snapshot and updates the carrier, then tenders. A cancelled preview leaves nothing
     behind.
   - Alternatives: refuse with "run Check FMCSA first"; or warn only.
2. **FMCSA unavailable during the gate** (timeout, 5xx, bad key), or the carrier has no USDOT or MC:
   - **Proposal:** treat it as **Review** with the reason "FMCSA couldn't be checked: …", so a Carrier Manager or
     TMS Admin can still tender with an override reason. Freight keeps moving when FMCSA is down.
   - Alternative: refuse until FMCSA answers.
3. **Region off or no key:** **Proposal:** no freshness gate, today's rules only (nothing can be checked).
4. **What "dispatch" means.** **Proposal:** the move into the **Dispatched** category (any status in it) runs the
   same gate for the load's assigned carrier, with the same override (the reason goes in the status log). Assigning
   a driver or vehicle doesn't. Moves into later categories don't re-check.
5. **Regions from the load's stops** (ADR-0005 §4, #58's first bullet). Locations have no country yet.
   - **Proposal:** keep it for the first non-US region (#44). Until then, every load uses the US region when it is
     enabled; the gate gets the load's regions from one function, `regions_for_load(load)`, that returns
     `["US"]` today, so adding the stop lookup later changes nothing else. Write it down as a DECISION_LOG row.
   - Alternative: now add `country` to TMS Location (default from the Company) and a `country` to Compliance
     Region, plus a patch.
6. **Error code.** #22 asks for `CARRIER_NOT_COMPLIANT`. The SPA, tests and MCP clients already use
   `CARRIER_BLOCKED` and `COMPLIANCE_REVIEW`.
   - **Proposal:** keep both codes (no breaking change to tool output) and add `CARRIER_NOT_COMPLIANT` only as
     the documented family name in `MCP_AND_CHAT.md`; every refusal carries `reasons` (the failing rules) as the
     hint, as `COMPLIANCE_REVIEW` does today.
   - Alternative: rename both to `CARRIER_NOT_COMPLIANT` with a `level` (`review`, `blocked`).
7. **Override of Blocked.** #58 says "admin override per load with reason". Today only Review can be overridden;
   Blocked (Do Not Use, or FMCSA out of service with the region set to Blocked) can't.
   - **Proposal:** keep it that way. A per-load override of Review already exists (the tender's
     `compliance_override_reason`, audited in the tender's history); a TMS Admin who wants to use a Blocked carrier
     changes the region setting or the carrier, which is logged.
   - Alternative: TMS Admin may override Blocked per load with a reason.

## Design (as proposed above)
- **`services/compliance_gate.py`** (new): `gate(carrier, load, *, action, override_reason=None, dry_run=True)`
  returns `{state, reasons, checked: {at, reused, ran_now}, errors}`.
  - `action` is `tender`, `accept` or `dispatch`; messages name the action.
  - It calls `compliance_check.check_carrier` when the last check is out of date (decision 1), turns adapter errors
    into a Review reason `REGISTRY_UNCHECKED` (decision 2), then applies 0022's rules through
    `tendering._compliance_errors`, moved here unchanged.
  - Permission: the gate runs inside actions the user is already allowed to do. The inline check is a registry fact
    like 0027's (Dispatchers may run checks), so it uses `check_carrier`'s rules; if the user may not run checks,
    the gate refuses with "Ask a Dispatcher, Carrier Manager or TMS Admin to check FMCSA" instead of skipping.
  - `regions_for_load(load) -> list[str]` (decision 5).
- **`services/tendering.py`:** `create_tender`, `respond` (accept) and `check_compliance` call the gate. The
  controller path (Desk, generic REST) can't make network calls on every save, so it applies the rules to the stored
  state only, without an inline check; note this in the docstring.
- **`services/load_lifecycle.py`:** `transition` into the Dispatched category calls the gate for
  `assigned_carrier`; `override_reason` goes in the Load Status Log. `allowed_transitions` doesn't call FMCSA.
- **Tools:** `vecto.api.tender.create`, `vecto.api.tender.respond` and `vecto.api.load.transition` keep their
  inputs; `transition` gains `override_reason`. Output adds `compliance_check: {at, reused, ran_now}` when the
  gate ran a check. Error codes per decision 6, plus `REGISTRY_UNCHECKED` as a reason code. Catalog rows updated.
- **UI** (part of this PR if it stays under the size cap; else part 2):
  - The tender dialog and the status change dialog show the gate's refusal and reasons as the tender dialog does
    today, the override reason field when allowed, and "Checked FMCSA just now" when the gate ran a check.
  - No new screen. Stable IDs: `vecto.load.status.compliance` for the status dialog's block.
- **No schema change** under the proposals (decision 5's alternative would add two fields and a patch).

## Out of scope (do NOT build)
- Daily re-checks and change alerts (#59), policies as data (#55), insurance data (#57), new regions (#44).
- Re-checking on moves after Dispatched, or on driver or vehicle assignment.
- A compliance screen in the SPA for regions (board 100).

## Acceptance criteria
- [ ] Region on, last check older than the window: tender's dry run asks FMCSA once, writes nothing, and previews on
      the answer; cancelling leaves no snapshot; the commit makes no second call and the check appears in the
      carrier's history.
- [ ] Region on, check fresh: no call to FMCSA.
- [ ] FMCSA out of service (region set to Review): tender refused with `COMPLIANCE_REVIEW` and the reason; a Carrier
      Manager tenders with an override reason; a Dispatcher can't.
- [ ] FMCSA unavailable: Review with `REGISTRY_UNCHECKED`; override works as above.
- [ ] Region off: today's behaviour, no call.
- [ ] Accept and the move into Dispatched apply the same gate; the move's override reason is in the status log.
- [ ] Replays with the same idempotency key make no FMCSA call (ADR-0003).
- [ ] Desk and generic REST tender saves still refuse Blocked and unexplained Review (no network call).

## Tests to write
- `vecto/tests/test_compliance_gate.py`: each acceptance row with the recorded FMCSA answers from 0027
  (`vecto/tests/fixtures/fmcsa/`); no real network; time frozen for freshness.
- `test_tendering.py`, `test_load_lifecycle.py`: the gate on accept and on the Dispatched move.
- Tool contract tests for the changed outputs and `transition(override_reason)`.
- Vitest for the status dialog's compliance block.

## Notes for the implementer
- Keep the gate's network call out of `allowed_transitions` and list endpoints.
- A tender's dry run and commit can be minutes apart: the commit reuses the cached preview answer (10 minutes), so
  there is still one call; after that it asks FMCSA again.
- Messages follow 0027's style: "Out of service, according to FMCSA on {date}."
