# Handover

What's happening now. Keep it short and current; Git history is the record of the past.
**Updated:** 2026-12-16 · `develop` at `90e7cc8` · CI green.

## Status
M0 Foundation: complete. No release yet; target v0.1.0 Public Preview on 2027-01-01.

## Focus now
1. Build the load module in order: 0014 data → 0012 list → 0013 form → 0015 views. Later briefs from the
   canvas: Home (22), New Load (39–40), Search Everything (48), Saved Views.
2. v0.1.0 (2027-01-01) is the foundation only (Q7 decided): finish the load screens; then the next briefs
   (tender fixes, transition rows, skeleton cleanup).

## Recently completed (merged to `develop`)
| PR | What |
|---|---|
| #127–#128 | Load list table, Column Settings, toolbar with filters, sort, group by and refresh (0012 parts 2, 3) |
| #124–#126 | Briefs 0012–0015; load data (0014); load search for the canvas list (0012 part 1) |
| #123 | Sidebar workspace menu and notifications bell (0011) |
| #121–#122 | Shell rebuilt to the Design canvas (0010); Frappe links point to GitHub |
| #120 | Brief 0010: rebuild the SPA shell to the Design canvas |
| #119 | Title Case labels, tablet widths, sparkle and lock icons, doc fixes; shell to be rebuilt by 0010 |
| #116–#118 | UI decisions (assistant styling, Title Case, canvas as UI source, tablet), `vecto-ui-component` skill, Vecto AI decisions and module |
| #113–#114 | Per-role/per-user SPA layouts: Vecto Layout, locks, reset (0009) |
| #111–#112 | SPA at `/vecto`: shell, tokens, Home, load list, load page with Change Status (0008) |
| #107–#109 | Shared project memory docs (ADR-0008 accepted); status badge, single workspace source, Frappe range; brief 0008 |
| #106 | Guards on every path (append-only status log, fixed numbers, money lock at Billing), default Agent Instructions, `CONNECT_AI_CLIENT.md` |
| #103 | UUIDv7 record IDs and configurable document numbers from DB sequences (ADR-0008, accepted) |
| #102 | Write-tool framework: idempotency store, write contract in `@vecto_tool`, previews |
| #98–#100 | `@vecto_tool` registry, Vecto Tool Call audit, `vecto.api.load.search` / `get` |
| #94–#96 | Status categories, lifecycle service, transition API, Change Status button |
| #93 | CI (Lint, Server tests, Attribution) and branch protection |
| #89–#92, #97, #101, #105 | Briefs 0003–0007, 0009; README, CONTRIBUTING |

## In progress
- Brief 0021 Customers, stacked PRs to merge in order: #168 (service and credit) → #169 (create and edit) →
  #170 (Customers list) → #171 (Customer Form, credit warnings on loads). CI runs on each once its base is
  `develop`. Next: brief 0022 Carriers; ADR-0010 implementation briefs (the maintainer writes them).
- Load module to the Design canvas (boards 01–14): list (0012), Load Form (0013), Report and Kanban (0015) are
  merged; the Calendar, the last view, is `feat/0015-3-calendar` (#138). ADR-0009 made Load Order
  non-submittable; dev sites with submitted loads need their docstatus set to 0 or a reset.

## Pending
- Briefs: transition rows (F-006); tender fixes (G2); skeleton cleanup (roles, G1).
- Currency display (G6); Desk sidebar (Q11).
- M1 epics after M0 (IMPLEMENTATION_PLAN → M1).

## Blockers and unresolved decisions
No technical blockers. Decisions waiting: Q2, Q5, Q8–Q11, Q14–Q16. See [`OPEN_QUESTIONS.md`](OPEN_QUESTIONS.md).

## Environment notes
- Dev site `localhost.v16` (default site via `bench use`). Running `bench start` processes were started with an
  older default; restart them or run `bench --site localhost.v16 serve --port 8010` for a pinned server.
- The dev site holds the generated demo set (`bench --site localhost.v16 vecto-demo load|clear`) and the user
  `demo.dispatcher@example.com`; it runs on America/Chicago and USD.
- Running the test suite on localhost.v16 resets System Settings' time zone to Asia/Kolkata (ERPNext's test bootstrap
  runs when a test creates a Customer). Set it back to America/Chicago after a test run before taking screenshots.
- Test runs on the dev site draw from the document-number sequences, so dev numbers jump (expected).
- Local MariaDB is 10.6.20; CI uses 11.8.
- SPA: `cd frontend && yarn install && yarn build` (Node 24 via nvm), then open `/vecto`. After changing
  `website_route_rules`, run `bench --site localhost.v16 clear-cache` or `/vecto/...` paths return 404.

## Recommended next steps
Build order toward v0.1.0 (DECISION_LOG 2026-12-15; release date set by the maintainer, around 28–29 December):
1. 0016 New Load (boards 39–40).
2. 0017 Tender and Dispatch, with tender hardening (#140, #141). Done: #151 (server), part b (tab).
3. Brief 0018: load currency (#143), facility time zones (#144), roles (#139). Done.
4. Demo data command for preview users (brief 0019). Done.
5. Invoices from loads (#37, #38, #142): brief 0020. Done.
6. Customers (brief 0021: list, form, credit; boards 45–47), then Carriers (brief 0022, manual compliance fields; boards 15, 27).
7. Home (22) and Search Everything ⌘K (48).
After v0.1.0: transition rules (#6), the Vecto AI chat (#10–#14), FMCSA (#54).
