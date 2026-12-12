# Handover

What's happening now. Keep it short and current; Git history is the record of the past.
**Updated:** 2026-12-12 · `develop` at `14ee21e` · CI green.

## Status
M0 Foundation: backend complete, SPA not started. No release yet; target v0.1.0 Public Preview on 2027-01-01.

## Focus now
1. Brief 0008: SPA shell at `/vecto` (Vue 3 + Frappe UI, ADR-0004). Not written yet.
2. Then build 0008 and 0009 (per-role/per-user layouts, brief merged).

## Recently completed (merged to `develop`)
| PR | What |
|---|---|
| #106 | Guards on every path (append-only status log, fixed numbers, money lock at Billing), default Agent Instructions, `CONNECT_AI_CLIENT.md` |
| #103 | UUIDv7 record IDs and configurable document numbers from DB sequences (ADR-0008, accepted) |
| #102 | Write-tool framework: idempotency store, write contract in `@vecto_tool`, previews |
| #98–#100 | `@vecto_tool` registry, Vecto Tool Call audit, `vecto.api.load.search` / `get` |
| #94–#96 | Status categories, lifecycle service, transition API, Change Status button |
| #93 | CI (Lint, Server tests, Attribution) and branch protection |
| #89–#92, #97, #101, #105 | Briefs 0003–0007, 0009; README, CONTRIBUTING |

## In progress
- Shared project memory docs (this PR).
- Small fixes G7–G10; brief 0008.

## Pending
- Briefs: 0008 SPA shell; transition rows (F-006); tender fixes (G2); skeleton cleanup (roles, version pin).
- Small fixes: list badge, workspace links, currency display (OPEN_QUESTIONS G6–G9).
- M1 epics after M0 (IMPLEMENTATION_PLAN → M1).

## Blockers and unresolved decisions
No technical blockers. Decisions waiting: Q7 (v0.1.0 scope: proposal in OPEN_QUESTIONS), Q2, Q3, Q5, Q8, Q9. See [`OPEN_QUESTIONS.md`](OPEN_QUESTIONS.md).

## Environment notes
- Dev site `localhost.v16` (default site via `bench use`). Running `bench start` processes were started with an
  older default; restart them or run `bench --site localhost.v16 serve --port 8010` for a pinned server.
- The dev site holds fictional demo data (`DEMO-*` PO numbers, `demo.dispatcher@example.com`); keep it.
- Test runs on the dev site draw from the document-number sequences, so dev numbers jump (expected).
- Local MariaDB is 10.6.20; CI uses 11.8.

## Recommended next steps
1. Pick the v0.1.0 scope (Q7).
2. Write brief 0008 (approved), then implement 0008 and 0009.
3. Small-fix PR for G7–G9; tidy GitHub issues and PHASE_SPEC Known Gaps (G10).
4. Briefs for tender fixes and transition rows before M1 tendering work.
