# Open questions

Decisions and gaps waiting for the maintainer. Resolve one by moving it to
[`DECISION_LOG.md`](DECISION_LOG.md) (or an ADR) and deleting it here. Newest first within each group.

## Decisions needed
| # | Question | Context | Blocks |
|---|---|---|---|
| Q46 | Should an own-fleet trip cover a load? Plan Trip on the Dispatch Board creates a Planned Trip but leaves the load in Planning: no carrier and no buy rate, so it still needs a carrier. Options: (a) a trip with an own driver moves the load to Covered with the company as carrier and a cost per mile; (b) a load gets an "Own Fleet" flag that skips the carrier rules; (c) keep them apart until asset carriers are in scope (F-020) | brief 0036, DECISION_LOG 2026-12-23 | own-fleet dispatch |
| Q45 | FMCSA refuses many networks outside the US at its edge (a 403 web page, before the key is read): seen from the dev site in India on 2026-12-20, while the open data portal (data.transportation.gov) answers. How should a site outside the US reach it? Proposal: a proxy URL (Password field) on the Compliance Region, used only for FMCSA calls, pointing at a US server the company controls (for example tinyproxy over a WireGuard tunnel); dev can use a whole-machine VPN. A US-hosted site needs nothing | `integrations/compliance/fmcsa.py`; a refused call makes the carrier Review with `REGISTRY_UNCHECKED` | FMCSA checks from sites outside the US; Q42 |
| Q43 | Intrastate loads with a carrier that has no active interstate authority: should a region (or a load flag) allow them while `cant_operate_state` is Blocked? Proposal: no exception until a customer needs it; then a per-load "Intrastate Only" flag that skips only the not-allowed-to-operate reason, never out of service | DECISION_LOG 2026-12-19 (can't operate is Blocked); vecto-UI-mockup#2 | can't-operate brief |
| Q44 | Registry correction: which evidence is required (document type, who may attach it), how long it lasts if no check runs (until the next check, or a fixed time), and whether it notifies the Carrier Manager | DECISION_LOG 2026-12-19 | can't-operate brief |
| Q42 | FMCSA answers to confirm with the first real key (brief 0027): is `oosDate` on `/carriers/{dot}` the out-of-service signal, or should the check also call `/carriers/{dot}/oos`? Is insurance on file in thousands of dollars? Which field gives the phone number? The adapter assumes `oosDate`, thousands and `telephone` | `integrations/compliance/fmcsa.py`; fixtures are made up in the documented shape | 0027 sign-off |
| Q14 | Which user runs scheduled AI jobs: one Vecto AI user per job role? Ties to the missing Vecto Agent role in PHASE_SPEC Known Gaps | Canvas board 135 | scheduled jobs brief |
| Q15 | Where token usage per request is stored (a Vecto AI usage record?) and how long it is kept | Canvas boards 133, 134 | AI usage brief |
| Q16 | Do the default suggested actions ship as fixtures (they are configuration) or as install data? | Canvas board 126 | suggested actions brief |
| Q2 | Update `docs/MCP_AND_CHAT.md` "the decorator whitelists it" to "`@frappe.whitelist` is written above `@vecto_tool`, which checks it"? | Rules section agents don't edit; behaviour changed in #99 | — |
| Q11 | Desk sidebar lists only masters; Frappe v16 configures it apart from the workspace. Fix in a small follow-up? | Found in #108 | — |
| Q5 | ADR for business types and feature enablement, incl. the hybrid broker + carrier load model | `IMPLEMENTATION_PLAN.md` → Later | carrier features (M1) |
| Q8 | Knowledge base: contributor ownership and initial topic order; separate repository agreed, work on hold. | Separate repository initialized; see PRODUCT_STRATEGY | — |
| Q9 | Telemetry: exact schema, consent mechanism, destination, retention and aggregation thresholds | Default-off opt-in and permitted aggregate metric categories agreed; design pending | — |

## ADR-0010 customisation
Q17–Q36 are decided (reviews on #167) and recorded in ADR-0010 and DECISION_LOG. Their detailed implementation
belongs to the briefs.

Q37–Q41 came out of the canvas mockups (boards 13 and 36). Each line gives a proposal, not a decision.

| # | Question | Context | Blocks |
|---|---|---|---|
| Q41 | Phone layouts only for portal Spaces: a fixed product rule tied to the Space kind, or a setting? Proposal: a fixed rule for now (the 2026-12-13 decision); revisit only if a non-portal role needs a phone. | ADR-0010 §5; canvas board 13 | responsive layouts brief |
| Q40 | After a Developer Mode export the source site holds the Custom Space and the new Standard one. Which one stays active, and is the Custom copy archived? Proposal: on `bench migrate` the Standard copy becomes active and the Custom copy is archived, keeping its versions. | ADR-0010 §11; canvas board 36 | Developer Mode export brief |
| Q39 | Role-visibility rules can name roles the target site doesn't have. Leave them out of the package, or map them on import? Proposal: keep them in the package; import lists unknown roles and asks for a mapping before it applies. | ADR-0010 §11; canvas board 36 | Developer Mode export brief |
| Q38 | Export moves a Space from the Company layer to the App layer. Do Role and User overrides on the source site still apply? Proposal: yes; block IDs are kept, so the overrides keep matching and now sit on top of the App layer. | ADR-0010 layers; canvas board 36 | Developer Mode export brief |
| Q37 | Who may export, and what? Proposal: only System Manager on a site with `developer_mode` on; Shared Spaces only, never Personal Spaces; configuration only, no data or secrets. | ADR-0010 §11; canvas board 36 | Developer Mode export brief |

## Known gaps (verified in code)
| # | Gap | Where | Next step |
|---|---|---|---|
| G3 | Transition rules have no conditions as expressions or auto-actions (roles, reasons, required fields, missing items and scope are built, brief 0034) | `vecto/services/transition_rules.py` | a later brief under #6, when a business needs one |
