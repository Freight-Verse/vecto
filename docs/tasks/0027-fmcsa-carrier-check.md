# Task 0027: FMCSA carrier check (US), built as parts
Issue: #56 (part of epic #54; takes the first slices of #55 and #60) · Branch: `feat/0027-fmcsa-check` · Phase: v0.2 ·
Modules: Vecto Carrier (`vecto_carrier/`), Vecto (`services/`, `vecto.api.carrier`), `integrations/compliance/`, UI
(`frontend/`)
Depends on: 0022 (carriers and manual compliance), 0017 (tendering), ADR-0005 (regional compliance),
[`CARRIER_COMPLIANCE.md`](../integrations/CARRIER_COMPLIANCE.md), ADR-0003 (preview and idempotency), ADR-0010 (stable IDs).
Canvas: 27 Carrier Form · FMCSA Check panel; 15 Carrier List View · Last FMCSA Check column.

## Goal
A carrier manager enters a USDOT or MC number and Vecto fills the new carrier from the FMCSA registry, then checks any
carrier against FMCSA in one click. The result (authority, safety rating, out of service) updates the carrier and its
compliance state, so tendering warns about a carrier FMCSA no longer allows, without anyone retyping registry data.

## Decisions (maintainer, 2026-12-19)
- **US check first.** This brief builds the adapter interface, the US Compliance Region with its key, the FMCSA
  QCMobile lookup and check, and the Compliance Snapshot. Policies as data, Regulatory IDs, Compliance Events,
  scheduled monitoring and per-load region gates follow in later briefs (#55, #58, #59).
- **FMCSA wins.** A check overwrites `authority_status` and `safety_rating` on the carrier and logs the change.
  Insurance and documents stay manual until the insurance dataset (#57). A carrier never checked keeps its manual
  values.
- **No webKey yet.** Build and test against recorded sample responses; the maintainer adds the key later. Tests never
  call FMCSA.
- **The response to a carrier FMCSA won't let operate is configuration.** The region's `cant_operate_state` says
  whether out of service or not allowed to operate puts the carrier in Review (default; overridable with a reason) or
  Blocked (no tender, no accept, no override, as for Do Not Use).
- **Dispatchers may run a check.** It needs Carrier write permission and only records registry facts; editing
  compliance by hand stays with Carrier Manager and TMS Admin (0022).
- **Rules stay in code for now.** ADR-0005 §3 puts compliance rules in data; this slice keeps 0022's rules in code and
  adds two reasons as an interim step. Policies as data come with #55.
- **Parts:** part 1 is the data, adapter, services, tools and patch; part 2 is the UI. Each is one PR into `develop`
  (AGENTS.md §5); part 2 starts after part 1 is merged.

## Data (module Vecto Carrier)
All new DocTypes: UUIDv7 IDs, `track_changes` where editable, permissions per role below (ADR-0008, AGENTS.md §4).
- **Compliance Region** (new, configuration): `region_code` (Data, unique, e.g. `US`), `region_name`, `regulator`
  (Data), `provider` (Select: `FMCSA QCMobile`, `Manual`), `enabled` (Check), `web_key` (Password),
  `freshness_hours` (Int, default 24), `timeout_seconds` (Int, default 10), `cant_operate_state` (Select: `Review`,
  `Blocked`; default `Review`; label "When FMCSA Says It Can't Operate"). Read: TMS Admin, Carrier Manager; write:
  TMS Admin. Edited in Desk for now (canvas board 100 is out of scope). The key never leaves the server: tools and
  the SPA see only whether it is set.
- **Compliance Snapshot** (new, insert-only like the tool-call audit): `carrier` (Link), `region` (Link),
  `checked_at` (Datetime), `checked_by` (Link User), `result` (Select: `Found`, `Not Found`, `Error`),
  `error_message`, identifiers used (`dot_number`, `mc_number`), registry values (`legal_name`, `dba_name`,
  `allowed_to_operate` (Check), `authority_status`, `safety_rating`, `out_of_service` (Check), `out_of_service_date`,
  `bipd_on_file`, `cargo_on_file` (Currency, informational only)), `raw_payload` (JSON). Read: anyone who can read the
  carrier; nobody edits or deletes (guard as for Vecto Tool Call).
- **Carrier** gains read-only `out_of_service` (Check), `allowed_to_operate` (Select: Not Checked, Yes, No; default
  Not Checked) and `last_compliance_check` (Datetime), set only by a check. Existing manual fields stay.
- **Patch** (`vecto/patches/v0_2/add_us_compliance_region.py`, post model sync): insert the US region when missing,
  `provider` FMCSA QCMobile, `enabled` 0 until a key is entered. `install.py` does the same for new sites. Existing
  carriers keep their values (`allowed_to_operate` Not Checked).

## Adapter (`vecto/integrations/compliance/`)
- `base.py`: the ADR-0005 interface. `lookup(id_type, value) -> list[RegistryCarrier]` and
  `check(dot_number) -> Snapshot`, both returning plain dicts in Vecto's normalised shape (no FMCSA field names past
  the adapter). `changes_since` is declared and raises `NotImplementedError` (monitoring, #59).
- `fmcsa.py`: QCMobile over HTTPS (`requests`, already a Frappe dependency). Endpoints from
  `CARRIER_COMPLIANCE.md`: `/carriers/{dot}`, `/carriers/docket-number/{mc}`, `/carriers/{dot}/authority`,
  `/carriers/{dot}/oos`. Search by name is out of scope.
  - The `webKey` goes as a query parameter and is never logged; strip it from errors and the stored payload.
  - Timeout from the region; one retry on a timeout or 5xx, none on 4xx.
  - Map FMCSA codes to Vecto values in one table in the adapter. Authority: Active, Inactive, Revoked, Not Checked.
    Safety: Satisfactory, Conditional, Unsatisfactory, Not Rated. Verify the codes against FMCSA's documentation
    when the key arrives, and note any gap in the PR.
- `registry.py`: `adapter_for(region)` picks the adapter from `provider`; `Manual` has none.
- Errors (`VectoError` codes): `REGION_NOT_CONFIGURED` (no enabled region or no key), `REGISTRY_UNAVAILABLE`
  (timeout, 5xx, network), `REGISTRY_REJECTED` (4xx such as a bad key), `INVALID_IDENTIFIER` (not digits, or the
  wrong length).

## Services
- **`services/compliance_check.py`** (new):
  - `registry_lookup(id_type: "dot" | "mc", value) -> {matches: [...]}`, read-only. Needs Carrier create or write
    permission. Matches give name, DBA, USDOT, MC, phone, physical address, allowed to operate, authority, and
    `existing_carrier` when a Vecto carrier already has that USDOT or MC.
  - `check_carrier(carrier, dry_run=True, force=False)`:
    - Needs Carrier write permission. Running a check only records registry facts, so Dispatchers may run it,
      unlike editing compliance by hand.
    - The carrier needs a USDOT number, or an MC that resolves to one (`IDENTIFIER_MISSING` otherwise).
    - If a `Found` snapshot is newer than `freshness_hours` and `force` is false, reuse it (`reused: true`) instead
      of calling FMCSA. This keeps us within FMCSA's limits.
    - Dry run: call the adapter or reuse, and return the field-by-field preview of the carrier changes plus the new
      compliance state and reasons. Nothing is written.
    - Commit: insert the Compliance Snapshot, then set `authority_status`, `safety_rating`, `out_of_service`,
      `allowed_to_operate` and `last_compliance_check` on the carrier through one save, flagged as a registry update
      so 0022's manual-field permission check doesn't refuse it. Log "FMCSA check: …" in the carrier's activity.
    - `Not Found` and `Error` results store a snapshot too, but never change the carrier.
- **`services/carrier.py`:** two more reasons, `OUT_OF_SERVICE` and `NOT_ALLOWED_TO_OPERATE`, put a carrier in
  `review` or `blocked`, as the region's `cant_operate_state` says (read when the state is computed, so changing the
  setting applies at once). Both have messages with the date and source, and nothing else in the state rules
  changes. Blocked reuses 0022's and #207's blocked paths: the tender and accept refusals name the reason, not only
  Do Not Use. `compliance()` and `get_carrier()` add `last_check: {checked_at, result, source, reused_until}` and
  `registry_configured`. `search_carriers` adds the Last FMCSA Check column (sortable).

## Tools (`vecto/api/carrier.py`; catalog rows in `MCP_AND_CHAT.md`)
| Tool | R/W | Input | Output |
|---|---|---|---|
| `vecto.api.carrier.registry_lookup` → `vecto_carrier_registry_lookup` | R | `id_type` (dot, mc), `value` | `{matches}` |
| `vecto.api.carrier.compliance_check` → `vecto_carrier_compliance_check` | W | `carrier_id`, `force`, `dry_run` (default true), `idempotency_key` | `{ok, dry_run, replayed, reused, preview, compliance, snapshot, errors}` |

`vecto.api.carrier.compliance` (R) also returns `last_check`. A retried commit with the same key replays the first
result and doesn't call FMCSA again (ADR-0003). Error codes: the adapter codes above, `IDENTIFIER_MISSING`,
`NOT_PERMITTED`.

## UI (part 2; use the `vecto-ui-component` skill)
- **New Carrier dialog:** a USDOT/MC field with **Look Up**. The match fills name, MC, USDOT, phone and address, and
  the user reviews them before Create. If the carrier already exists, the dialog links to it. When no region is
  configured, Look Up is hidden and the dialog works as today.
- **Carrier Form → Compliance tab, FMCSA Check panel (board 27):**
  - last checked (time and who), result, allowed to operate, out of service;
  - **Check FMCSA**, which opens a preview of the field changes, then Confirm (shared write preview);
  - a SAFER snapshot link built from the USDOT number;
  - the last 10 snapshots as history.
  - Authority and safety show "from FMCSA, <date>" once checked; carrier managers can still edit them by hand, and
    the next check overwrites them.
  - Stable IDs `vecto.carrier.form.compliance.fmcsa`, `vecto.carrier.form.compliance.history`.
- **Carriers list:** the Last FMCSA Check column (`vecto.carrier.list.last_check`), and its filter (Never, Older Than
  Freshness).
- **Tender tab:** the new reasons show like the others; no new control.
- Loading, empty ("Never checked"), error (registry unavailable, with Retry) and not-configured ("Add the FMCSA key in
  Compliance Region") states, in light and dark.

## Out of scope (do NOT build)
- Compliance Policy and rules as data, Carrier Regulatory ID rows (the carrier's MC and USDOT fields are used),
  Compliance Events, scheduled re-checks and alerts (#59).
- The per-load gate by stop regions and `CARRIER_NOT_COMPLIANT` (#58, #22). Tendering keeps 0022's
  Review/override rules.
- The insurance and BOC-3 dataset (#57), search by name, other regions and commercial providers, fraud signals, and
  the Compliance Regions screen in the SPA (board 100).
- `vecto_compliance_override` (#60): 0022's tender override stays the only override.

## Acceptance criteria
- [ ] With the US region enabled and a key, Look Up by USDOT or MC returns the registry carrier and flags an existing
      Vecto carrier; with none, the tool returns `REGION_NOT_CONFIGURED` and the UI hides Look Up.
- [ ] Check FMCSA previews the carrier changes without writing; Confirm writes one snapshot and updates the five
      fields; a replay with the same key writes nothing more and makes no call.
- [ ] A check within the freshness window reuses the last snapshot unless `force`; `force` needs no extra role.
- [ ] FMCSA saying out of service or not allowed to operate puts the carrier in Review with that reason, and
      tendering then needs 0022's override; with the region set to Blocked, the carrier is Blocked and tender and
      accept are refused without override.
- [ ] Not Found and errors store a snapshot and leave the carrier unchanged.
- [ ] The webKey appears in no response, log, error message or stored payload.
- [ ] A Dispatcher can run a check but still can't edit authority or safety by hand; a user without Carrier write
      can't run it (`NOT_PERMITTED`).
- [ ] Snapshots can't be edited or deleted, even by Administrator.
- [ ] The patch adds the US region on an existing site; migrate twice changes nothing.
- [ ] Every new panel, column and section has a stable ID.

## Tests to write
- `vecto/tests/test_fmcsa_adapter.py`: mapping of every authority and safety code. Use recorded responses in
  `vecto/tests/fixtures/fmcsa/` (made-up carriers in FMCSA's shape, never real company data). Also cover timeout and
  5xx retry once, 4xx no retry, and the key stripped from errors and payloads. `requests` is mocked: no network.
- `vecto/tests/test_compliance_check.py`: lookup, check preview and commit, reuse and force, Not Found and Error,
  permissions, the two new reasons in `carrier.compliance` under both `cant_operate_state` values, snapshot guard, patch idempotency.
- Tool contract tests for both new tools and the changed `compliance` output.
- Frontend (part 2): Look Up fills the dialog, the FMCSA panel states, the preview then confirm flow, the list column.

## Notes for the implementer
- The QCMobile key comes from the FMCSA developer portal (Login.gov account). Until it arrives, the recorded fixtures
  are the contract. When it does, check three real carriers on the dev site, never in tests or the PR.
- Keep FMCSA names inside `integrations/compliance/fmcsa.py`. Services and the UI only see Vecto's values, so another
  region adds an adapter and nothing else (ADR-0005).
- 0022's `can_edit_compliance` stays the rule for manual edits. The registry update uses its own flag, set only by
  `check_carrier`, never from a request.
- Demo data: give two demo carriers a snapshot (one Found and compliant, one out of service) so screenshots show the
  panel without a key.
