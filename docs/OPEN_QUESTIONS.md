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

## ADR-0010 customisation: conflicts and gaps (approved mockups vs ADR, ARCHITECTURE and code, 2026-12-15)
Found while planning the ADR-0010 work from the approved mockups (canvas boards P01–P23). Listed, not resolved.

| # | Conflict or gap | Where it shows | Blocks |
|---|---|---|---|
| Q17 | **Inheritance layers.** ADR-0010 §4 has system → app → company → role → user; the mockups (Record Layout Designer "Layout For") and Vecto Layout have App, Role, User only. Is there a company layer, and a system layer separate from app? | ADR-0010 §4, board P17, `Vecto Layout.scope` | records, designer |
| Q18 | **Duplicate vs inherit.** The mockups make the default workspace read-only and customised by "Duplicate to Customize"; ADR-0010 §4 layers overrides on top of the default. A duplicate doesn't receive later Vecto changes to the default (new pages, fixed blocks). Which wins for workspaces, and do record layouts (layered) and workspaces (copied) differ on purpose? | ADR-0010 §2/§4, boards P02, P05 | workspace records |
| Q19 | **Part and component ID format.** Mockup parts are `load-form.tab.tracking` (no namespace); components are `vecto.load-list` and `fleetpulse.driver-hours`; ADR-0010 examples use `vecto.load.details`. Vecto Layout page keys allow no dots (`^[a-z][a-z0-9-]{0,63}$`). One convention for parts, components and extension parts is needed before anything is registered. | ADR-0010 §1, StudioBody, `services/layout.py::PAGE_PATTERN` | registry |
| Q20 | **Name collision: "Workspace".** Brief 0011 uses "workspace" for the site and company menu ("one site is one workspace"), Frappe has Desk Workspace records (PHASE_SPEC: module JSON), and ADR-0010 adds Vecto workspaces. New DocType names (e.g. Vecto Workspace, Vecto Page, Vecto Config Version, Vecto Extension) also need Name Mapping entries in PHASE_SPEC. | brief 0011, `www/vecto.py` boot, PHASE_SPEC Name Mapping | records |
| Q21 | **Lifecycle vs personal layouts.** The mockups put every configuration through draft → publish → versions. Today a user's list layout (columns, widths, filters) saves at once with no draft. Do personal (User-scope) changes skip the lifecycle, and only App and Role configuration get versions? | boards P14, P20; F-018, `pageLayout.ts` | lifecycle |
| Q22 | **Per-block vs per-page list state.** The Loads list keeps its layout under one page key (`load-list`). A Load List *block* can sit on several pages with its own props (columns, filters). Where do a block's defaults live (page record) and where do a user's tweaks to that block live? | `modules/loads.ts` `LOAD_LIST_PAGE`, board P18 | renderer, list builder |
| Q23 | **URLs.** The mockups route pages as `/vecto/w/<workspace>/<page>`; today's routes are `/vecto/loads`, `/vecto/loads/<load>/<tab>`, `/vecto/customers` (brief 0021). How existing routes, bookmarks and record pages (Load Form) map into workspaces, and what "Page address (?load=)" context means for record routes, isn't defined. | WsCanvas, `router.ts` | live rendering |
| Q24 | **Navigation source.** ADR-0010 §6 says evaluate Frappe Sidebar / Dock; the mockups make the sidebar part of the Vecto workspace record; today it's `NAV_ITEMS` in `navigation.ts`. Confirm Frappe Sidebar/Dock are not used for the SPA (and whether Desk's sidebar should mirror Vecto workspaces). | ADR-0010 §6, `navigation.ts` | live rendering |
| Q25 | **Who may customise.** Backend data permissions are deferred, but someone must be allowed to create, publish and restore workspaces, layouts and extensions. Today layout admin = System Manager or TMS Admin (`is_layout_admin`). A dedicated role (e.g. "Vecto Customizer"), and can a role publish only its own role's layout? | `services/layout.py`, boards P02, P14, P19 | records, lifecycle |
| Q26 | **"Preview as a role" and data.** Preview shows what a role sees ("items a role can't open are hidden"), but data is fetched as the person previewing. Evaluating another role's access server-side touches the deferred permission design. Is preview layout-only (show blocks, data as me) for now? | boards P13, P14 | lifecycle |
| Q27 | **Server-side catalogue of components.** Publish checks ("every component is registered and compatible", "every sidebar item opens something") and import checks ("missing app") run on the server, but components register in the browser. Does each app also declare a component manifest the server can read (ids, versions, slots, data methods)? | boards P14, P19, P21 | lifecycle, extensions |
| Q28 | **Shared dependencies for extensions.** ADR-0010 §5 wants Vue, Frappe UI and Vecto components provided by the host at runtime. The SPA build bundles them today (Vite chunks). An import map / externals change to the build, and what the "Vecto UI API" version number is (separate from the app's 0.x version), need deciding. | ADR-0010 §5, `frontend/vite.config.ts`, boards P10, P19 | extensions |
| Q29 | **More configuration types than ADR-0010 lists.** The mockups also version and export "custom lists" (e.g. Uncovered Pickups Today) and Vecto AI "Suggested Actions". Are these configuration items under the same lifecycle, and what is a custom list (a saved list query plus columns, usable as a block)? | boards P18, P20, P21 | list builder, lifecycle |
| Q30 | **Chat dependency and "Pin to Workspace".** Chat components need the Vecto AI chat, which isn't built (#10–#14). "Pin to Workspace" writes configuration from chat: to which workspace (the default is read-only), as a draft or live, and is it a confirmed write (ADR-0003) or a plain UI action? | board P22, ADR-0003 | chat components |
| Q31 | **Context types beyond Load.** Context binding is shown only for a Load (selected row, page address, fixed load). Customers, Carriers, Trips and extension records need the same. Is context typed by DocType, and can one block accept several types? | boards P08, WsCanvas | renderer |
| Q32 | **Refresh vs realtime.** Blocks have a Refresh setting (interval); ARCHITECTURE prefers realtime updates (`frappe.publish_realtime`). Polling, realtime, or both per component? | board P09, ARCHITECTURE §7 | renderer |
| Q33 | **Import conflicts.** Import shows "Conflict: changed here and in the file" and "Missing app". The merge rule (keep mine, take theirs, side by side) and what happens to blocks of a missing app need defining. | board P21 | export/import |
| Q34 | **Responsive grid.** The builder previews Desktop, Laptop and Tablet; portals are phone-friendly (DECISION_LOG). How a 12-column page reflows on small screens (stack order, hidden blocks) isn't specified. | WsCanvas widths, DECISION_LOG portals | renderer |

## Known gaps (verified in code)
| # | Gap | Where | Next step |
|---|---|---|---|
| G3 | Configurable transition rows (roles, required fields, conditions) | — | #6 (transition-rows brief, F-006) |
