# Decision log

Index of decisions. Significant architecture decisions get an ADR in [`adr/`](adr/); smaller ones that agents
and contributors still need to know are recorded here with where they apply. Superseded decisions stay listed.

**Confirmed** = the maintainer decided explicitly. **Default** = applied by the implementer with the
maintainer informed; open to change until confirmed (see [`OPEN_QUESTIONS.md`](OPEN_QUESTIONS.md)).

## Architecture Decision Records
| ADR | Title | Status | Date |
|---|---|---|---|
| [0001](adr/0001-frappe-app-on-erpnext.md) | Frappe app on ERPNext; reuse ERPNext masters and ledger | Accepted | 2026-10-28 |
| [0002](adr/0002-mcp-first-shared-tool-registry.md) | MCP-first with one shared tool registry (amended by 0007) | Accepted | 2026-10-28 |
| [0003](adr/0003-human-confirmation-for-writes.md) | Dry-run preview and confirmation for agent writes | Accepted | 2026-10-28 |
| [0004](adr/0004-frontend-stack.md) | Vue 3 + TypeScript + Frappe UI for SPA, portals, chat | Accepted | 2026-10-26 |
| [0005](adr/0005-regional-carrier-compliance.md) | Regional carrier compliance framework, FMCSA first | Accepted | 2026-10-28 |
| [0006](adr/0006-configurable-statuses-and-master-data.md) | Configurable statuses, transitions and vocabulary | Accepted | 2026-10-28 |
| [0007](adr/0007-frappe-builtin-mcp.md) | Frappe's built-in MCP server; no Vecto MCP endpoint | Accepted | 2026-11-07 |
| [0008](adr/0008-document-naming.md) | UUID record IDs and sequence-based document numbers | Accepted | 2026-12-12 |
| [0009](adr/0009-load-order-not-submittable.md) | Load Order isn't submittable; the status category decides what can change | Accepted | 2026-12-14 |

## Other decisions
| Date | Decision | Kind | Applies in |
|---|---|---|---|
| 2026-11-23 | `develop` is the working branch; `main` only receives releases | Confirmed | AGENTS.md §1a |
| 2026-12-11 | Repo: squash merge only, auto-delete branches; `develop` and `main` require a PR plus Lint, Server tests, Attribution and (since 2026-12-13) Frontend; no required approvals; admins may bypass | Confirmed | GitHub settings |
| 2026-12-11 | Branch names: `feat/NNNN-<slug>` for briefs, `feat\|fix/<issue>-<slug>`, `docs/`, `chore/` | Confirmed | CONTRIBUTING.md, PHASE_SPEC |
| 2026-12-11 | Contributions are AGPL-3.0 inbound = outbound; no DCO or CLA | Confirmed | CONTRIBUTING.md |
| 2026-12-11 | No local `commit-msg` hook; the CI Attribution check is the only backstop | Confirmed | AGENT_WORKFLOW.md |
| 2026-12-11 | SPA layouts: app → Frappe Role → user, admins can lock parts; separate brief after 0008 | Confirmed | brief 0009 |
| 2026-12-11 | Large briefs ship as stacked PRs that each pass CI alone | Confirmed 2026-12-12 | 0003, 0005 |
| 2026-12-11 | New Load Orders must start in a Draft-category status | Confirmed 2026-12-12 | `load_order.py` (0003) |
| 2026-12-11 | Write methods default to `dry_run=true`; commit needs `idempotency_key` (rules files over brief 0003 text) | Confirmed 2026-12-12 | `vecto/api/load.py`, registry |
| 2026-12-12 | Tool audit rows are written by an RQ job (survive MCP read-only rollback) | Confirmed | registry (0005) |
| 2026-12-12 | Desk calls are recorded with source `api` (no `desk` source) | Confirmed | registry (0005) |
| 2026-12-12 | Tools write `@frappe.whitelist(methods=[…])` above `@vecto_tool` (Frappe discovery reads source); the registry checks it | Default (forced by Frappe) | registry, tests |
| 2026-12-12 | Load search cursor is offset-based, opaque | Confirmed 2026-12-12 | `load_query.py` |
| 2026-12-12 | Idempotency keys kept 24 h (TMS Settings); dry runs not stored under the key | Confirmed 2026-12-12 | 0006 |
| 2026-12-12 | Money locks at Billing and Closed; no admin unlock yet | Confirmed 2026-12-12 | `guards.py` (0007) |
| 2026-12-12 | No data patches while nobody runs Vecto in production; dev sites reset when needed | Confirmed | ADR-0008 |
| 2026-12-12 | Business types, setup wizard and demo data go to the later plan, not M0 | Confirmed | IMPLEMENTATION_PLAN → Later |
| 2026-12-12 | Release target: v0.1.0 Public Preview on 2027-01-01; SemVer; v1.0.0 on maturity | Confirmed | RELEASES.md |
| 2026-12-12 | Write brief 0008 (SPA shell) next; scope proposed in the brief for review | Confirmed | IMPLEMENTATION_PLAN |
| 2026-12-12 | Layouts (0009): desk users only; one layout per user per page; the shell is page `shell` with `{version, nav, chat}` | Default (Q3) | `services/layout.py` |
| 2026-12-12 | Vecto Layout uses UUID IDs and is seeded by install/migrate, not `hash` and a patch as brief 0009 says (ADR-0008, no-patch rule) | Default | `vecto_layout`, `install.py` |
| 2026-12-12 | Shared project memory lives in the repo (`AGENTS.md` entry point, `docs/AI_CONTEXT.md`, registry, handover) | Confirmed | this file |
| 2026-12-12 | Independent logistics knowledge repository; product docs stay with Vecto until independent publishing is justified | Confirmed | PRODUCT_STRATEGY.md |
| 2026-12-12 | Default-off opt-in telemetry; customization governance is a v1 requirement; first 90 days run parallel workstreams | Confirmed | PRODUCT_STRATEGY.md |
| 2026-12-13 | Vecto Assistant uses standard components (`primary` buttons, neutral cards); `signal` is limited to the mark, focus ring, selected nav marker and the AI sparkle icon | Confirmed | BRAND.md |
| 2026-12-13 | Labels are Title Case (PHASE_SPEC § Labels); this supersedes the sentence-case line in brief 0001, which stays as written | Confirmed | PHASE_SPEC.md, brief 0001 |
| 2026-12-13 | The Design canvas "Vecto UI foundation prototype" (https://claude.ai/artifact/UBZx6EMbUyCmvRaBEW87Hr) is the source of truth for mockup UI: where it and a written spec differ on layout or behaviour, the canvas wins; DocType fields and business rules still come from the repo docs. The earlier canvas "Vecto next screens" is superseded | Confirmed | BRAND.md, PHASE_SPEC.md |
| 2026-12-13 | Vecto AI chat components are built on Frappe UI and Vecto tokens by adapting the component patterns of Vercel AI Elements (MIT); AI Elements, AI Elements Vue and shadcn-vue are not added, and Tailwind stays 3.x | Confirmed | ADR-0004, MCP_AND_CHAT.md, .claude/skills/vecto-ui-component |
| 2026-12-13 | The SPA works down to tablet (768 px and up), as MCP_AND_CHAT.md says: below 1024 px the sidebar starts collapsed and side panels open over the content. Phone layouts only for the carrier portal and the driver view | Confirmed | MCP_AND_CHAT.md, .claude/skills/vecto-ui-component |
| 2026-12-13 | Frontend component tests mount components with `@vue/test-utils` (Vitest); the first component brief adds the dev dependency | Confirmed | .claude/skills/vecto-ui-component |
| 2026-12-13 | AI models are data, at two levels: company providers and models set by admins (paid by the company, each model limited to the roles that may use it), and personal providers a user adds with their own key (billed to them, visible only to them). People choose a model in the chat box; a chat uses the person's choice, else their role's default, else the company default. MCP_AND_CHAT.md Part B now says this (it used to say "model chosen in Vecto Settings") | Confirmed | MCP_AND_CHAT.md, canvas boards 123–125, 132 |
| 2026-12-13 | Roles control AI models three ways: who may use each company model; who may add personal keys (Create permission on Vecto AI Provider, own records only); which providers personal keys may use (an admin list, because a personal key still sends company data to that provider). Personal keys keep the same tool permissions, previews and audit log; the audit entry records whose key and which provider answered | Confirmed | canvas boards 125, 132 |
| 2026-12-13 | DocTypes Vecto AI Provider, Vecto AI Model and Vecto AI Action (suggested actions) live in a separate Frappe module, Vecto AI (`vecto/vecto_ai/`) | Confirmed | AGENTS.md §3 |
| 2026-12-13 | The Agent module keeps the tool-call audit (Vecto Tool Call) and idempotency keys, which MCP and chat both use; chat-facing DocTypes (providers, models, suggested actions, conversations, usage) go to Vecto AI | Default | AGENTS.md §3, PHASE_SPEC.md |
| 2026-12-13 | Suggested actions are configurable per page, ordered, limited by role, with conditions on the fixed status categories (never status names). Ask actions use read tools only; Change actions use a write tool and always preview first. An action either sends right away or fills the message box | Confirmed | canvas boards 121, 122, 126 |
| 2026-12-13 | AI usage is shown to admins (by model, key type and person) and to each person (My AI Usage). It covers Vecto AI chat and scheduled jobs; MCP clients run their own model, so only their tool calls appear, in the audit log | Confirmed | canvas boards 133, 134 |
| 2026-12-13 | Scheduled AI jobs only read and draft. Any change they suggest stops at the preview and waits in Needs Attention for a person to confirm | Default | canvas board 135, ADR-0003 |
| 2026-12-14 | The SPA sidebar shows only screens that exist, in the canvas's sections and order, from one config list; the shell is rebuilt to the canvas in brief 0010 | Confirmed | brief 0010 |
| 2026-12-14 | Side panels overlay the content below 1366 px (canvas board 61), replacing the 1024 px panel rule; the sidebar still starts collapsed below 1024 px | Default (canvas wins on layout) | brief 0010 |
| 2026-12-14 | Profile button subtitle is the user's first TMS role (TMS Admin, Dispatcher, Carrier Manager, TMS Finance, System Manager); the assistant keeps its Full Screen toggle until the Vecto AI page (board 21) exists | Default (brief 0010 open questions) | `navigation.ts`, `AssistantPanel.vue` |
| 2026-12-14 | Frontend component tests run in happy-dom (per-file `@vitest-environment`) with `frappe-ui` mocked, because its source doesn't load under Vitest | Default | `components/shell/shell.test.ts` |
| 2026-12-14 | The shell matches the canvas's rendered styles exactly (216 px sidebar, 30 px rows, 6 px radius, Inter 13/18 with no tracking, 44 px header) | Confirmed | brief 0010, `AppSidebar.vue`, `AppHeader.vue` |
| 2026-12-14 | Frappe UI 1.2 names radii `rounded-1`…`rounded-9` (4, 5, 6, 8 px…); `rounded-md/lg` don't exist and rendered square. Use the numbered classes; the shell uses the `text-shell` size, not Frappe UI's `text-sm` (it adds 0.02em tracking and weight 420) | Default | `frontend/`, `.claude/skills/vecto-ui-component` |
| 2026-12-14 | Notifications use Frappe's Notification Log and its own methods; Vecto adds no DocType. Unread items show an `info` dot, read ones `line-strong`; the bell's dot is `danger` (Notification Type has no colour, so board 49's per-item colours aren't shown) | Default (brief 0011) | `notifications.ts`, `NotificationsPanel.vue` |
| 2026-12-14 | The load module is done when canvas boards 01–14 are built: list framework (0012), form (0013), data (0014), views (0015) | Confirmed | briefs 0012–0015 |
| 2026-12-14 | The SPA labels the Shipper link "Customer" (canvas); the DocType keeps its name (PHASE_SPEC name mapping) | Confirmed | 0012, 0013 |
| 2026-12-14 | Load form shows only built tabs (Details, Tender and Dispatch now; Tracking, Documents, Billing with their M1 epics) | Confirmed | 0013 |
| 2026-12-14 | Equipment, miles, weight unit and stop appointments are added to the data model first (brief 0014) | Confirmed | 0014 |
| 2026-12-14 | Equipment Type and Appointment Status are configurable masters named by their label (like Load Status); Appointment Status has four fixed categories (Not Needed, Needed, Requested, Confirmed); Carrier's equipment list uses the same master | Default (brief 0014) | `equipment_type`, `appointment_status` |
| 2026-12-14 | Weight keeps its value in `weight` with `weight_uom`; the default unit is set in TMS Settings (Pound when ERPNext's UOM list has it) | Default (brief 0014) | `services/load.py`, `install.py` |
| 2026-12-14 | Lists page by 30 rows with no Rows per Page control, as on the canvas (boards 01, 08); the brief's control is dropped | Default (canvas wins on layout) | `Loads.vue`, `PagingFooter.vue` |
| 2026-12-14 | Column setup, density and sort of a list are saved per user as a layout page (`load-list`), so roles can set defaults and lock them (0009) | Default (brief 0012) | `list/pageLayout.ts` |
| 2026-12-14 | SPA form controls use Frappe UI components (Checkbox, Switch, TextInput, Select, TabButtons, Button) with their own sizing (14 px text in inputs), even where the canvas draws a 13 px custom control | Confirmed | `.claude/skills/vecto-ui-component` |
| 2026-12-14 | Frappe UI's agent skill (v1.2.0, MIT) is vendored at `.claude/skills/frappe-ui`; agents read it before writing frontend markup. The List family (`frappe-ui/list`) isn't used for the canvas table: it has no pinned or resizable columns and its clickable rows are buttons that can't hold checkboxes | Confirmed (skill), Default (table) | CLAUDE.md, `DataTable.vue` |
| 2026-12-14 | The load list starts with no filters (the canvas's defaults This Week / Assigned / Not Closed would hide most demo loads); users save their own | Default | `Loads.vue` |
| 2026-12-14 | Record Preview shows only what Vecto stores: no Documents section (no document model yet) and a header of load number, status and icon buttons with tooltips (Change Status, Open Load, Close; no Open in Desk) instead of the canvas's Assign Carrier, Log Check Call and Send Rate Confirmation; bulk actions that change data wait for their preview flows | Default (brief 0012) | `LoadPreview.vue`, `SelectionBar.vue` |
| 2026-12-14 | Every SPA label goes through `__()` with Frappe's translation dictionary (app CSVs + Translation records) sent in the boot; admins translate or rename any label from Desk → Translation, no code change. Status names and fixed filter values are translated where shown; stored values stay English keys | Default | `frontend/src/translate.ts`, `vecto/www/vecto.py` |
| 2026-12-14 | Records open like links everywhere: ⌘/Ctrl/middle-click opens a new tab, right-click offers Open in New Tab and Copy Link; the row in the Record Preview stays highlighted | Default | `links.ts`, `DataTable.vue` |
| 2026-12-14 | Load Form rail adds a Totals card (brief) above the canvas's Related and Activity; the read-only Tender and Dispatch tab shows assignment (carrier, driver, vehicle) and the load's tenders instead of the canvas's market stats and Carrier Options (tender brief, G2) | Default (brief 0013) | `LoadRail.vue`, `LoadTenderTab.vue` |
| 2026-12-14 | Load activity reads status changes from the status log and edits from Version records, leaving out status, totals and Frappe bookkeeping so nothing is reported twice | Default (brief 0013) | `services/load_activity.py` |
| 2026-12-14 | Load Form Save reuses the Change Status pattern: dry-run preview (Field / Now / After Save), then one idempotency key per preview; a LOAD_CHANGED result keeps the user's edits and offers Load Latest, which reapplies them on the fresh load | Default (brief 0013) | `loadEdit.ts`, `LoadPage.vue` |
| 2026-12-14 | The SPA mounts Frappe UI's `ToastProvider` and `Dialogs`; confirmations such as Discard unsaved changes use `dialog.danger`, notices use `toast` | Default | `App.vue` |
| 2026-12-14 | v0.1.0 (2027-01-01) is the foundation only: M0 plus the load screens (form, Report, Kanban, Calendar), demoable through the SPA and MCP; the M1 broker slice comes after (Q7, option a) | Anupam | `OPEN_QUESTIONS.md` Q7 |
| 2026-12-14 | A load's Origin is its first Pickup stop and its Destination its last Delivery stop, set on every save; a load without such stops keeps what was entered | Anupam | `services/load.py` |
| 2026-12-14 | Change Status asks for a reason only where the server requires one (Cancelled); the canvas also asks when moving back, which needs a rule in the lifecycle first (transition rows, F-006) | Default (brief 0013) | `ChangeStatusDialog.vue` |
| 2026-12-14 | Load comments go through `vecto.api.load.add_comment` (dry run, idempotency key), stored as escaped plain text; no @mentions yet | Default (brief 0013) | `services/load_activity.py` |
| 2026-12-14 | Report charts use Frappe UI's `frappe-ui/charts` (ECharts, already a Frappe UI dependency), loaded only when the Report opens; bars keep Frappe UI's chart palette | Anupam (chart library) | `ReportView.vue` |
| 2026-12-14 | The Report counts loads with a carrier cost (`costed`), as on the canvas; rows load up to 500, while subtotals and the total cover every match | Default (brief 0015) | `ReportView.vue`, `load_query.summarize_loads` |
| 2026-12-14 | Kanban moves are checked against the dragged load's own allowed and blocked transitions from `vecto.api.load.get` (no rules in the browser); an allowed drop opens the Change Status preview, a refused one shows the server's reason; no undo (brief 0015) | Default (brief 0015) | `KanbanView.vue` |
| 2026-12-14 | The Calendar view uses Frappe UI's `Calendar` from `frappe-ui/experimental` (Day, Week, Month; read-only; dashed `isDraft` for unconfirmed appointments) rather than a custom grid; its experimental API is a known risk, isolated in `CalendarView.vue`; Tailwind scans `frappe-ui/experimental` for its classes | Default (brief 0015) | `CalendarView.vue`, `tailwind.config.js` |
| 2026-12-15 | v0.1.0 scope widened: keep building past the foundation (New Load, Tender and Dispatch with tender hardening, small gaps, demo data, invoices from loads, Carriers and Customers, Home and Search); no fixed checklist; the maintainer picks the release date (around 28–29 December). Supersedes the 2026-12-14 "foundation only" row | Anupam | `RELEASES.md`, briefs 0016+ |
| 2026-12-15 | After Create Load the list shows the new load in the Record Preview; Open Full Form opens its form (0016 review). Server messages call the Shipper link "Customer", like the UI | Anupam (0016) | `NewLoadDialog.vue`, `load_edit.py` |
| 2026-12-15 | Accepting a tender cancels the load's other open offers ("Load covered by T-…"); carrier status stands in for compliance (Active / Review / Blocked) until FMCSA (#54); `tender_load` stays as a deprecated wrapper | Default (brief 0017) | `services/tendering.py` |
| 2026-12-14 | Load currency defaults from the shipper's ERPNext Customer, else the site currency; totals are per currency, never converted | Maintainer (brief 0018) | `docs/tasks/0018-currency-time-zones-roles.md` |
| 2026-12-14 | Calendar places events in the site time zone and labels them in facility-local time; the Load Form shows and takes facility-local time | Maintainer (brief 0018) | same |
| 2026-12-14 | New roles get narrow defaults; Vecto Agent has no permissions of its own (ADR-0007) | Maintainer (brief 0018) | same |
| 2026-12-14 | Screenshots in PRs and demos show USD; the dev site's default currency is USD | Maintainer | — |
| 2026-12-15 | Demo data loads and clears via `bench vecto-demo` and TMS Settings buttons; created records are logged in a Vecto Demo Record DocType, and Clear removes exactly those; the dev site's prototype set is replaced | Maintainer (brief 0019) | `docs/tasks/0019-demo-data.md` |
| 2026-12-15 | The dev site (localhost.v16) runs on America/Chicago | Maintainer | — |
| 2026-12-15 | Invoices are ERPNext Sales/Purchase Invoices created as drafts from a load (Load Order link field); no Freight Invoice or Carrier Settlement DocTypes. PHASE_SPEC Phase 5 to be updated by the maintainer | Maintainer (brief 0020) | `docs/tasks/0020-invoices-from-loads.md` |
| 2026-12-15 | Billing creates the ERPNext Customer/Supplier on first use and links it (G5) | Maintainer (brief 0020) | same |
| 2026-12-15 | Creating the draft Sales Invoice moves the load to Billing; cancelling it moves the load back to Delivered | Maintainer (brief 0020) | same |
| 2026-12-15 | Demo data adds a fictional US company in USD; the dev site's India company stays | Maintainer (brief 0020) | same |
| 2026-12-15 | Invoice permissions come from Role Profiles shipped by Vecto (e.g. Vecto Finance = TMS Finance + ERPNext accounting roles); ERPNext DocPerms are not changed. Only finance creates invoices | Maintainer (brief 0020) | `docs/tasks/0020-invoices-from-loads.md` |
| 2026-12-15 | PHASE_SPEC Phase 5 rewritten to ERPNext invoices (no Freight Invoice / Carrier Settlement) | Maintainer approved | `docs/PHASE_SPEC.md` |
| 2026-12-15 | Billing may fill `Shipper.erpnext_customer` / `Carrier.erpnext_supplier` for a user who can read the record and create that ERPNext party, without write on the Shipper or Carrier (billing data) | Default (brief 0020, review) | `services/billing.py::_link` |
| 2026-12-15 | Finance may submit an invoice when saving it from a load (When Saved: Save as Draft / Submit); submit needs ERPNext's submit permission. Replaces brief 0020's "drafts only" | Maintainer | `services/billing.py`, `LoadBillingTab.vue` |
| 2026-12-15 | Billing section buttons read "Create" (the header names the invoice); the accessible name is the full action | Maintainer (review) | `LoadBillingTab.vue` |
| 2026-12-15 | "Vecto adapts to your business": new SPA screens are built from parts with stable IDs and named slots (tabs, sections, rail cards, preview blocks, list columns), so layouts and extensions can hide, reorder or add them; the workspace model and extension API are in ADR-0010 (accepted) | Maintainer | `docs/adr/0010-vecto-adapts-to-the-business.md` |
| 2026-12-15 | Architecture review of ADR-0010: Vecto is a composable logistics platform: one versioned component registry for core and external components; default workspaces are compositions; a workspace and page builder inside Vecto (no Desk for admins); system → app → company → role → user configuration with locks; versioned SDK; dedicated Vecto configuration records where Frappe's don't fit; chat-compatible components opt in; mockups and contracts before production implementation | Maintainer | ADR-0010 (accepted), #163 |
| 2026-12-15 | Users who can read a load but not invoices see the load's invoices as a summary (number, status, date, totals; no party, no link); ERPNext invoice permissions stay untouched | Maintainer | `services/billing.py::load_invoices` |
| 2026-12-15 | TMS Finance keeps write on Load Order (billing moves the load's status) | Maintainer | `load_order.json` |
| 2026-12-15 | Customer and carrier portals are pages inside the Vecto SPA with the same components and look, trimmed to the portal role, not Frappe website (Jinja) pages; phone-friendly | Maintainer | PHASE_SPEC Phase 7 to follow; workspace ADR |
| 2026-12-15 | Customers before Carriers; customer credit is warn-only in v0.1.0; customers and carriers are edited in the Vecto app with a preview; Carriers get manual compliance fields (insurance, authority, documents) until FMCSA fills them | Maintainer (brief 0021) | `docs/tasks/0021-customers.md` |
