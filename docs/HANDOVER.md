# Handover

What's happening now. Keep it short and current; Git history is the record of the past.
**Updated:** 2027-01-02 · brief 0052 part 1 (saved reports backend) merged (#307), part 2 (the screens) in review · brief 0047 (EDI) is done (#292, #293); brief 0048 (AI Audit Log) is done (#294, #295, #296); brief 0049 (Vecto AI chat) parts 1 and 2 are merged (#297, #298), part 3, the Vecto AI page, is in review · v0.1.1 is released (tag `v0.1.1`, `main` at `9c1262f`) · CI green

## Status
M0 Foundation: complete. v0.1.0 Public Preview released on 2026-12-17 and checked on a new bench; v0.1.1, with
three fixes, released on 2026-12-19.

## Focus now
1. v0.1.0 scope (DECISION_LOG 2026-12-15): the load module, New Load, Tender and Dispatch, demo data, invoices,
   Customers, Carriers, Home and Search Everything are merged. All planned screens are built.
2. Composable UI (ADR-0010): the registry (0023) is merged, and context with the data layer (0024).
3. FMCSA carrier check (brief 0027) is done (#214, #215). No FMCSA key yet: everything runs on recorded answers.
   When the key arrives, a TMS Admin enters it on the US Compliance Region and enables it; then check three real
   carriers on the dev site and answer Q42.
4. Settings (brief 0037) is merged (#251). Transition Rules (brief 0034 part 2) follows when its board exists.
5. Billing charges (brief 0038): part 1 (service and tools) is merged (#254); part 2 (customer and carrier rates
   per charge, the Billing tab, Charges to Approve, Settings · Charge Codes and the Billing card, boards 219–226b)
   is merged (#258). Next: the Billing Queue and Freight Bills. Q46 (does an own-fleet trip cover a load?) is open.
6. Block states (brief 0039) are merged (#259).
7. Billing Queue and Freight Bills (brief 0040): part 1 (#260), 2a, the backend (#262), and 2b, the screens (#263),
   are merged, and 2c, Settings → Freight Bill Statuses (#264).
8. Fixes from the whole-app review are merged (#266 to #272).
9. Quotes and Rates (brief 0041): part 1a, rate sheets, zones and the fuel surcharge backend, is merged (#273); part
   1b, the Rate Sheets and Fuel Surcharge screens, is merged (#274). Part 2a, the quote backend, is merged (#275);
   2b (Send, approval, won and lost, Create Load Order, expiry) is merged (#276). Part 3a (the Quotes list, New Quote
   and the quote page with pricing, price sources and charges) is merged (#277); 3b (Send, approval, won and lost,
   Create Load Order on the page, and Settings → Quote Statuses) is merged (#278). That finishes brief 0041.
10. Tracking and Exceptions (brief 0042): part 1, tracking (check calls, ETA and the load's Tracking tab), is merged
    (#279), and so are part 2, the exceptions backend and rules job (#280), and part 3, the Exceptions workbench and
    Settings → Exception Types and Exception Reasons (#281).
11. Reports (brief 0043) is done (#282, #284).
12. Claims (brief 0044) is done (#285, #286).
13. Shipments (brief 0045) is done (#287).
14. Intake (brief 0046, three PRs): part 1 lets Vecto AI read an email and its files through a Frappe Flow Model
    (Settings → Vecto Settings → Vecto AI; off by default). Vecto's minimum Frappe is now 16.61.0 (#288). Part 2 is the
    Intake backend (#289). Part 3 is the Intake screen (#290); brief 0046 is done. Site time zone on every screen (#291).
15. EDI (brief 0047, two PRs): part 1, the backend (Vecto EDI module, X12 reader and writer, 204 → Shipment Order,
    990, 214, 210, 997, the connector outbox), is merged (#292). Part 2, the EDI screens (boards 90–93) and
    Settings → Trading Partners, is merged (#293); brief 0047 is done.
16. AI Audit Log (brief 0048, two PRs): part 1, the backend (audit number, mode, record, What Changed, source App,
    the preview's key, `vecto_tool_audit_search` and `_get`), is merged (#294). Part 2, the screens (boards 94–95),
    is merged (#295); brief 0048 is done. Its follow-ups (Log Reads view, sidebar item for TMS roles) are merged
    (#296).
17. Vecto AI chat (brief 0049, three PRs): part 1, the backend (Vecto AI Conversation and Message, Settings → Vecto
    AI chat fields with the consent, the answer loop over Vecto's tools with preview cards, `vecto_chat_*` tools,
    Cancelled in the AI Audit Log), is merged (#297). Part 2, the panel (boards 21, 120, 124, 127, 176–178), is merged
    (#298). Part 3, the Vecto AI page (21, 129), is merged (#299); brief 0049 is done.
18. AI models, personal keys and usage (brief 0050, three PRs): part 1, Settings → AI Models and Connect a Provider,
    is merged (#300); part 2, personal keys, is merged (#301). Part 3, usage and the daily limit (boards 128, 133,
    134), is in review; with it, brief 0050 is done.

## Recently completed (merged to `develop`)
| PR | What |
|---|---|
| #292 | EDI backend (0047 part 1): Vecto EDI module, X12 204 in → Shipment Order, 990, 214, 210, 997, connector outbox |
| #285, #286 | Claims (0044): the Vecto Claims module, deadlines, filing by email, payments; the Claims list and claim page |
| #259 | Block states (0039): updated, couldn't load, Report Problem, not installed, no access |
| #258 | Billing screens (0038 part 2): two rates per charge, the Billing tab, Charges to Approve, Charge Codes |
| #253, #254 | Billing charges part 1 (0038): charge codes, approval, supplemental invoices; the vecto-backend-tool skill |
| #251, #252 | Settings screen (0037); repeated review findings became scoped rules |
| #250 | Dispatch Board: truck posts, own fleet, Plan Trip; the Vecto Dispatch module (0036) |
| #249 | Assistant panel: page prompts and how to connect an AI client |
| #248 | Facilities: hours, appointment rules, contacts, map, wait times; the Vecto Facility module (0035) |
| #230, #232 | Realtime refresh: screens update on their own; notices, New marks, held list updates, connection status (0031) |
| #234, #235 | Brief 0032 (what's missing); Lucide sidebar icons and folding groups (boards 196, 198) |
| #233 | Compliance Policy screen, default region, policy changes in carrier history (0030 part 2) |
| #227–#229 | Compliance policies as data, server (0030 part 1); brief 0031 |
| #223–#226 | Daily FMCSA re-checks and change alerts (0029), Settings › Carrier Compliance; brief 0030 |
| #213–#215 | FMCSA check (0027): Compliance Region and Snapshot, lookup and check tools, FMCSA panel, check history, Look Up in New Carrier, Last FMCSA Check column |
| #205–#211 | v0.1.1: setup wizard first, load number in the address (and its activity, #210), no accept from a Do Not Use carrier; released |
| #198, #200 | Carrier, finance, tender and dispatch rules on direct saves; Desk tender dialogs preview first |
| #194–#196 | v0.1.0 release notes and README; `bench update` and demo data fixes |
| #193 | Search Everything ⌘K (0026) |
| #192 | Carrier DocTypes moved to the Vecto Carrier module |
| #191 | Module rules; Agent module renamed Vecto Agent |
| #190 | Carriers show as Expiring by default; brief 0026 |
| #188 | Home, and Vecto opens after login (0025) |
| #185 | A list hides its own preview when another block shows the selected record |
| #184 | Context between blocks, Load Summary and the shared data layer (0024) |
| #181 | Carrier Managers tender loads and override compliance reviews |
| #180 | Carriers: list, form, manual compliance, tender override (0022) |
| #177 | UI component registry, manifests and the default Vecto Space (0023) |
| #168–#171 | Customers: service and credit, create and edit, list, form (0021) |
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
- Brief 0050 (AI models, personal keys, usage) is merged (#300–#303).
- Brief 0051 (suggested actions and files in chat) is merged (#304, #305); Intake reads a file's type from its
  content (#306).
- Brief 0052 (table and chart answers, saved as reports, board 185): part 1 (backend) is merged (#307); part 2
  (the chat card, Save as Report and Reports · From Vecto AI) is in review on `feat/0052-report-screens`.
  Brief 0053 (scheduled AI jobs, board 135) comes after: a job runs as a chosen person, results wait in Needs
  Attention (maintainer, 2027-01-02).
- ADR-0009 made Load Order non-submittable; dev sites with submitted loads need their docstatus set to 0 or a reset.

## Pending
- Brief: transition rows (F-006). Desk sidebar (Q11).
- M1 epics after M0 (IMPLEMENTATION_PLAN → M1).

## Blockers and unresolved decisions
No technical blockers. Decisions waiting: Q2, Q5, Q8, Q9, Q11, Q14–Q16. See [`OPEN_QUESTIONS.md`](OPEN_QUESTIONS.md).

## Environment notes
- Dev site `localhost.v16` (default site via `bench use`). Running `bench start` processes were started with an
  older default; restart them or run `bench --site localhost.v16 serve --port 8010` for a pinned server.
- The dev site holds the generated demo set (`bench --site localhost.v16 vecto-demo load|clear`) and the user
  `demo.dispatcher@example.com`; it runs on America/Chicago and USD.
- The US Compliance Region is off on the dev site until an FMCSA web key is entered in Desk.
- Running the test suite on localhost.v16 resets System Settings' time zone to Asia/Kolkata (ERPNext's test bootstrap
  runs when a test creates a Customer). Set it back to America/Chicago after a test run before taking screenshots.
- Test runs on the dev site draw from the document-number sequences, so dev numbers jump (expected).
- Local MariaDB is 10.6.20; CI uses 11.8.
- SPA: `cd frontend && yarn install && yarn build` (Node 24 via nvm), then open `/vecto`. After changing
  `website_route_rules`, run `bench --site localhost.v16 clear-cache` or `/vecto/...` paths return 404.

## Recommended next steps
0. Facilities (brief 0035) is in review: list, form with hours, map and wait times, stop warnings, Actual Departure.
1. Margin bands and counter offers (#203, brief 0033) are merged (#239, #242). Transition rules (#6, brief 0034):
   part 1 (DocType, rules, tools) is merged (#243); part 2 (Settings screen, Change Status blockers) waits for boards.
   "What's missing" (#204, brief 0032) is done (#236, #237), with POD Received and Record Actual Time.
2. FMCSA, next slices of #54: policies as data (#55, brief 0030) is merged; the Expiring→Warning rename (#231) shipped
   with it. Next the insurance data (#57), which also turns on the authority-age and BOC-3 rules. Real FMCSA answers (Q42) wait for a key and a US network (Q45):
   FMCSA refuses the dev site's network.
3. Realtime refresh (brief 0031, #228) is merged. To try it locally, open the SPA at `http://localhost:<web port>/vecto`:
   the realtime server checks the session by calling the web port, and Node can't resolve `localhost.v16`.
4. Other v0.2 candidates. Proposals: rating (#16, #81), import (#74). FMCSA insurance data (#57) waits: the open-data
   catalog didn't answer from the dev network either.

After v0.1.1: transition rules (#6), the Vecto AI chat (#10–#14), FMCSA (#54).
