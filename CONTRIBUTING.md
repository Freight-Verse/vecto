# Contributing to Vecto

Thank you for helping build Vecto, the open-source TMS on Frappe and ERPNext. This guide explains how to
propose a change, set up a development environment, and get a pull request merged.

**Contents:** [Ground rules](#ground-rules) · [Ways to contribute](#ways-to-contribute) ·
[Development setup](#development-setup) · [Making a change](#making-a-change) ·
[Coding standards](#coding-standards) · [Testing](#testing) · [Commits and branches](#commits-and-branches) ·
[Pull requests](#pull-requests) · [Review and merge](#review-and-merge) · [AI coding tools](#ai-coding-tools) ·
[Licensing of contributions](#licensing-of-contributions)

---

## Ground rules

- [`AGENTS.md`](AGENTS.md) holds the hard rules for all code in this repo. They apply to people as much as to
  coding agents. Read it before your first PR.
- Be respectful. Participation is governed by the [Code of Conduct](CODE_OF_CONDUCT.md).
- **Security problems are never reported in public issues.** Follow [`SECURITY.md`](SECURITY.md).
- Vecto targets **Frappe and ERPNext v16 only** (Frappe ≥ 16.54). Changes for v15 are not accepted.

## Ways to contribute

| You want to… | Do this |
|---|---|
| Report a bug | Open an issue with the **Bug** template: what happened, what you expected, steps (site, role, record), and where it came from (form, chat, MCP client, integration). |
| Request a feature | Open an issue with the **Feature** template: user story, acceptance criteria, and whether it must work from chat. |
| Pick up work | Look for [`good first issue`](../../labels/good%20first%20issue), [`help wanted`](../../labels/help%20wanted) or [`agent:ready`](../../labels/agent%3Aready). Comment on the issue before you start so work isn't duplicated. |
| Improve docs | Docs PRs are welcome at any time; small fixes don't need an issue. |
| Ask a question | Open an issue. Search first; the answer may be in [`docs/`](docs/). |

### From idea to code

Larger changes follow a fixed path so design is settled before code is written:

1. **Issue**: the problem and acceptance criteria.
2. **ADR** in [`docs/adr/`](docs/adr/), only when the change makes or changes a design decision
   (stack, data ownership, security model, a new integration pattern). The maintainer accepts or rejects it.
3. **Task brief** in [`docs/tasks/`](docs/tasks/) from [`TEMPLATE.md`](docs/tasks/TEMPLATE.md): scope, out of
   scope, DocType changes, service signatures, API methods, acceptance criteria and tests.
4. **One PR per brief.**

Bug fixes and small, self-contained changes can go straight from issue to PR.

## Development setup

### Prerequisites

| Tool | Version |
|---|---|
| Python | 3.14 |
| Node.js | 24 or later |
| MariaDB | 11.8 (what Frappe v16 CI uses) |
| Redis | 7 or later |
| [Frappe bench](https://github.com/frappe/bench) | latest |

### Install

```bash
# 1. A v16 bench (skip if you already have one)
bench init --frappe-branch version-16 frappe-bench
cd frappe-bench

# 2. ERPNext and Vecto (use your fork's URL for Vecto)
bench get-app erpnext --branch version-16
bench get-app https://github.com/<you>/vecto --branch develop

# 3. A development site
bench new-site vecto.localhost
bench --site vecto.localhost install-app erpnext vecto
bench --site vecto.localhost set-config developer_mode 1
bench --site vecto.localhost set-config allow_tests true
bench use vecto.localhost

# 4. Run it
bench start
```

Open `http://vecto.localhost:8000/app/vecto`.

### Tooling

```bash
cd apps/vecto
git remote add upstream https://github.com/Freight-Verse/vecto
pre-commit install          # ruff, ruff-format, eslint, prettier and basic file checks on every commit
```

### Repository layout

Code goes where [`AGENTS.md` §3](AGENTS.md#3-where-code-goes) says. In short:

| Path | Contains |
|---|---|
| `vecto/services/` | Business logic. **The only place rules live.** |
| `vecto/api/` | Whitelisted methods: thin adapters used by REST, MCP and the UI |
| `vecto/mcp/` | The `@vecto_tool` registry (MCP itself is served by Frappe's `/api/v2/mcp`, ADR-0007) |
| `vecto/<module>/doctype/` | DocTypes and their controllers (shape validation only); module rules in [`AGENTS.md` §3a](AGENTS.md#3a-frappe-modules) |
| `vecto/patches/` | Migrations for existing sites |
| `frontend/` | The Vue 3 SPA served at `/vecto` (from M0) |
| `docs/` | Architecture, ADRs, task briefs, specs |

## Making a change

1. Sync and branch from `develop`:
   ```bash
   git fetch upstream
   git switch -c feat/0003-load-lifecycle upstream/develop
   ```
2. Make the change, with tests and docs (see below).
3. Run the checks locally: lint, format and tests.
4. Push to your fork and open a PR **against `develop`**. Never against `main`.

## Coding standards

The authoritative rules are [`AGENTS.md` §4](AGENTS.md#4-hard-rules) and the coding rules in
[`docs/PHASE_SPEC.md`](docs/PHASE_SPEC.md#coding-rules). The ones reviewers check most often:

- **One service, many adapters.** Each capability is one function in `vecto/services/`. Controllers, API
  methods and MCP tools parse input, call the service and shape the output. Nothing more.
- **Permissions in services.** Use `frappe.has_permission` / `frappe.get_list`. `ignore_permissions=True`
  needs a comment that explains why and references an ADR.
- **No hard-coded vocabulary.** Never compare status names, modes, event types or reasons. Rules use the
  fixed status *category*; user-renamable values live in DocTypes (ADR-0006).
- **Load status changes** go through `vecto/services/load_lifecycle.py` only.
- **Writes from chat or MCP** support `dry_run` and an `idempotency_key`. Errors callers act on are
  `{code, message, hint}`.
- **Money** uses `Currency` fields with an explicit currency, and `flt(x, precision)` in Python. Never raw floats.
- **Time and units:** datetimes in system time zone, stops carry the location's time zone; weights and
  dimensions are stored as value + UOM.
- **SQL:** Query Builder (`frappe.qb`) or parameterised `frappe.db.sql`. Never string concatenation.
- **Secrets** go in Password fields or `site_config.json`. Never in code or fixtures.
- **Reuse ERPNext masters** (Customer, Supplier, Address, Contact, Item, UOM, Currency, invoices, Company,
  Cost Center). Don't duplicate them.
- **Schema changes** come with a patch in `vecto/patches/` so existing sites migrate. Fixtures are for
  configuration (roles, workspace) only, never for data users edit.
- **New DocTypes** have `track_changes`, a naming series or meaningful autoname, and per-role permissions.
- **Labels** use Title Case; user-facing strings are wrapped in `_()`.
- **Style:** tabs, lines ≤ 110 characters, enforced by ruff. Don't fight the formatter.

### Names: issues vs code

Older issues and docs say **Load, Customer, Facility, Vecto Settings**. The code uses **Load Order, Shipper,
TMS Location, TMS Settings**. Always use the code names. The full table is the
[Name Mapping in `docs/PHASE_SPEC.md`](docs/PHASE_SPEC.md#name-mapping-main-plan--this-repo).

## Testing

```bash
# from the bench root
bench --site vecto.localhost run-tests --app vecto                  # everything
bench --site vecto.localhost run-tests --app vecto --module vecto   # one module

# from apps/vecto
ruff check vecto
ruff format --check vecto
```

Every PR that changes behaviour adds or updates tests:

- **Service functions:** happy path, permission denied, invalid input, and idempotent replay for writes.
- **API / MCP methods:** a contract test for every new or changed method: input schema, dry-run vs commit,
  and error shape.
- **Load lifecycle:** every allowed transition and at least one illegal transition per state.
- **Patches:** run `bench --site vecto.localhost migrate` on a site with existing data.
- Tests are deterministic: freeze time, no real network calls (mock `vecto/integrations/`).

Paste the test summary into the PR description.

## Commits and branches

### Branches

| Work | Branch name |
|---|---|
| Implements a task brief | `feat/NNNN-<slug>` (brief number), e.g. `feat/0004-ci` |
| Feature or fix without a brief | `feat/<issue>-<slug>` or `fix/<issue>-<slug>` |
| Docs only | `docs/<slug>` |
| Tooling, CI, dependencies | `chore/<slug>` |

`develop` is the working branch. `main` only receives releases from `develop`.

### Commit messages

Use [Conventional Commits](https://www.conventionalcommits.org/) with a scope:

```
feat(load): reject direct status edits outside the lifecycle service
fix(tender): keep the first accepted carrier on double accept
docs(readme): add dispatch board screenshot
test(lifecycle): cover the Cancelled to Billing path
chore(ci): run migrate on a fresh site
```

- Types: `feat`, `fix`, `docs`, `test`, `refactor`, `perf`, `chore`, `brand`.
- Imperative mood, lower case, no trailing period, ≤ 72 characters in the subject.
- Keep DocType schema JSON and controller logic in separate commits when both change.
- **No attribution trailers** (see [AI coding tools](#ai-coding-tools)).

## Pull requests

Open the PR with the [template](.github/pull_request_template.md) and fill in every section.

A PR is ready for review when:

- [ ] It targets `develop` and links the issue (`Closes #N`) and the task brief, if any.
- [ ] It does one thing: one brief, or one brief part. Soft cap **about 1,500 changed lines** excluding tests, docs and
  generated DocType JSON; above that, split by layer (service and tools, then UI). Start from `develop`; don't stack PRs.
- [ ] Business logic is only in `vecto/services/`; permissions are enforced there.
- [ ] Tests are added or updated, and the test summary is in the description.
- [ ] Docs are updated where behaviour, tools or the data model changed. New or changed tools get a row in
      the tool catalog in [`docs/MCP_AND_CHAT.md`](docs/MCP_AND_CHAT.md).
- [ ] Schema or data changes include a patch.
- [ ] Anything out of scope or undecided is listed under **Open questions**, not built.
- [ ] Commits are in your own git identity with no attribution trailers.

Keep the PR as a draft until all of the above hold.

## Review and merge

1. **Checks.** Every PR runs **Lint** (ruff check and format), **Server tests** (fresh site with ERPNext and
   Vecto, `migrate`, `run-tests`) and **Attribution**. All three must pass before review.
2. **Review.** The maintainer reviews against [`docs/REVIEW_CHECKLIST.md`](docs/REVIEW_CHECKLIST.md).
   Blocking items must be fixed before merge; non-blocking comments are suggestions.
3. **Changes.** Push new commits to the same branch. Don't force-push after review starts unless asked.
4. **Merge.** The maintainer (@anupamvs) **squash-merges** into `develop`. Your PR title becomes the commit
   subject, so write it as a Conventional Commit.

Don't request reviewers or assign people; the maintainer triages every PR.

## AI coding tools

AI coding tools (Claude Code, Cursor, Copilot and others) are welcome, under the same rules as everyone else:

- **You are the author** and you are responsible for every line. Read and understand the code before you
  open the PR, and be ready to explain it in review.
- **Commit in your own git identity.** Agents never appear as author, co-author or reviewer.
- **No attribution trailers:** no `Co-authored-by:`, `Reviewed-by:`, `Made-with:`, `Generated-by:` or similar,
  and no tool links or signatures in PR titles or bodies. Turn off your tool's commit and PR attribution
  setting ([how](docs/AGENT_WORKFLOW.md#authorship-and-reviewers--humans-only)). The **Attribution**
  check rejects them.
- Agents read [`AGENTS.md`](AGENTS.md); Claude Code also reads [`CLAUDE.md`](CLAUDE.md) and
  [`.claude/rules/`](.claude/rules/), and Cursor reads [`.cursor/rules/`](.cursor/rules/).
- Never paste secrets, customer data or private material into prompts.

## Licensing of contributions

Vecto is licensed under [AGPL-3.0](LICENSE). By submitting a contribution you agree that it is licensed under
the same terms, and you confirm that you have the right to submit it: it is your own work, or you have
permission to contribute it under AGPL-3.0.

Don't submit code copied from sources whose licence is incompatible with AGPL-3.0, and don't include
proprietary material, customer data or anything from a private repository.
