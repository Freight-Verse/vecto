# AGENTS.md — rules for every coding agent in this repo

These rules apply to Claude Code, Cursor, Claude and any other agent. If a task brief conflicts with this file,
stop and ask; do not guess.

**Start here.** This file is the entry point for every agent and every human. Then read
[`docs/AI_CONTEXT.md`](docs/AI_CONTEXT.md) (what Vecto is, where it stands) and
[`docs/HANDOVER.md`](docs/HANDOVER.md) (what's happening now). The repository is the shared memory: don't rely
on any tool's private memory or past conversations. Tool-specific files (`CLAUDE.md`, `.cursor/rules/`) only
add what that tool needs.

## 1. Authorship and review (non-negotiable)
- Commits are authored by the human who drives the agent, in their own git identity. Agents are
  tools, not authors: they never appear as author, co-author or reviewer.
- Never add `Co-authored-by:`, `Reviewed-by:`, `Made-with:`, `Generated-by:` or any other
  attribution trailer to commits, PR titles or PR bodies. Never sign PRs with tool names or links.
- Never change `git config user.name` / `user.email`. Never request reviewers on a PR.
- Agents do not approve or merge. The maintainer (@anupamvs) merges with squash merge.

## 1a. Branches
- `develop` is the default and working branch. Every feature or fix branch starts from `develop`
  and its PR targets `develop`.
- `main` only receives releases: the maintainer merges `develop` into `main` when a version is cut.
  Never open a feature PR against `main`.

## 2. What we are building
- Frappe app name: `vecto`. Depends on `frappe` and `erpnext`. Target: **Frappe/ERPNext v16** only, minimum **16.54.0** (no v15 support).
- Reuse ERPNext masters; do not duplicate them: Customer, Supplier, Address, Contact, Item, UOM,
  Currency, Sales Invoice, Purchase Invoice, Payment Entry, Company, Cost Center.
- Every business capability is exposed through **one service function** and then adapted to
  REST, MCP and UI. See `docs/ARCHITECTURE.md` → "Layers".

## 3. Where code goes
```
vecto/
  vecto/ vecto_agent/ vecto_ai/ vecto_carrier/   # Frappe modules: DocTypes, pages, reports (§3a)
  services/             # business logic — the ONLY place rules live
  mcp/                  # tool registry + @vecto_tool decorator (MCP is served by Frappe, ADR-0007)
  api/                  # whitelisted methods = REST + MCP (via call_method) + chat tools (thin)
  integrations/         # outbound clients (load boards, tracking, LLM providers)
frontend/               # Vue 3 SPA (workspace + chat), served at /vecto
```

## 3a. Frappe modules
A module is a folder of DocTypes, pages and reports with a line in `vecto/modules.txt`. `services/`, `api/`, `mcp/`
and `ui/` are plain Python packages, not modules. `vecto/tests/test_modules.py` checks rules 1 to 4.

| Module | Folder | Holds | State |
|---|---|---|---|
| Vecto | `vecto/` | loads, tenders, trips, customers, masters, settings, Spaces and layouts | exists |
| Vecto Agent | `vecto_agent/` | tool-call audit and idempotency keys, shared by MCP and chat | exists |
| Vecto AI | `vecto_ai/` | chat: providers, models, suggested actions, conversations, usage | exists, no DocTypes yet |
| Vecto Carrier | `vecto_carrier/` | carriers, equipment, documents and compliance; later FMCSA checks, scorecards | exists |
| Vecto Facility | `vecto_facility/` | facilities (TMS Location): hours, appointment rules, contacts; later dock scheduling | exists |
| Vecto Dispatch | `vecto_dispatch/` | dispatch board, trips, truck posts; later rate confirmations | exists |
| Vecto Rating | `vecto_rating/` | rates, quotes, accessorials (charge codes) | exists |
| Vecto Tracking | `vecto_tracking/` | check calls, events, ETA, exceptions | exists |
| Vecto Billing | `vecto_billing/` | freight bills, carrier settlement, audit; invoices stay ERPNext's | exists |
| Vecto Claims | `vecto_claims/` | OS&D and cargo claims | planned |
| Vecto EDI | `vecto_edi/` | X12 204/990/214/210 and API connectors | planned |

1. **The name starts with "Vecto".** A site has one list of module names for all its apps: ERPNext already has an
   "EDI" module, and any app may have an "Agent" or "Billing".
2. **The folder is the name in snake_case**, with an `__init__.py`, and every record in it names that module.
3. **A child table lives in the module of a DocType that uses it.**
4. **No other folder holds DocTypes**, and no module is missing from `modules.txt`.
5. **One business area per module.** A DocType goes where people would look for it, not where it is first used. Shared
   masters and anything that fits no other module go in Vecto.
6. **Add a module with its first DocType**, in the task brief that needs it; don't add empty ones. A module outside this
   table needs a DECISION_LOG row first.
7. **Modules only organise.** Roles and DocType permissions control access, and business rules stay in `services/`.
8. **Moving a DocType or renaming a module** changes Python paths: update `hooks.py`, the JSON (`module`, `modified`) and
   imports. From v0.1.0 on, also add a patch that removes the old Module Def: migrate adds new ones but keeps old ones.

## 4. Hard rules
- Business rules live in `services/`. DocType controllers only call services and validate shape.
  MCP tools and REST endpoints contain **no business logic** — parse input, call service, shape output.
- Every service function checks permissions with `frappe.has_permission` / `frappe.get_list`
  (never `ignore_permissions=True` without a comment explaining why and an ADR reference).
- No raw SQL string concatenation. Use Query Builder (`frappe.qb`) or parameterised `frappe.db.sql`.
- Money: `Currency` fields + explicit currency; never floats for totals in Python — use `flt(x, precision)`.
- Time: store datetimes in system time zone as Frappe does; every Stop carries the facility time zone;
  appointment windows are displayed in the facility's local time.
- Weight/dimensions: always store value + UOM.
- State changes on a Load go through `services/load_lifecycle.py` only (see ARCHITECTURE §4).
- **Never hard-code status names or other configurable vocabulary** (modes, event types, reasons…).
  Rules use the fixed status *category*; everything users can rename lives in a DocType (ADR-0006).
- Writes that come from the chat/MCP path must support `dry_run=True` and accept an `idempotency_key`.
- Secrets: never in code or fixtures. Use Password fields on a Settings DocType or site_config.
- New DocTypes: add `track_changes`, UUIDv7 text IDs and configurable document numbers where needed (ADR-0008); never naming_series, and proper permissions
  per role (see roles in ARCHITECTURE).
- Before the first public release, dev sites may be reset without data patches; from v0.1.0 onward, patches are required for schema/data changes existing sites need. Fixtures only for config, never data.

## 5. Every PR must include
- Link to the issue and the task brief in `docs/tasks/`.
- Tests: `bench --site test_site run-tests --app vecto --module <module>` for services;
  MCP tool contract test for every new or changed tool.
- Updated docs when behaviour, tools, or the data model change (`docs/MCP_AND_CHAT.md` tool catalog).
- Scope: one PR per brief, or per brief part when a part is large. Soft cap about 1,500 changed lines, excluding
  tests, docs and generated DocType JSON; above that, split by layer (service and tools, then UI).
- No stacked PRs: every PR starts from `develop`, and the next one starts after the previous one is merged
  (squash merges make stacked branches conflict).

## 6. Private material
- `private/` (and `docs/private/`, `*.private.md`) holds internal notes from a separate private
  repository. Never copy, quote, link or summarise anything from it into this repo, issues or PRs.

## 7. When unsure
Stop, write the question in the PR description under "Open questions", and leave the
code path unimplemented rather than inventing behaviour.

## 8. How we work (agents and humans)
**Engineering principles.** Keep it simple: KISS, DRY and YAGNI, applied with judgement. Design for extension,
build only what is needed now. Reuse Frappe and ERPNext before adding code, dependencies or infrastructure.
Never trade away security, data integrity or reliability for simplicity. Challenge complexity and propose the
simpler option.

**Before work:** read the relevant docs and the existing code; check [`docs/DECISION_LOG.md`](docs/DECISION_LOG.md)
and the ADRs your change touches. Don't assume a planned feature exists: check
[`docs/FEATURE_REGISTRY.md`](docs/FEATURE_REGISTRY.md) and the code.

**While working:** keep facts, assumptions and proposals apart, and say which is which. Never silently override
an approved decision; raise the conflict instead. Notes from outside discussions are input, not decisions:
compare them with the docs, separate what was decided from suggestions, and ask about conflicts. Never expose
credentials, secrets or customer data.

**Review findings become rules:** when the same kind of review finding (Codex or human) comes back on a second PR,
add it to the scoped rules (`.claude/rules/` and `.cursor/rules/`, kept the same) and to the "Common misses" in
[`docs/REVIEW_CHECKLIST.md`](docs/REVIEW_CHECKLIST.md), in the PR that fixes it.

**Definition of done** (significant changes; skip for trivial ones):
1. Tests pass, and the results are reported.
2. [`docs/FEATURE_REGISTRY.md`](docs/FEATURE_REGISTRY.md) status updated, with evidence (code paths, tests).
3. Affected docs updated; a significant architecture decision gets an ADR, a smaller one a row in
   [`docs/DECISION_LOG.md`](docs/DECISION_LOG.md); new unresolved questions go to
   [`docs/OPEN_QUESTIONS.md`](docs/OPEN_QUESTIONS.md).
4. [`CHANGELOG.md`](CHANGELOG.md) → *Unreleased* updated for user-visible changes.
5. [`docs/HANDOVER.md`](docs/HANDOVER.md) updated when focus, blockers or next steps change.
