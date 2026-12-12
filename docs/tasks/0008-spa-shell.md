# Task 0008: SPA shell and design system at `/vecto`
Issue: #9 · Branch: `feat/0008-spa-shell` · Phase: M0 · Module: UI (`frontend/`)
Depends on: 0005–0007 merged (tools and guards); ADR-0004 (accepted).

## Goal
A signed-in Desk user opens `/vecto` and gets Vecto's own app: brand tokens in light and dark, the three-region
layout (navigation · workspace · chat panel), routing, and two working screens on the existing tools: a load
list and a load page with a preview-then-confirm status change. Everything later (chat, carriers, rating,
layouts in 0009) plugs into this shell.

## In scope
- `frontend/`: Vue 3 + TypeScript + Vite + **Frappe UI 1.x (pinned)** with its Tailwind preset (ADR-0004).
- Build into `vecto/public/frontend/`; page `vecto/www/vecto.html` + `website_route_rules` so `/vecto/*` serves the SPA.
- Session: Frappe login (cookie). Guests are redirected to `/login?redirect-to=/vecto`. Users without Desk access
  see "no access" (portals come later).
- Boot: `vecto.api.session.boot` (GET, `@vecto_tool(read_only=True)`): user, full name, roles, CSRF token,
  site name, Vecto version, date/time formats, default currency, number formats.
- **Design tokens** from `docs/BRAND.md` as CSS variables (light and dark) mapped onto Frappe UI's Tailwind preset;
  Inter and JetBrains Mono; theme follows the OS with a manual toggle stored in `localStorage`.
- **Layout regions** with stable IDs: `nav`, `workspace`, `chat`. Left nav (collapsible), top bar (search box
  placeholder, theme toggle, user menu, "Open Desk" link), centre workspace (router view), right chat panel
  (collapsible, full-screen toggle) showing an empty state until the chat epic.
- **Routes**
  - `/vecto` → Home: counts per status category (from `vecto.api.load.search`) linking to the list.
  - `/vecto/loads` → load list: search box, category filter, cursor paging, columns load number, status
    badge (Load Status colour), shipper, lane, pickup date, carrier.
  - `/vecto/loads/:ref` → load page: summary from `vecto.api.load.get` (accepts load number or ID), stops,
    totals, recent status history; **Change Status**: `allowed_transitions` → `transition` with `dry_run`
    → confirm card showing the preview (`preview.changes`) → commit with a fresh idempotency key.
  - Unknown route → not-found page.
- Shared states: loading skeletons, empty states, error states that show `{code, message, hint}`.
- Keyboard: `⌘K` / `Ctrl+K` focuses the search box (the command palette itself comes with chat).
- Responsive down to tablet width (1024 px); keyboard-accessible; WCAG AA contrast (tokens are already checked).
- CI: a **Frontend** job: `yarn install --frozen-lockfile`, ESLint, Prettier check, `vue-tsc --noEmit`, `vite build`.
  Add it as a required check after the first green run.
- README: how to run the SPA in development (`yarn dev` against the bench) and build it.

## Out of scope (do NOT build)
- Chat backend or UI beyond the empty panel (M1 chat epic); command palette.
- Saving layouts per role or user (brief 0009); the shell only fixes region IDs and a `LayoutState` type.
- Screens for carriers, tenders, trips, rating, billing (their M1 epics).
- Portals and mobile (M2). Offline support. i18n beyond wrapping strings with Frappe UI's translation helper.
- New backend business logic: the SPA only calls existing `vecto.api.*` methods and the boot method.

## Design notes
- **Frappe UI data layer** (`createResource` / `useCall`) for every call; one `api.ts` wrapper maps
  `{ok: false, errors}` and Frappe exceptions to a typed error the UI renders.
- **No business rules in the SPA:** allowed statuses, previews and errors come from the server.
- **Region contract for 0009:** `type LayoutState = { nav: { collapsed: boolean }, chat: { open: boolean,
  fullScreen: boolean }, pages: Record<string, unknown> }`, kept in a Pinia store with local defaults only.
  0009 persists it per role and user.
- **Folder layout:** `frontend/src/{main.ts, router.ts, api.ts, stores/, layouts/AppShell.vue, components/,
  pages/{Home,Loads,LoadPage,NotFound}.vue, styles/tokens.css}`.
- **Assets:** Vite `base: "/assets/vecto/frontend/"`; the www page injects `csrf_token` and boot data like
  Frappe's own SPAs (CRM, Helpdesk).

## Acceptance criteria
- [ ] Guest visiting `/vecto/loads` lands on login and comes back after signing in.
- [ ] Desk user sees the shell in light and dark; the theme toggle persists across reloads.
- [ ] Load list searches by load number, PO and shipper name; category filter and next page work; badges use the
      Load Status colour.
- [ ] `/vecto/loads/L-00042` opens that load; Change Status shows only allowed statuses, previews, and commits once
      (a double click doesn't create two changes); errors show their message and hint.
- [ ] Nav and chat panel collapse; chat shows its empty state; `⌘K` focuses search.
- [ ] Frontend CI job passes (lint, type check, build); server tests still pass.
- [ ] Usable at 1024 px width; all controls reachable by keyboard.

## Tests to write
- `vecto/tests/test_session_boot.py`: boot output shape; guest denied.
- Frontend: Vitest unit tests for `api.ts` error mapping and the status-change flow (mocked calls).
- Manual check on the dev site with the demo data, screenshots in the PR (light and dark).

## Notes for the implementer
- Look at Frappe CRM / Helpdesk for the www page + Vite + Frappe UI wiring; copy the pattern, not their code.
- Pin exact versions of Frappe UI, Vue, Vite and TypeScript; commit `yarn.lock`.
- Diff budget: generated lockfile and built assets don't count; built assets are **not committed** (built in CI
  and by `bench build`). If source exceeds ~400 lines, split: (1) shell, tokens, routing, boot, CI job;
  (2) load list and load page.

## Open questions (Anupam)
- Home: is "counts per status category" the right first view, or a "my loads today" list?
- Should `/vecto` replace the Desk workspace as the default landing page for TMS roles now, or only after M1?
- Package manager: yarn (Frappe's default) is assumed.
