# Open questions

Decisions and gaps waiting for the maintainer. Resolve one by moving it to
[`DECISION_LOG.md`](DECISION_LOG.md) (or an ADR) and deleting it here. Newest first within each group.

## Decisions needed
| # | Question | Context | Blocks |
|---|---|---|---|
| Q2 | Update `docs/MCP_AND_CHAT.md` "the decorator whitelists it" to "`@frappe.whitelist` is written above `@vecto_tool`, which checks it"? | Rules section agents don't edit; behaviour changed in #99 | — |
| Q3 | Brief 0009: do portal roles get layouts? One layout per user per page? (The region IDs and `LayoutState` shape are fixed by brief 0008.) | Open questions in the brief | F-018 |
| Q10 | Brief 0008: Home shows counts per status category, or "my loads today"? Make `/vecto` the default landing page now or after M1? (Defaults used: counts; after M1; yarn.) | Open questions in the brief | — |
| Q11 | Desk sidebar lists only masters; Frappe v16 configures it apart from the workspace. Fix in a small follow-up? | Found in #108 | — |
| Q5 | ADR for business types and feature enablement, incl. the hybrid broker + carrier load model | `IMPLEMENTATION_PLAN.md` → Later | carrier features (M1) |
| Q7 | What must v0.1.0 (2027-01-01) contain? Proposal: (a) M0 complete incl. SPA shell, demoable by form and MCP; or (b) (a) plus a thin M1 slice: carriers with FMCSA check, tender → dispatch, Sales/Purchase Invoice. Pick one | Release target set, scope not | release plan |
| Q8 | Knowledge base: who writes it, which first topics (terminology, US freight basics, FMCSA), and is it in this repo or the docs site (#70)? | Principle stated, nothing started | — |
| Q9 | Telemetry: what is collected (if anything), opt-in mechanism, where it's sent | Principle "optional, privacy-first" stated, no design | — |

## Known gaps (verified in code)
| # | Gap | Where | Next step |
|---|---|---|---|
| G1 | Roles Account Manager, Tracking Rep, Vecto Agent missing | `install.py`, `fixtures/role.json` | skeleton-cleanup brief |
| G2 | Tender: second accept overwrites carrier and rate; `ignore_permissions` on accept; "Do Not Use" carriers can be tendered; expiry leaves the load in Tendering and uses `db.set_value`; `tender_load` not a `@vecto_tool` | `api/v1/loads.py`, `tender.py`, `tasks.py` | tender brief |
| G3 | Configurable transition rows (roles, required fields, conditions) | — | transition-rows brief (F-006) |
| G4 | `assigned_carrier` is `allow_on_submit` with no guard | Load Order | tender/dispatch brief |
| G5 | `Shipper.erpnext_customer` / `Carrier.erpnext_supplier` optional, so loads can't always be billed | masters | billing brief |
| G6 | Currency: no explicit currency field on Load Order money; Buy Rate shows no symbol | Load Order JSON | data-model brief |
