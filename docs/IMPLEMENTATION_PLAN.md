# Vecto implementation plan

Status: Proposed (2026-11-07). The **order** of work. `docs/GITHUB_PLAN.md` lists the issues; this file
says what is built in which sequence. One row = one task brief in `docs/tasks/` = one PR.

**Re-cut needed (2026-11-23):** `develop` already holds Phase 1–2 code under the names in
`docs/PHASE_SPEC.md`, so briefs 0001–0003 overlap it. Next briefs start from the "Known Gaps" list there
(status category + lifecycle service + guards first), then continue with 0004–0008 below.

Frontend stack: Vue 3 + Frappe UI (ADR-0004, accepted). MCP: Frappe's built-in server only (ADR-0007, accepted).

## M0 Foundation

| Brief | Title | Depends on | Delivers | Brief status |
|---|---|---|---|---|
| 0001 | App skeleton, roles, settings, base masters | — | `vecto` installs on Frappe ≥ 16.54 + ERPNext v16 | written |
| 0002 | Load data model + configurable statuses | 0001 | Shipment Order, Load, stops, commodities, charges | written |
| 0003 | Status categories + load lifecycle service | — | category on Load Status, `services/load_lifecycle.py` with category guards, direct-edit guard, no hard-coded status names | done (#94–#96) |
| 0004 | CI and repo guardrails | — | ruff, `run-tests`, `migrate` on fresh site, attribution check | done (#93) |
| 0005 | Tool registry + first Vecto methods | 0003 | `@vecto_tool` decorator, Vecto Tool Call audit, `vecto.api.load.search` / `.get`, contract tests incl. via `/api/v2/mcp` | done (#98–#100) |
| 0006 | Write-tool framework | 0003, 0005 | `dry_run` previews, idempotency key store, first write method `vecto.api.load.transition` | done (#102) |
| 0007 | Built-in MCP guards and agent setup | 0005 | Agent Instructions default, append-only status log, fixed numbers, money lock at Billing, insert-only audit, bypass tests through `/api/v2/mcp`, "Connect an AI client" doc | done (#106) |
| 0008 | SPA shell + design system at `/vecto` | — | tokens, layout (nav · workspace · chat panel), auth, routing, load list and load page, Frontend CI job | done |
| 0009 | Per-role and per-user SPA layout | 0008 | `Vecto Layout` (app → Frappe Role → user, admin locks), saved on the server | done |
| 0010 | Rebuild the SPA shell to the Design canvas | 0009 | sidebar, header, profile menu, assistant panel and widths per canvas boards 01, 02, 04, 33, 50, 61 | done |
| 0011 | Workspace menu and notifications in the sidebar | 0010 | workspace button and menu (board 51), notifications bell and panel from Frappe's Notification Log (board 49) | done |
| 0012 | Load list to the Design canvas (list framework, part 1) | 0011 | search tool extended; toolbar, filter builder, sort, table with pinned columns and column settings, paging, selection, Record Preview; per-user list layout | done |
| 0013 | Load form to the Design canvas | 0012 | header and actions, Details (fields and stops) and read-only Tender and Dispatch tabs, right rail; new write tool `vecto.api.load.update` with preview and conflict check | done: `update` tool, layout, editing, Change Status dialogs and comments |
| 0014 | Load data the canvas screens need | — | equipment type, miles, weight unit; stop appointment window and configurable Appointment Status | done |
| 0015 | Load views: View Switcher, Report, Kanban, Calendar | 0012, 0014 | summary read tool; Kanban moves through the transition preview; calendar from stop windows | done: View Switcher, Report, Kanban, Calendar |
| 0016 | New Load from the SPA | 0013 | New Load dialog (boards 39–40), `vecto.api.load.create` with dry run and idempotency | written |
| 0017 | Tender and Dispatch, with tender hardening | 0013, ADR-0009 | Carrier Options, tender preview and responses, dispatch assignment; fixes G2 (#140) and G4 (#141) | written |

0004 can run in parallel with everything. 0008 can run in parallel with 0005–0007.

**M0 exit check.** In Claude Desktop connected to the site's `/api/v2/mcp`: find and call Vecto methods
(search, get); move a load with preview → confirm; a direct `update_document` on `Load.status` is rejected;
every Vecto call has an audit row.

## M1 MVP broker flow — build order

Each epic follows the same recipe: **service → `@vecto_tool` method in `vecto/api/` → Desk/SPA screen →
tests → tool catalog row** in `docs/MCP_AND_CHAT.md`.

1. **Chat backend** — sessions, agent run on RQ, LLM provider adapter, streaming. Starts after 0006 and
   runs alongside the domain epics; each new tool is available in chat the day it lands.
2. **Carriers + regional compliance (FMCSA)** — first, because tendering and dispatch gate on it.
3. **Rating & quotes** — lanes, rate cards, FSC, quote → order.
4. **Tendering** — email tender, accept/reject, expiry, waterfall; compliance gate.
5. **Dispatch** — assign carrier/driver/equipment, rate confirmation, load board view.
6. **Tracking** — check calls, ETA, exceptions, timeline.
7. **Documents** — BOL/POD, required documents per customer.
8. **Billing** — Sales Invoice, Purchase Invoice, per-load margin.
9. **Chat UI** — panel, ⌘K, result cards, ConfirmCard; grows with each epic once 0008 lands.
10. **End-to-end acceptance** — full broker flow via forms, via chat, and via Claude Desktop on
    `/api/v2/mcp`, plus the bypass checks.

## Later: business types, setup wizard, demo data (proposed 2026-12-12)

Not started. Each item needs an ADR or brief first; the ADR is Anupam's decision.

1. **ADR: business types and feature enablement.**
   - Business types (Broker, Carrier, Shipper, 3PL first) are checkboxes **per Company**, not site-wide,
     and can be combined (e.g. broker + carrier).
   - They decide what is shown (workspaces, menus, default roles, setup steps, default role layouts from
     0009), never the data model or permissions: turning on a type later needs no migration.
   - **Hybrid broker + carrier load model:** one Load Order is either brokered (outside carrier, Purchase
     Invoice) or run on own trucks (own driver and truck, driver settlement). Candidate: a Carrier record
     flagged "own fleet", execution type derived from the assigned carrier. Decide before carrier features.
   - Scope: core Vecto = broker, carrier (asset), shipper/3PL. Freight forwarding, intermodal, last-mile
     and 4PL become separate apps on the same core (e.g. `vecto_forwarding`), in line with the PHASE_SPEC
     backlog.
   - Reuse ERPNext/Frappe for organisation, contacts, addresses, payments, expenses, accounting, users,
     roles, workflow, notifications and reports (AGENTS.md §2).
   - Gaps to cover in the feature map: claims (OS&D), EDI, portals, regional compliance (ADR-0005),
     receiving tenders as a carrier; brokers do record carrier drivers and dispatch.
2. **Setup wizard (#74).** Vecto stages after ERPNext's company setup: business types, operating region
   (compliance, units, documents), load number prefix, first users and roles, "Load demo data?". The same
   steps as a "Vecto Setup" page for existing sites, where the wizard has already run.
3. **Demo data (#74).** A generator that follows the chosen business types and region, tags every record
   it creates, and a "Clear demo data" action that removes exactly those. Data, never fixtures (ADR-0006).
   The fictional set on the dev site (`DEMO-*` loads) is a prototype.

## Notes
- Brief numbers here and in `docs/GITHUB_PLAN.md` match (renumbered 2026-11-07).
- If task 0001 is already implemented, remove the `enable_mcp` field from Vecto Settings in task 0005 (Frappe's switch replaces it).
