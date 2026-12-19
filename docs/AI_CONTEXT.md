# Vecto — context for anyone joining

Read this first, then [`HANDOVER.md`](HANDOVER.md) for what's happening now. Implementation status follows [`HANDOVER.md`](HANDOVER.md) and the feature registry; plans are marked as planned.

## What Vecto is
An open-source Transportation Management System (TMS) built as a Frappe app (`vecto`) on **ERPNext v16**,
for freight brokers first, then carriers, shippers and 3PLs. It is **AI-native**: every business action is
one service function, exposed the same way to Desk, REST and AI agents over Frappe's built-in MCP server
(`/api/v2/mcp`), with a preview before every write and an audit row for every call.

## Product principles (stated by the maintainer, 2026-12-12)
- Open-source core (AGPL-3.0); customers own their data; self-hosting and no vendor or infrastructure lock-in.
- AI-native transportation management; MCP-enabled; API-first and extensible.
- Global architecture with country-specific localisation and regional compliance (ADR-0005).
- Customization-first and metadata-driven: upgrade-safe customisations, configurable vocabulary (ADR-0006),
  routine configuration without developers.
- Role-based permissions and interfaces.
- Optional, privacy-first product telemetry: default off; design pending.
- Independent logistics knowledge base for users and agents; repository initialized, content work on hold.
- Sustainable development: no overengineering (see [`AGENTS.md`](../AGENTS.md) §8).

## Stack
Frappe Framework and ERPNext **v16** (minimum Frappe 16.54), Python 3.14, MariaDB (10.6+ supported; CI uses
11.8), Redis, Node 24. SPA: Vue 3 + TypeScript + Frappe UI (ADR-0004); shell exists in `frontend/` (PRs #111–112 per handover).
CI on GitHub Actions: Lint, Server tests, Frontend, Attribution (all required on `develop` and `main`).

## Where we are
- **Stage:** milestone **M0 Foundation** complete and the v0.1.0 screens built. First release:
  **v0.1.0 Public Preview, 2026-12-17**; latest **v0.1.1, 2026-12-19** ([`RELEASES.md`](RELEASES.md)).
- **Built:** the SPA at `/vecto` (Home, Loads with list, report, Kanban and calendar, Customers, Carriers, Search
  Everything), tendering and dispatch, carrier compliance entered by hand, ERPNext invoices from loads, demo data, and 33
  audited tools for AI clients, on configurable statuses with the lifecycle service and guards on every path. Pages come
  from a Space (ADR-0010). Detail and evidence: [`FEATURE_REGISTRY.md`](FEATURE_REGISTRY.md).
- **Nobody runs Vecto in production yet**, but from v0.1.0 on, schema and data changes that existing sites need ship
  with a patch (AGENTS.md §4).

## Architecture in five lines
1. **One brain:** rules live only in `vecto/services/`; DocType controllers, `vecto/api/` methods and the UI are thin.
2. **ERPNext is the ledger:** reuse Customer, Supplier, Address, Contact, Item, UOM, Currency, invoices (ADR-0001).
3. **Tools:** `@frappe.whitelist` + `@vecto_tool` in `vecto/api/<noun>.py`; agents reach them through
   Frappe's `/api/v2/mcp` (ADR-0002, ADR-0007). Writes preview by default and need an idempotency key (ADR-0003).
4. **Configurable vocabulary:** statuses etc. are DocTypes; code uses fixed categories, never names (ADR-0006).
5. **Guards below every door:** status only via the lifecycle, append-only status log, fixed numbers, money
   lock at Billing, insert-only audit (ADR-0007 §6).

Full design: [`ARCHITECTURE.md`](ARCHITECTURE.md). Field-level spec and names: [`PHASE_SPEC.md`](PHASE_SPEC.md).

## Current priorities
1. Feedback and fixes for v0.1.x ([v0.1.0](releases/v0.1.0.md), [v0.1.1](releases/v0.1.1.md)).
2. The rest of the M1 broker flow: transition rules (#6), the in-app assistant (#10), FMCSA compliance (#54), rating,
   tracking and documents ([`IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md)).

Screens follow the Design canvas "Vecto UI foundation prototype", the source of truth for mockup UI.

## Constraints that bite
- Frappe/ERPNext **v16 only**. Never `naming_series` (series row lock deadlocks, ADR-0008).
- MariaDB 10.6 has no native `uuid` type: IDs are UUIDv7 text set in `autoname()` (ADR-0008).
- Load Order isn't submittable: never rely on docstatus for loads; the status category decides (ADR-0009).
- Frappe's `/api/v2/mcp` runs GET-only methods read-only and rolls back their writes; the audit row is written
  by a background job. `search_methods` only finds functions decorated with a literal `@frappe.whitelist`.
- Frappe permission hooks can only deny: returning `None` denies.
- Commits are by humans only; no agent attribution anywhere (AGENTS.md §1). Agents don't merge.

## Documentation map
| Need | File |
|---|---|
| Rules for all code and agents | [`AGENTS.md`](../AGENTS.md) |
| What's happening now, next steps | [`HANDOVER.md`](HANDOVER.md) |
| What exists, what's planned (with evidence) | [`FEATURE_REGISTRY.md`](FEATURE_REGISTRY.md) |
| Product scope by phase | [`FEATURE_MAP.md`](FEATURE_MAP.md) |
| Build order and briefs | [`IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md), [`tasks/`](tasks/) |
| Decisions | [`DECISION_LOG.md`](DECISION_LOG.md), [`adr/`](adr/) |
| Unresolved questions | [`OPEN_QUESTIONS.md`](OPEN_QUESTIONS.md) |
| Architecture, data model, names | [`ARCHITECTURE.md`](ARCHITECTURE.md), [`PHASE_SPEC.md`](PHASE_SPEC.md) |
| MCP, tools, chat UX | [`MCP_AND_CHAT.md`](MCP_AND_CHAT.md), [`CONNECT_AI_CLIENT.md`](CONNECT_AI_CLIENT.md) |
| API rules | [`API_STANDARDS.md`](API_STANDARDS.md) |
| Contributing, testing, review | [`CONTRIBUTING.md`](../CONTRIBUTING.md), [`REVIEW_CHECKLIST.md`](REVIEW_CHECKLIST.md) |
| Releases and changes | [`RELEASES.md`](RELEASES.md), [`CHANGELOG.md`](../CHANGELOG.md) |
| Security | [`SECURITY.md`](../SECURITY.md) |
| Brand | [`BRAND.md`](BRAND.md) |

Product strategy and planned governance: [`PRODUCT_STRATEGY.md`](PRODUCT_STRATEGY.md).
