# Open questions

Decisions and gaps waiting for the maintainer. Resolve one by moving it to
[`DECISION_LOG.md`](DECISION_LOG.md) (or an ADR) and deleting it here. Newest first within each group.

## Decisions needed
| # | Question | Context | Blocks |
|---|---|---|---|
| Q2 | Update `docs/MCP_AND_CHAT.md` "the decorator whitelists it" to "`@frappe.whitelist` is written above `@vecto_tool`, which checks it"? | Rules section agents don't edit; behaviour changed in #99 | — |
| Q3 | Brief 0009: is the `layout_json` body defined in 0008 or 0009? Do portal roles get layouts? One layout per user per page? | Open questions in the brief | F-018 |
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
| G7 | Load Order list badge shows docstatus, not Load Status | list view settings | small fix |
| G8 | Workspace has no links to Load Order or the dispatch board | workspace fixture | small fix |
| G9 | Frappe range is a comment, not `[tool.bench.frappe-dependencies]` (ADR-0007 §1) | `pyproject.toml` | small fix |
| G10 | GitHub issues #4, #5, #6 still open though mostly done; PHASE_SPEC "Known Gaps" lists items already fixed | GitHub, PHASE_SPEC | tidy up |
