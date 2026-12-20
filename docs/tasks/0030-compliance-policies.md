# Task 0030: compliance policies as data
Issue: #55 (part of epic #54) · Branch: `feat/0030-compliance-policies` · Phase: v0.2 ·
Modules: Vecto Carrier (Compliance Policy, Compliance Policy Rule), Vecto (`services/`, `vecto.api.compliance_region`,
TMS Settings), UI (`frontend/`)
Depends on: 0022 (carriers), 0027 (FMCSA check), 0028 (compliance gate), 0029 (monitoring and the region screen),
ADR-0005 §3 ("rules live in data"), [`CARRIER_COMPLIANCE.md`](../integrations/CARRIER_COMPLIANCE.md).
Canvas: boards requested in vecto-UI-mockup#13 (186 onward); part 2 waits for them.
Parts: 1 server (DocTypes, patch, services, tools, the state rename); 2 UI (the policy section of Settings › Carrier
Compliance), after part 1 is merged and the boards exist.

## Goal
Each compliance region has one policy that says which findings block a carrier, which need review and which only
warn. TMS Admins change it in Settings › Carrier Compliance and see how many carriers change state before they
confirm. Nothing in code decides those outcomes any more, except the rules the law fixes.

## What exists today (facts)
- `carrier._compliance()` in `vecto/services/carrier.py` decides the state from fixed rules:
  - **Blocked:** status Do Not Use; or out of service / not allowed to operate when the region's `cant_operate_state`
    is Blocked (DECISION_LOG 2026-12-19).
  - **Review:** Inactive; authority not Active; safety Unsatisfactory; insurance missing or expired; a required
    document missing or expired.
  - **Expiring:** insurance or a document expires within TMS Settings' `insurance_warning_days` (default 30).
- Each reason has a code (`AUTHORITY_NOT_ACTIVE`, `INSURANCE_EXPIRED`…), a message and a field. The gate (0028)
  refuses Blocked with no override, and Review with an override and a reason.
- Carriers without a USDOT or MC have no `compliance_region`; they get the same fixed rules.
- Insurance amounts are stored (`auto_liability_amount`, `cargo_insurance_amount`) but no rule reads them.
- The authority grant date and BOC-3 aren't stored; they come with FMCSA open data (#57).
- The region screen (0029, boards 168–175) edits the region settings, through a preview, then Confirm.

## Decisions
Answered on 2026-12-20.
1. **Where the rules live.** **Decided:** one **Compliance Policy** per Compliance Region, a separate DocType, with
   its rules as rows of a child DocType, Compliance Policy Rule.
2. **Which rules can be edited.** **Decided:** all of these, each with an action and, where it applies, a threshold:

   | Rule code | Finding | Threshold | Default action |
   |---|---|---|---|
   | `AUTHORITY_NOT_ACTIVE` | Operating authority isn't Active | — | Review |
   | `SAFETY_UNSATISFACTORY` | Safety rating is Unsatisfactory | — | Review |
   | `INSURANCE_MISSING` | Auto liability or cargo insurance has no expiry date | — | Review |
   | `INSURANCE_EXPIRED` | Insurance has expired | — | Review |
   | `INSURANCE_EXPIRING` | Insurance expires within N days | days (30) | Warn |
   | `AUTO_LIABILITY_BELOW_MINIMUM` | Auto liability amount below the minimum | amount (1,000,000) | Review |
   | `CARGO_INSURANCE_BELOW_MINIMUM` | Cargo insurance amount below the minimum | amount (100,000) | Review |
   | `DOCUMENT_MISSING` | A required document isn't on file | — | Review |
   | `DOCUMENT_EXPIRED` | A document has expired | — | Review |
   | `DOCUMENT_EXPIRING` | A document expires within N days | days (30) | Warn |
   | `AUTHORITY_TOO_NEW` | Authority granted fewer than N days ago | days (90) | Off, needs #57 |
   | `BOC3_MISSING` | No BOC-3 (process agent) on file | — | Off, needs #57 |

   - The default amounts are proposals, reviewed in this brief's PR; they are USD on the US policy.
   - An amount rule that is on reports a carrier with no amount on file too ("No auto liability amount on file"),
     so a missing amount never passes. An amount rule with no minimum set reports nothing.
   - **Rules that need data** (`AUTHORITY_TOO_NEW`, `BOC3_MISSING`) exist from now on, but can't be set to anything
     but Off until their data exists: the service refuses with `RULE_NEEDS_DATA`. #57 adds the data and lifts that
     check. This brief adds no FMCSA call and no field for them.
   - Rule codes are fixed codes in code, like error codes; they aren't user vocabulary (ADR-0006). Their labels and
     messages are translated strings in code.
3. **Fixed rules.** **Decided:** Do Not Use, out of service and not allowed to operate stay **Blocked** by law and
   aren't policy rows (DECISION_LOG 2026-12-19); the region's `cant_operate_state` stays as it is (Q43). Inactive
   stays Review. The policy's read shows them as locked rows so the screen can list them. The gate's own reasons
   (`REGISTRY_UNCHECKED` and the freshness check) aren't policy rules either.
4. **Actions.** **Decided:** Block, Review, Warn or Off.
   - The carrier's state is the worst action among its reasons: any Block → Blocked; else any Review → Review; else
     any Warn → **Warning**; else Compliant. Off rules report nothing.
   - **Block has no override**, whatever rule caused it: not for a Dispatcher, Carrier Manager or TMS Admin, as for
     the fixed rules. The preview says so when a rule is set to Block.
   - **The state `expiring` is renamed `warning`** (label "Warning", as in the spec), because a Warn rule need not be
     about an expiry. This changes the state value in `vecto.api.carrier` results, the carrier list's filter and the
     SPA; the per-item insurance and document states (`expiring`, `expired`…) don't change.
5. **Carriers with no region.** **Decided:** TMS Settings gets `default_compliance_region` (Link Compliance Region,
   US on install). A carrier without a `compliance_region` is judged by that region's policy, so the insurance and
   document rules apply to every carrier. The carrier's own region doesn't change.
6. **Warning days.** **Decided:** they move from TMS Settings into the two `*_EXPIRING` rules (each its own days).
   `insurance_warning_days` leaves TMS Settings; a patch copies its value into the existing policies (see Patches).
7. **Defaults.** **Decided:** no patch to seed policies for existing data beyond what decision 6 needs (no site uses
   it yet). Install creates the US policy with the defaults in decision 2 next to the US region, and a new region
   gets a policy with the same defaults, all actions as in the table.
8. **Editing.** **Decided:**
   - TMS Admin and System Manager edit; Carrier Managers read. Changes go through a preview, then Confirm
     (ADR-0003).
   - The preview lists each rule change and **its effect**: for every state change, how many carriers move (for
     example "3 carriers go from Compliant to Review") with up to five names each, over the carriers judged by that
     policy (its region's, plus those with no region when it is the default region).
   - A policy change sends **no** notifications and records no Compliance Event: the preview shows the effect, and
     the gate uses the new rules at once. `track_changes` keeps who changed what.
9. **UI.** **Decided:** a policy section on Settings › Carrier Compliance, in the SPA (no Desk). Boards are requested
   in vecto-UI-mockup#13: the policy section, unsaved changes, the save preview, read-only for Carrier Managers, the
   default region, and a carrier in the Warning state. Part 2 follows those boards; any difference goes to its PR's
   open questions.

## Design
- **DocType** Compliance Policy (Vecto Carrier, UUIDv7, `track_changes` on): `region` (Link Compliance Region,
  required, unique), `currency` (Link Currency, required, USD for the US policy), `rules` (Table Compliance Policy
  Rule). Read: Carrier Manager, TMS Admin, System Manager, Dispatcher; write: TMS Admin, System Manager, through the
  service. A Compliance Region can't be deleted while its policy exists; deleting a region is out of scope anyway.
- **Child DocType** Compliance Policy Rule (Vecto Carrier): `rule` (Select: the codes in decision 2), `action`
  (Select: Block, Review, Warn, Off), `days` (Int), `amount` (Currency, `options: currency` of the parent). One row
  per code; the service keeps the set complete (a missing row counts as its default).
- **TMS Settings:** add `default_compliance_region` (Link Compliance Region); remove `insurance_warning_days`.
- **`services/compliance_policy.py`** (new):
  - `RULES`: code → label, threshold kind (`days`, `amount` or none), default action and threshold, whether it needs
    data that doesn't exist yet. `FIXED`: the locked rules for the read.
  - `policy_for(region) -> dict`: the rules by code, with defaults filled in; cached per request, as
    `compliance_map` reads it for many carriers at once.
  - `get_policy(region) -> dict`: for the screen and tools: fixed rows, editable rows, currency, whether the region is
    the default, `can_edit`.
  - `update_policy(region, rules, *, modified=None, dry_run=True) -> dict`: TMS Admin or System Manager; validates
    actions, thresholds (days ≥ 0, amount ≥ 0) and `RULE_NEEDS_DATA`; the preview gives the changes and the effect
    (decision 8). Refuses a stale `modified` like the region update.
  - `set_default_region(region, *, dry_run=True)`: TMS Admin or System Manager; the preview gives the effect on
    carriers with no region.
  - `ensure_policy(region)`: creates the default policy; called by install and when a region is created.
- **`services/carrier.py`:** `_compliance()` takes the policy instead of `warn`, reports a reason only for rules
  whose action isn't Off, tags each reason with its `action`, and computes the state as in decision 4. The fixed
  rules keep their codes and messages. `compliance_map` loads the policy per region (the default region's for
  carriers with none). The reason shape stays `{code, message, field}` plus `action`.
- **`services/compliance_gate.py`**, `tendering.py`, `compliance_monitor.py`: follow the rename (`warning`), and treat
  any Block reason as Blocked. The gate's override stays only for Review.
- **Tools** (catalog rows and contract tests):
  - `vecto.api.compliance_region.get` adds the region's `policy` (as `get_policy`).
  - `vecto.api.compliance_region.update_policy(region, rules, modified=None, dry_run=True, idempotency_key=None)` (W).
  - `vecto.api.compliance_region.set_default(region, dry_run=True, idempotency_key=None)` (W).
  - `vecto_carrier_compliance_status` and the carrier reads return `warning` instead of `expiring`, and each reason's
    `action`.
- **Patches:** `vecto/patches/v0_2/compliance_policies.py`: for each existing Compliance Region, create its policy
  with the defaults, setting both `*_EXPIRING` rules' days to the site's `insurance_warning_days` when it was set;
  set `default_compliance_region` to US when that region exists and nothing is set. Running it twice does nothing
  more. The field's removal from TMS Settings ships in the same PR, after the patch reads the value (read it from
  `tabSingles`, as the DocType no longer has the field).
- **UI (part 2):** decision 9.

## Out of scope (do NOT build)
- FMCSA open data, the authority grant date and BOC-3 (#57); lifting `RULE_NEEDS_DATA` comes with it.
- Other regions (#44), policies per customer or per load, rules users can add (only the codes above).
- Notifications or Compliance Events for policy changes.
- Changing the fixed rules or `cant_operate_state`.
- Checking a load against several regions (ADR-0005 §4) until locations have a country (#44).

## Acceptance criteria
- [ ] With the default US policy, every demo carrier has the state it had before, except that `expiring` reads
      `warning`.
- [ ] Auto liability below the minimum with the rule on Review makes the carrier Review with
      `AUTO_LIABILITY_BELOW_MINIMUM`; on Off it reports nothing; with no amount on file it reports the same
      code with a "no amount on file" message.
- [ ] `INSURANCE_EXPIRED` set to Block makes the carrier Blocked; the gate refuses with no override, for a TMS Admin
      too.
- [ ] A Warn rule alone gives Warning; Off rules give nothing; the worst action wins.
- [ ] A carrier with no region follows the default region's policy; changing the default changes its state.
- [ ] `update_policy` preview lists the changes and the state moves with counts and up to five names; the commit is
      idempotent; a stale `modified` is refused; a Carrier Manager or Dispatcher can't update.
- [ ] Setting `AUTHORITY_TOO_NEW` or `BOC3_MISSING` to anything but Off is refused with `RULE_NEEDS_DATA`.
- [ ] The patch creates one policy per region with the site's warning days, sets the default region, and does
      nothing on a second run.
- [ ] Out of service and Do Not Use stay Blocked whatever the policy says.

## Tests to write
- `vecto/tests/test_compliance_policy.py`: each acceptance row; the preview's effect; permissions; the patch.
- `test_carrier.py`: replace the `insurance_warning_days` tests with policy days; the state rename.
- `test_compliance_gate.py`: a Block rule refuses with no override; Review keeps the override.
- Tool contract tests for `compliance_region.get` (policy), `.update_policy` and `.set_default`.
- Part 2: Vitest for the policy section and its preview (boards from vecto-UI-mockup#13).

## Notes for the implementer
- Keep `_compliance` one pass over the reasons: the action comes from the policy row, not from new branches per code.
- The effect preview evaluates the carriers twice (current and proposed policy) with `compliance_map`; that is fine
  at today's sizes. If it gets slow, cap it and say "at least N" rather than skip it.
- `expiring` appears in `vecto/api/carrier.py`, `api/tender.py`, `services/tendering.py`, `services/demo.py`,
  `services/compliance_monitor.py` and the SPA (`types.ts`, `modules/carriers.ts`, `CarrierPreview.vue`,
  `CarrierComplianceTab.vue`); only the carrier state is renamed.
- Update `CARRIER_COMPLIANCE.md`'s data model row ("Compliance Policy / Policy Rule") and default US policy to match.
