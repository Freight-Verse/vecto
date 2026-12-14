# Open questions

Decisions and gaps waiting for the maintainer. Resolve one by moving it to
[`DECISION_LOG.md`](DECISION_LOG.md) (or an ADR) and deleting it here. Newest first within each group.

## Decisions needed
| # | Question | Context | Blocks |
|---|---|---|---|
| Q14 | Which user runs scheduled AI jobs: one Vecto AI user per job role? Ties to the missing Vecto Agent role in PHASE_SPEC Known Gaps | Canvas board 135 | scheduled jobs brief |
| Q15 | Where token usage per request is stored (a Vecto AI usage record?) and how long it is kept | Canvas boards 133, 134 | AI usage brief |
| Q16 | Do the default suggested actions ship as fixtures (they are configuration) or as install data? | Canvas board 126 | suggested actions brief |
| Q2 | Update `docs/MCP_AND_CHAT.md` "the decorator whitelists it" to "`@frappe.whitelist` is written above `@vecto_tool`, which checks it"? | Rules section agents don't edit; behaviour changed in #99 | — |
| Q10 | Brief 0008: Home shows counts per status category, or "my loads today"? Make `/vecto` the default landing page now or after M1? (Defaults used: counts; after M1; yarn.) | Open questions in the brief | — |
| Q11 | Desk sidebar lists only masters; Frappe v16 configures it apart from the workspace. Fix in a small follow-up? | Found in #108 | — |
| Q5 | ADR for business types and feature enablement, incl. the hybrid broker + carrier load model | `IMPLEMENTATION_PLAN.md` → Later | carrier features (M1) |
| Q8 | Knowledge base: contributor ownership and initial topic order; separate repository agreed, work on hold. | Separate repository initialized; see PRODUCT_STRATEGY | — |
| Q9 | Telemetry: exact schema, consent mechanism, destination, retention and aggregation thresholds | Default-off opt-in and permitted aggregate metric categories agreed; design pending | — |

## Known gaps (verified in code)
| # | Gap | Where | Next step |
|---|---|---|---|
| G1 | Roles Account Manager, Tracking Rep, Vecto Agent missing | `install.py`, `fixtures/role.json` | #139 (skeleton-cleanup brief) |
| G2 | Tender: second accept overwrites carrier and rate; `ignore_permissions` on accept; "Do Not Use" carriers can be tendered; expiry leaves the load in Tendering and uses `db.set_value`; `tender_load` not a `@vecto_tool` | `api/v1/loads.py`, `tender.py`, `tasks.py` | #140 (tender brief) |
| G3 | Configurable transition rows (roles, required fields, conditions) | — | #6 (transition-rows brief, F-006) |
| G4 | `assigned_carrier` can be set directly (Desk, REST) with no guard; only a tender accept should set it (its `allow_on_submit` is gone with ADR-0009) | Load Order | #141 (tender/dispatch brief) |
| G5 | `Shipper.erpnext_customer` / `Carrier.erpnext_supplier` optional, so loads can't always be billed | masters | #142 (billing brief) |
| G6 | Currency: no explicit currency field on Load Order money; Buy Rate shows no symbol | Load Order JSON | #143 (data-model brief) |
