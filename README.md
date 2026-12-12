<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/vecto-readme-header-dark.svg">
    <img alt="Vecto — the open-source TMS, built on Frappe and ERPNext" src=".github/assets/vecto-readme-header-light.svg" width="420">
  </picture>

  <h3>The open-source Transportation Management System you can run by form, by API, or by conversation.</h3>

  <p>
    <a href="LICENSE"><img alt="License: AGPL-3.0" src="https://img.shields.io/badge/license-AGPL--3.0-blue.svg"></a>
    <a href="https://github.com/Freight-Verse/vecto/actions/workflows/ci.yml?query=branch%3Adevelop"><img alt="CI" src="https://github.com/Freight-Verse/vecto/actions/workflows/ci.yml/badge.svg?branch=develop"></a>
    <img alt="Frappe v16" src="https://img.shields.io/badge/Frappe-v16.54%2B-0089FF.svg">
    <img alt="ERPNext v16" src="https://img.shields.io/badge/ERPNext-v16-0089FF.svg">
    <img alt="Python 3.14" src="https://img.shields.io/badge/python-3.14-3776AB.svg">
    <img alt="Status: early development" src="https://img.shields.io/badge/status-early%20development-orange.svg">
  </p>

  <p>
    <a href="#what-works-today">What works today</a> ·
    <a href="#install">Install</a> ·
    <a href="#how-it-is-built">Architecture</a> ·
    <a href="#roadmap">Roadmap</a> ·
    <a href="CONTRIBUTING.md">Contributing</a>
  </p>
</div>

---

**Vecto** is a TMS for freight brokers, 3PLs, carriers and shippers. It runs as a Frappe app on top of
**ERPNext**, so loads, carriers and rates sit next to the customers, suppliers, invoices and general ledger
you already keep there. No second database, no sync jobs, no export to accounting.

It is built **AI-native, not AI-added**: every business action is one service function, exposed the same
way to the Desk UI, the REST API and AI agents over MCP. An agent in Claude, ChatGPT or Vecto's own chat
can search loads, tender a carrier or move a load, with the same permissions, the same rules and an
audit trail, and always with a preview before anything is written.

## Why Vecto

| | |
|---|---|
| **One ledger** | Shippers link to ERPNext Customers, carriers to Suppliers. Billing becomes Sales and Purchase Invoices in your books, with margin per load. |
| **Your vocabulary** | Statuses, modes, equipment types and reasons are data you rename and extend. The code only knows fixed categories, so your changes never break a rule. |
| **Agents as first-class users** | Every action is an MCP tool through Frappe's built-in `/api/v2/mcp` server. Writes preview first, take an idempotency key, and log every call. |
| **Forms stay first-class** | Everything an agent can do, a person can do by hand. Chat is the faster path, never the only one. |
| **Open and yours** | AGPL-3.0. Self-host it, extend it, read every rule. No per-load fees, no black box. |

## What works today

Vecto is in **early development** (milestone M0 / Phase 2). It is not production-ready yet.

**Built on `develop`:**
- **Masters:** Shipper (linked to ERPNext Customer), Carrier (linked to Supplier) with equipment types,
  TMS Location, Commodity, TMS Driver, TMS Vehicle, TMS Settings.
- **Load Order:** multi-stop loads, commodities, sell/buy rates, fuel surcharge, accessorials,
  automatic totals and margin, status history.
- **Configurable statuses:** Load Status is a master you edit; colours drive the board.
- **Tendering:** offer a load to a carrier, accept or reject, automatic expiry of pending tenders.
- **Trips:** driver and vehicle trips with a trip sheet and total miles.
- **Dispatch board:** a Kanban view of loads by status in Desk (`/app/dispatch`).
- **Roles:** TMS Admin, Dispatcher, Carrier Manager, TMS Finance, plus portal roles for shippers and carriers.

<p align="center">
  <img alt="Dispatch board: loads in Kanban columns by status, each card showing shipper, lane and carrier" src=".github/assets/screenshot-dispatch-board.png" width="100%">
  <br><sub>Dispatch board in Desk. Columns are your Load Statuses.</sub>
</p>

<details>
<summary><b>More screenshots</b></summary>
<br>

**Load Orders**: filter by status, shipper, load type, dispatcher or carrier.

<img alt="Load Order list with shipper, status, pickup date, origin and destination columns" src=".github/assets/screenshot-load-order-list.png" width="100%">

**Load Order form**: status, shipper, dates, freight and lane, then stops, carrier, rates and margin below.

<img alt="Load Order form showing status, shipper, load type, dates, commodity and lane" src=".github/assets/screenshot-load-order-form.png" width="100%">

<sub>Screenshots use made-up demo data on Desk. The Vecto SPA at `/vecto` comes with M0.</sub>
</details>

**In progress (M0):** status categories and the lifecycle service, CI, the `@vecto_tool` registry and
first MCP methods, dry-run/idempotency for writes, and the Vue SPA at `/vecto`. Progress is tracked in the
[M0 milestone](../../milestone/1) and in [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md).

## Install

**Requirements:** a [Frappe bench](https://docs.frappe.io/framework/user/en/installation) on
**Frappe v16.54+** with **ERPNext v16**, Python 3.14, Node 24, MariaDB.

```bash
cd ~/frappe-bench
bench get-app erpnext --branch version-16      # skip if already installed
bench get-app https://github.com/Freight-Verse/vecto
bench --site your-site.localhost install-app erpnext vecto
bench --site your-site.localhost migrate
```

Open `http://your-site.localhost:8000/app/vecto` and sign in. The Vecto workspace links to the masters
and TMS Settings; Load Orders are at `/app/load-order` and the dispatch board at `/app/dispatch`.

> A one-command Docker setup is planned ([#69](../../issues/69)).

### Connect an AI client

Frappe v16 serves an MCP endpoint at `https://<your-site>/api/v2/mcp`. Turn on **System Settings → AI Agents →
Enable MCP**, then add the URL to Claude Desktop, Claude Code or any MCP client and sign in with OAuth or an
API key. The agent acts as that user, finds Vecto methods with `search_methods`, previews every write before
committing, and every call is audited. Full steps: [`docs/CONNECT_AI_CLIENT.md`](docs/CONNECT_AI_CLIENT.md).

```bash
claude mcp add --transport http vecto https://<your-site>/api/v2/mcp
```

## How it is built

```mermaid
flowchart LR
    subgraph Clients
        D[Desk forms<br/>& dispatch board]
        S[Vecto SPA + chat<br/>/vecto]
        R[REST clients<br/>& integrations]
        A[AI agents<br/>Claude · ChatGPT · others]
    end
    D --> API
    S --> API
    R --> API
    A -->|/api/v2/mcp| API
    API["vecto.api.* — thin adapters<br/>parse · call · shape"] --> SVC
    SVC["vecto/services — the only place rules live<br/>permissions · lifecycle · rating · billing"] --> DB[(Frappe + ERPNext<br/>DocTypes & ledger)]
```

- **One brain.** A capability is written once in `vecto/services/` and adapted to every channel.
  Controllers, REST methods and MCP tools hold no business logic.
- **Lifecycle by category.** Load statuses map to fixed categories
  (`Draft → Planning → Tendering → Covered → Dispatched → In Transit → Delivered → Billing → Closed`, plus `Cancelled`).
  All status changes go through one service that enforces the category guards.
- **Confirm before write.** Agent and chat writes default to a dry-run preview and accept an idempotency key.
- **ERPNext is the ledger.** Customer, Supplier, Address, Contact, Item, UOM, Currency and invoices are reused, never copied.

Read more in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) and the decisions in [`docs/adr/`](docs/adr/).

## Roadmap

| Milestone | What you get |
|---|---|
| **M0 Foundation** *(now)* | App skeleton, load data model, configurable lifecycle, CI, tool registry, MCP methods, SPA shell |
| **M1 MVP broker flow** | Quote → load → tender → dispatch → track → POD → invoice, by form, chat and MCP; FMCSA carrier compliance (US) |
| **M2 Scale & automation** | Customer and carrier portals, EDI (X12/EDIFACT), load boards, ELD/GPS tracking, freight bill audit, analytics |
| **M3 Advanced** | Specialist background agents, LTL and intermodal, claims, large migration imports |

The full feature list is in [`docs/FEATURE_MAP.md`](docs/FEATURE_MAP.md). Regions: United States first,
then Canada, Mexico, India and Europe/UK through regional compliance adapters.

## Development

```bash
cd ~/frappe-bench/apps/vecto
pre-commit install                                   # ruff, prettier, basic checks on commit

bench --site your-site.localhost set-config allow_tests true
bench --site your-site.localhost run-tests --app vecto
```

**Run the CI checks locally** before you push (CI uses ruff 0.14.10, the same version as Frappe v16):

```bash
pip install ruff==0.14.10 pytest
ruff check vecto .github/scripts && ruff format --check vecto .github/scripts
pytest -q .github/scripts                            # attribution check unit tests
bench --site your-site.localhost migrate             # what CI runs on a fresh site
```

CI tracks the latest Frappe and ERPNext `version-16` branches, so upstream breakage shows up early.
Every PR runs **Lint**, **Server tests** and **Attribution**; all three must pass.

**The SPA** (`frontend/`, Vue 3 + Frappe UI) is served at `/vecto`. Needs Node 24:

```bash
cd ~/frappe-bench/apps/vecto/frontend
yarn install
yarn dev        # http://<your-site>:8086/vecto, proxied to the bench web server
yarn build      # writes vecto/public/frontend and vecto/www/vecto.html (both gitignored)
yarn lint && yarn format && yarn typecheck && yarn test
```
`bench build --app vecto` runs the same build on deploy.

Work happens on `develop`; `main` only receives releases. Each change starts from a task brief in
[`docs/tasks/`](docs/tasks/) and lands as one small, squash-merged PR.

### For contributors and coding agents

| Start here | What it is |
|---|---|
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | How to propose and build a change, with or without AI tools |
| [`AGENTS.md`](AGENTS.md) | Entry point and hard rules for every agent and human |
| [`docs/AI_CONTEXT.md`](docs/AI_CONTEXT.md) | Vecto in one page: product, stack, stage, priorities, doc map |
| [`docs/HANDOVER.md`](docs/HANDOVER.md) | What's happening now and what's next |
| [`docs/FEATURE_REGISTRY.md`](docs/FEATURE_REGISTRY.md) | Every feature's real status, with evidence |
| [`docs/DECISION_LOG.md`](docs/DECISION_LOG.md) | ADR index and smaller decisions |
| [`CHANGELOG.md`](CHANGELOG.md) | What changed, release by release |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Layers, data model, lifecycle, roles |
| [`docs/PHASE_SPEC.md`](docs/PHASE_SPEC.md) | DocType names and field specs; known gaps |
| [`docs/MCP_AND_CHAT.md`](docs/MCP_AND_CHAT.md) | Tool contract rules, tool catalog, chat UX |
| [`docs/API_STANDARDS.md`](docs/API_STANDARDS.md) | REST, MCP and webhook conventions |
| [`docs/REVIEW_CHECKLIST.md`](docs/REVIEW_CHECKLIST.md) | What every PR is reviewed against |
| [`docs/adr/`](docs/adr/) | Why things are the way they are |

## Community

- **Questions, bugs and ideas:** open an [issue](../../issues/new/choose).
- **Security:** report vulnerabilities privately, see [`SECURITY.md`](SECURITY.md).
- **Code of conduct:** [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md).

## License

[AGPL-3.0](LICENSE). Compatible with ERPNext (GPL-3.0). If you run a modified Vecto as a service, you
share your changes.

<br>
<div align="center">
  Built by <a href="https://github.com/Freight-Verse">FreightVerse</a> on <a href="https://frappe.io/framework">Frappe</a> and <a href="https://frappe.io/erpnext">ERPNext</a>.
</div>
