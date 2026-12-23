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

Vecto is in **early development**. The latest release is **v0.1.1**, fixes for the first release, v0.1.0 Public Preview
([release notes](docs/releases/v0.1.1.md), [v0.1.0](docs/releases/v0.1.0.md)): try it and tell us what's missing, but don't run production freight on it yet.

**In the Vecto app at `/vecto`:**
- **Home:** loads per stage, today's stops, and the loads and carriers that need attention.
- **Loads:** list, report, Kanban and calendar views; a form with stops, rates, margin and activity; status changes with
  a preview.
- **Tender and dispatch:** carrier options with margin and compliance, tenders with accept, reject and expiry, then
  driver, vehicle and trailer.
- **Customers:** contacts, addresses, credit used against the limit, and recent loads.
- **Carriers:** equipment, documents, and compliance entered by hand; a carrier in Review needs an override reason.
- **Invoices:** ERPNext Sales and Purchase Invoices created from a load.
- **Search Everything (⌘K):** any load, customer or carrier, plus common actions.
- **AI clients:** 33 tools over Frappe's MCP server, with previews before writes and an audit log.
- **Your setup:** load statuses, equipment types and other vocabulary are data you edit; layouts are saved per role and
  user.

Also in Desk: every record, TMS Settings, trips with trip sheets, and a read-only dispatch board.

**Not built yet:** the in-app AI assistant, FMCSA checks, quotes and rate cards, tracking, load documents, and the customer
and carrier portals. Every feature's status is in [`docs/FEATURE_REGISTRY.md`](docs/FEATURE_REGISTRY.md).

<p align="center">
  <img alt="Loads list in Vecto: load number, status, customer, origin, destination, dates and carrier, with page totals" src=".github/assets/screenshot-loads.png" width="100%">
</p>

<details>
<summary><b>More screenshots</b></summary>
<br>

**Home**: loads per stage, what needs attention, and today's stops.

<img alt="Home with load counts per status category, three items that need attention and today's pickups and deliveries" src=".github/assets/screenshot-home.png" width="100%">

**Tender and dispatch**: carriers for a load with the margin at their last offer and their compliance.

<img alt="Tender and Dispatch tab of a load: five carrier options with last offer, margin and compliance, and two tenders" src=".github/assets/screenshot-tender.png" width="100%">

**Search Everything**: any load, customer or carrier, from any screen.

<img alt="Search Everything over the Loads list, with loads and a customer that match the word northwind" src=".github/assets/screenshot-search.png" width="100%">

<sub>Screenshots use made-up demo data.</sub>
</details>

## Install

**Requirements:** a [Frappe bench](https://github.com/frappe/bench) on
**Frappe v16.54+** with **ERPNext v16**, Python 3.14, Node 24, MariaDB.

```bash
cd ~/frappe-bench
bench get-app erpnext --branch version-16      # skip if already installed
bench get-app https://github.com/Freight-Verse/vecto --branch main   # main only receives releases
bench --site your-site.localhost install-app erpnext vecto
bench --site your-site.localhost migrate
```

Start the bench with `bench start`, then:
1. On a new site, open `http://your-site.localhost:8000/app`, sign in as Administrator and finish the setup wizard.
2. Optional: load a fictional US brokerage with 30 loads: `bench --site your-site.localhost vecto-demo load`
   (`clear` removes it again).
3. Open `http://your-site.localhost:8000/vecto`.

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
| **M0 Foundation** *(done)* | App skeleton, load data model, configurable lifecycle, CI, tool registry, MCP methods, SPA shell |
| **M1 MVP broker flow** *(now)* | Quote → load → tender → dispatch → track → POD → invoice, by form, chat and MCP; FMCSA carrier compliance (US) |
| **M2 Scale & automation** | Customer and carrier portals, EDI (X12/EDIFACT), load boards, ELD/GPS tracking, freight bill audit, analytics |
| **M3 Advanced** | Specialist background agents, LTL and intermodal, claims, large migration imports |

The full feature list is in [`docs/FEATURE_MAP.md`](docs/FEATURE_MAP.md). Regions: United States first,
then [Canada](https://github.com/Freight-Verse/vecto/issues/244), [Mexico](https://github.com/Freight-Verse/vecto/issues/245), [India](https://github.com/Freight-Verse/vecto/issues/246) and Europe/UK: compliance, border and tax documents, taxes and
languages for each.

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
Every PR runs **Lint**, **Server tests**, **Frontend** and **Attribution**; all four must pass.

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
  Built by <a href="https://github.com/Freight-Verse">FreightVerse</a> on <a href="https://github.com/frappe/frappe">Frappe</a> and <a href="https://github.com/frappe/erpnext">ERPNext</a>.
</div>
