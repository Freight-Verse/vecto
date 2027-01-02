# Feature registry

The single list of features and their real status. **A status needs evidence:** code paths for Implemented,
automated tests passing in CI for Tested, a tagged release for Released. Product scope by phase lives in
[`FEATURE_MAP.md`](FEATURE_MAP.md); build order in [`IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md).

**Statuses:** Proposed · Approved · Planned · In Progress · Partially Implemented · Implemented · Tested ·
Released · Deferred · Deprecated. Features marked Released are in v0.1.0 (tag `v0.1.0`, 2026-12-17); partly built
ones keep their status. v0.1.1 (tag `v0.1.1`, 2026-12-19) adds three fixes and no features ([notes](releases/v0.1.1.md)).

Verified on 2026-12-17: all CI checks pass on the released code, and v0.1.0 was installed on a new bench (Frappe 16.66.0,
ERPNext 16.64.0) with migrate, the setup wizard, demo data, `bench update` and the Desk tender dialogs checked.

## Summary
| ID | Feature | Module | Priority | Status | Target |
|---|---|---|---|---|---|
| F-001 | App skeleton, roles, settings | Vecto | P0 | Partially Implemented | v0.1.0 |
| F-002 | Master data (shipper, carrier, location, commodity, driver, vehicle) | Vecto | P0 | Implemented | v0.1.0 |
| F-003 | Load Order (stops, rates, totals, margin) | Vecto | P0 | Released | v0.1.0 |
| F-004 | Configurable load statuses with categories | Vecto | P0 | Released | v0.1.0 |
| F-005 | Load lifecycle service and Change Status | Vecto | P0 | Released | v0.1.0 |
| F-006 | Configurable status transitions (roles, required fields, scope) | Vecto | P1 | Implemented (server) | 0034 |
| F-007 | Tendering (options, offer, accept/reject/cancel, expiry, carrier guard; Tender and Dispatch tab) | Vecto | P0 | Released | v0.1.0 |
| F-008 | Trips (driver, vehicle, trip sheet, miles) | Dispatch | P1 | Implemented | v0.1.0 |
| F-009 | Dispatch Board: the day's pickups, tender from the board, truck posts, own fleet | Dispatch | P0 (M1) | Implemented | v0.2.0 |
| F-010 | CI and repo guardrails | DevOps | P0 | Implemented | v0.1.0 |
| F-011 | Tool registry with audit (`@vecto_tool`) | Agent | P0 | Released | v0.1.0 |
| F-012 | Load tools: search, summary, stop events, get, activity, allowed transitions, transition, create, update, add comment | Vecto | P0 | Released | v0.1.0 |
| F-013 | Write-tool framework (idempotency, previews) | Agent | P0 | Released | v0.1.0 |
| F-014 | Guards on every path | Vecto | P0 | Released | v0.1.0 |
| F-015 | Agent setup (default instructions, connect guide) | Agent | P0 | Released | v0.1.0 |
| F-016 | UUID IDs and configurable document numbers | Vecto | P0 | Released | v0.1.0 |
| F-017 | SPA shell at `/vecto` | UI | P0 | Released | v0.1.0 |
| F-018 | Per-role and per-user SPA layouts | UI | P1 | Released | v0.1.0 |
| F-019 | Setup wizard and demo data | Vecto | P1 | Partially Implemented | v0.1.0 |
| F-020 | Business types and feature enablement | Vecto | P1 | Proposed | — |
| F-021 | In-app chat (Vecto AI) | Agent | P0 (M1) | Partially Implemented | Brief 0049 part 1 (backend): Vecto AI Conversation and Vecto AI Message (module Vecto AI, owner-only reads, service-only saves); TMS Settings `chat_model`, `chat_sends_data` with `chat_consent` (the destinations agreed), `chat_max_tool_calls`, `chat_max_tokens`; `integrations/llm.chat_turn` (streamed, tool calls, no-log, no cache); `services/chat.py` (models by Flow Model roles, the answer loop with the tool catalog and `load_tools`, writes as preview cards, Stop, problems); `api/chat.py`; Vecto Tool Call mode Cancelled and `conversation`/`chat_message`; tests `tests/test_chat.py`, `test_mcp_contract.test_chat_tools`. Part 2 (the panel): `services/chat.confirm_preview` and `api/chat.confirm_preview` (a card's button: previewed again, committed and recorded in one locked step), `frontend/src/chat.ts`, `stores/chat.ts`, `components/chat/` (AiMark, ChatText, ToolSteps, ChatProblem, PreviewCard, ChatThread, ChatInput, ChatWelcome, ChatNotSetUp), `components/shell/AssistantPanel.vue`, Settings → Vecto AI chat fields, AI Audit Log filter by one answer; tests `src/chat.test.ts`, `src/stores/chat.test.ts`, `src/components/chat/chatPanel.test.ts`. Part 3 (the Vecto AI page, `/ai`, block `vecto.ai.page`): `frontend/src/pages/VectoAi.vue` (chats by day with search, Rename and Delete through `vecto_chat_rename`/`vecto_chat_delete` previews, the shared thread and composer, Working On with the tools used), `chat.chatGroups`/`toolsUsed`, the panel hidden on the page (`layouts/AppShell.vue`); tests `src/pages/vectoAi.test.ts`, `shell.test.ts`, `test_ui_registry`. Brief 0050 part 1 (models and connecting): Vecto AI Model (module Vecto AI), TMS Settings `chat_on_failure` and `chat_let_choose`, `integrations/llm.list_models` and `endpoint_url`, `services/ai_models.py`, `api/ai_models.py`, the registry's `secret_args`, chat's role defaults, picker order, greyed models and Try the Next Model (`services/chat.py`); `frontend/src/pages/settings/SettingsAiModels.vue`, `components/settings/ConnectProviderDialog.vue`, `RoleChips.vue`, `modules/aiModels.ts`, the grouped picker in `ChatInput.vue`, Connect tiles in `ChatNotSetUp.vue`; tests `tests/test_ai_models.py`, `test_chat.py`, `test_mcp_contract.test_ai_models_tools`, `src/modules/aiModels.test.ts`, `src/components/settings/connectProvider.test.ts`, `src/pages/settings/aiModels.test.ts`. Brief 0050 part 2 (personal keys): Vecto AI Personal Key and Vecto AI Personal Key Model (module Vecto AI, owner-only, service-only saves), TMS Settings `personal_keys_on`, `personal_key_roles`, `personal_on_failure`, Vecto AI Message and Conversation `own_model` and `key_kind`, `services/ai_keys.py`, `api/ai_keys.py`, `ai_models.save_personal_keys`, `llm.chat_turn(own=…)` and `own_destination`, My Models in chat (`services/chat.py`); `frontend/src/pages/settings/SettingsMyAiModels.vue`, `components/settings/PersonalKeysSection.vue`, `modules/aiKeys.ts`, the My Models picker group (`chat.ts`); tests `tests/test_ai_keys.py`, `test_mcp_contract.test_ai_keys_tools`, `test_ui_registry`, `src/modules/aiKeys.test.ts`, `src/pages/settings/myAiModels.test.ts`, `src/pages/settings/aiModels.test.ts`. Brief 0050 part 3 (usage and the daily limit): Vecto AI Usage (module Vecto AI: one row per answer and key, kept when a chat is deleted; patch `v0_2.ai_usage_from_messages`), TMS Settings `chat_daily_tokens` (Daily Tokens per User, company keys only), `chat.tokens_today(company_only=)`, `limit_reached` and DAILY_LIMIT in `chat.send` and the own-key fallback, `services/ai_usage.py`, `api/ai_usage.py`; `frontend/src/pages/settings/SettingsAiUsage.vue` (board 134), `SettingsMyAiUsage.vue` (133), `components/settings/DayBars.vue`, `components/chat/ChatLimitBanner.vue` (128), `modules/aiUsage.ts`, Daily Tokens per User in Chat Defaults; tests `tests/test_ai_usage.py`, `test_mcp_contract.test_ai_usage_tools`, `test_ui_registry`, `src/pages/settings/aiUsage.test.ts`, `src/components/chat/chatPanel.test.ts`. Brief 0051 part 1 (suggested actions): Vecto AI Suggested Action and Vecto AI Suggested Action Role (module Vecto AI; Vecto's own from `ai_actions.DEFAULTS`, added on install and migrate, turned off rather than deleted), `services/ai_actions.py`, `api/ai_actions.py`, `install.create_default_ai_actions`; `frontend/src/aiActions.ts` (placeholders filled from the page), the welcome's questions, the composer's Suggested Actions menu (board 122), chips on the Vecto AI page, Try in Chat (`chat.tryInChat`), `pages/settings/SettingsSuggestedActions.vue` (board 126); tests `tests/test_ai_actions.py`, `test_mcp_contract.test_ai_action_tools`, `test_ui_registry`, `src/components/chat/chatActions.test.ts`, `chatPanel.test.ts`, `shell.test.ts`, `src/pages/settings/suggestedActions.test.ts`. Brief 0051 part 2 (files in chat, boards 130 and 131): `services/chat_files.py` (checks by content, attaches to the question, the Vecto AI upload folder, the daily `remove_unsent`), `chat.send` `files`, a chat's files sent with every answer (`Answer._history`), `llm.sniff_type`; `frontend/src/chatFiles.ts`, the paperclip and file chips in `ChatInput.vue`, `ChatDropZone.vue`, files on the question in `ChatThread.vue`; tests `tests/test_chat_files.py`, `src/chatFiles.test.ts`, `src/components/chat/chatPanel.test.ts`. Brief 0052 part 1 (table and chart answers, saved as reports; backend): Vecto AI Saved Report and Vecto AI Saved Report Role (module Vecto AI; numbers AIR-00001; read by its owner and the roles it is shared with, shares refused), `services/ai_reports.py` (the spec, run as the viewer, fields, save, update, delete), `api/ai_reports.py`, the chat's `report` part and the report tools in every chat (`services/chat.py`); tests `tests/test_ai_reports.py`, `test_chat.test_a_report_answer_becomes_a_table_or_chart_part`, `test_mcp_contract.test_ai_report_tools`. Part 2 (the screens): `frontend/src/modules/aiReports.ts`, the chat's report block (`chat.ts`), `components/chat/ReportCard.vue`, `components/reports/ReportView.vue`, `SaveReportDialog.vue` (board 185), `ShareChips.vue`, `AiSavedReports.vue` (Reports · From Vecto AI, `pages/Reports.vue` tab `ai`), the result's `range` and each row's `can_edit`/`can_delete` (`services/ai_reports.py`); tests `src/modules/aiReports.test.ts`, `src/components/reports/aiSavedReports.test.ts`, `src/pages/reportsPage.test.ts`, `src/chat.test.ts`, `tests/test_ai_reports.py`. Brief 0053 part 1 (scheduled AI jobs, backend): Vecto AI Job (numbers AIJ-00001), Vecto AI Job Role, Vecto AI Job Run and Vecto AI Job Item (module Vecto AI; runs read only by TMS Admins, saved only by the service), TMS Settings `ai_job_runs_per_day`, `services/ai_jobs.py` (schedules in site time, `run_due` every 5 minutes, runs as the job's person through `JobAnswer`, a subclass of the chat's answer loop; flags and drafts; Confirm as the confirmer; recipients by role and record access; lost access skips and tells admins once; the daily 90-day clean-up), `api/ai_jobs.py`, the registry's `job` source and its refusal of commits inside a run, usage key kind Job (`services/ai_usage.py`); tests `tests/test_ai_jobs.py`, `test_mcp_contract.test_ai_job_tools`. |
| F-022 | Carriers and compliance: by hand, and the FMCSA (US) check | Carrier | P0 (M1) | Partially Implemented | v0.1.0 |
| F-023 | Rating and quotes | Rating | P0 (M1) | In progress | Rate sheets, rate zones, fuel surcharge and the lane lookup (backend): `services/rating.py`, `services/rate_sheet.py`, `services/fuel_surcharge.py`, `api/rate_sheet.py`, `api/rate_zone.py`, `api/fuel.py`; `tests/test_rating.py`. Screens: `frontend/src/pages/RateSheets.vue`, `RateSheetPage.vue`, `components/rating/`, `pages/settings/SettingsFuel.vue`, `modules/rateSheets.ts` (+ test). Quotes backend (2a): `services/quote.py`, `api/quote.py`, DocTypes Quote, Quote Status, Quote Accessorial Detail; `tests/test_quote.py`. Quote actions (2b): Send with the PDF (print format Quote), Request and Decide Approval, Mark Won and Lost, Create Load Order, daily expiry (`tasks.expire_quotes`); `tests/test_quote.py` TestQuoteActions. Quote screens (3a): `frontend/src/pages/Quotes.vue`, `QuotePage.vue`, `components/quotes/`, `modules/quotes.ts` (+ test), `quoteEdit.ts`. Quote actions on the page and Settings → Quote Statuses (3b): `components/quotes/QuoteActionDialog.vue`, `pages/settings/SettingsQuoteStatuses.vue`, `services/quote_status.py`, `api/quote_status.py`, `quote.actions`; `tests/test_quote.py` TestQuoteStatuses |
| F-024 | Dispatch: assign carrier/driver/equipment, rate confirmation | Vecto | P0 (M1) | Planned | — |
| F-025 | Tracking: check calls, ETA, exceptions | Tracking | P0 (M1) | In progress | Tracking (brief 0042 part 1): module Vecto Tracking, DocTypes Load Event and Load Event Type, `services/tracking.py`, `api/tracking.py`, TMS Settings `check_call_every_hours`; the load's Tracking tab `frontend/src/components/loads/LoadTrackingTab.vue`, `LogCheckCallDialog.vue`, `modules/tracking.ts` (+ test); `tests/test_tracking.py`. Exceptions backend (part 2): DocTypes Load Exception, Exception Type, Exception Reason; `services/exceptions.py` (rules job every 5 minutes, `tasks.run_exception_rules`), `api/exception.py`, `api/exception_type.py`, `api/exception_reason.py`, TMS Settings `pod_due_hours`; `tests/test_exceptions.py`. Workbench (part 3): `frontend/src/pages/Exceptions.vue`, `modules/exceptions.ts` (+ test), Settings → Exception Types and Exception Reasons `components/settings/ExceptionVocabSettings.vue` |
| F-026 | Load documents (BOL, POD) | Vecto | P0 (M1) | Planned | — |
| F-027 | Billing: Sales/Purchase Invoice, per-load margin | Billing | P0 (M1) | Partially Implemented | v0.1.0 |
| F-028 | Composable UI: component registry, Spaces, Composer (ADR-0010) | UI | P0 | Partially Implemented | v0.1.0 |
| F-029 | Facilities: hours, appointment rules, dock notes, contacts, map, wait times | Facility | P0 (M1) | Partially Implemented | v0.2.0 |
| F-030 | Settings screen: statuses, number formats, document types, role layouts, TMS Settings | Vecto | P1 | Partially Implemented | v0.2 |
| F-031 | Reports: margin, carrier scorecards, on-time, receivables aging | Vecto | P1 | Done | Screen (part 2): Finance → Reports, `frontend/src/pages/Reports.vue`, `modules/reports.ts`, `components/reports/BarList.vue`; `modules/reports.test.ts`. Backend (brief 0043 part 1): `services/reports.py`, `api/report.py` (margin, carriers, on_time, aging), TMS Settings `on_time_grace_minutes`, `scorecard_excellent_from`, `scorecard_good_from`, `scorecard_watch_from` (Settings → Vecto Settings → Reports); `tests/test_reports.py`, `test_mcp_contract.test_report_tools` |
| F-032 | Claims: cargo claims with evidence, amounts, who pays and filing with the carrier | Claims | P1 | Built (v1) | Backend (brief 0044 part 1, #285): Vecto Claims module (Claim, Claim Line, Claim Payment, Claim Status), Claims Manager role, Settings → Claims deadlines, `services/claims.py`, `services/claim_status.py`, `api/claim.py`, `api/claim_status.py`, Claim print format; `tests/test_claims.py`, `test_mcp_contract.test_claim_tools`. Screens (part 2): Operations → Claims list, the claim page with File, Record Payment, Settle, Deny and Reopen, Settings → Claim Statuses (`frontend/src/pages/Claims.vue`, `ClaimPage.vue`, `components/claims/`, `modules/claims.ts`, `claimEdit.ts`; `modules/claims.test.ts`). Not yet: posting to ERPNext, deadline reminders, a Claims column in scorecards. |
| F-033 | Shipments: customer orders with one pickup and several deliveries, split into loads | Operations | P1 | Built (v1) | Brief 0045: Shipment Order, Shipment Order Stop and Shipment Order Status (Vecto module); Max Payload and Payload UOM on Equipment Type; Load Order links back (`shipment_order`); `services/shipment_order.py`, `services/shipment_order_status.py`, `api/shipment_order.py`, `api/shipment_order_status.py`; screens `pages/Shipments.vue`, `pages/ShipmentOrderPage.vue`, `components/shipments/NewShipmentDialog.vue`, Settings → Shipment Order Statuses; tests `tests/test_shipment_order.py`, `test_mcp_contract.test_shipment_order_tools`, `frontend/src/modules/shipments.test.ts` |
| F-034 | Intake: incoming email and documents read by Vecto AI and filed with one Confirm | Operations | P1 | Built | Brief 0046 part 1: reading through a Frappe Flow Model (TMS Settings `intake_model`, `intake_reads_documents`, off by default); `integrations/llm.py`, `services/ai_extract.py`, `api/ai.py` (`intake_status`); Settings → Vecto Settings → Vecto AI; tests `tests/test_ai_extract.py`, `test_mcp_contract.test_ai_intake_status_tool`. Part 2: Intake Item (`vecto/vecto/doctype/intake_item/`), items from an Email Account marked Vecto Intake (custom field, `install.setup_intake`, Communication `after_insert`) and from uploads, matching by Vecto's rules with a reason, Edit, Not This Load, Not Needed and Confirm per type; `services/intake.py`, `api/intake.py`; tests `tests/test_intake.py`, `test_mcp_contract.test_intake_tools`. Part 3: the Intake screen (board 31) at /vecto/intake with the open count in the sidebar; `frontend/src/pages/Intake.vue`, `frontend/src/modules/intake.ts`, `frontend/src/navCounts.ts`; tests `frontend/src/modules/intake.test.ts`, `frontend/src/navigation.test.ts` |
| F-035 | EDI: X12 204 in, 990, 214 and 210 out, 997 both ways, through a connector | Integrations | P1 | Done | Backend (brief 0047 part 1): Vecto EDI module (EDI Partner, EDI Message), EDI Connector role, Settings → EDI (our ISA ID and SCAC), X12 codes on Load Event Types, `vecto_edi/x12/` (reader, writer, s204, s990, s214, s210, s997), `services/edi.py`, `api/edi.py`; tests `tests/test_edi.py`, `test_mcp_contract.test_edi_tools`. Screens (part 2): Admin → EDI (`pages/EdiMessages.vue`), a message with its raw X12, read fields, checks, Reprocess and Respond With 990 (`pages/EdiMessagePage.vue`), Settings → Trading Partners (`pages/settings/SettingsTradingPartners.vue`), logic in `modules/edi.ts`; tests `modules/edi.test.ts`, `test_ui_registry`. Not yet: AS2 or SFTP connectors, cancelling a 210. |
| F-036 | AI Audit Log: every tool call, what it touched, and its preview then confirm | Admin | P1 | Built | Brief 0048 part 1: Vecto Tool Call gains an audit number (A-00001, a TMS Number Format), the time the call ran, mode (Read, Preview, Confirmed, Denied, Error), the record (type, ID, number), the count a list returned, the error message and What Changed (secrets masked, private fields withheld; the stored result is masked the same way); source `app` for Vecto's own screens (`X-Vecto-Source` header); previews from the screens send the confirm's idempotency key; patch `v0_2.tool_call_numbers`; `services/tool_audit.py`, `api/tool_audit.py`, `mcp/registry.py` (`_captured`, `record=`); tests `tests/test_tool_audit.py`, `test_mcp_contract.test_tool_audit_tools`, `frontend/src/api.test.ts`, `writeFlow.test.ts`. Part 2, the screens (boards 94–95): `frontend/src/pages/AiAuditLog.vue`, `AiAuditEntry.vue`, `src/modules/aiAudit.ts`, Admin → AI Audit Log (`vecto.audit.list`, route `/ai-audit-log/:entryRef`); entry `outcome`; Records Returned is text (patch `v0_2.tool_call_counts`); tests `aiAudit.test.ts`, `aiAuditEntry.test.ts`, `test_ui_registry`. |

M2/M3 scope (portals, EDI, load boards, ELD, freight audit, analytics, claims, more modes) stays in
`FEATURE_MAP.md` until it is planned.

## Details

### F-001 App skeleton, roles, settings — Partially Implemented
- **Objective:** `vecto` installs on Frappe ≥ 16.61 + ERPNext v16 with roles, settings and a workspace.
- **Code:** `vecto/hooks.py`, `vecto/install.py`, `vecto/fixtures/role.json`, `vecto/vecto/workspace/vecto/`,
  TMS Settings. **Tests:** `vecto/tests/test_phase1.py`, `test_install.py`, `test_roles.py` (Account Manager,
  Tracking Rep, Vecto Agent; brief 0018c).
- **Limitations:** workspace has no links to Load Order or the dispatch board; Frappe version range is a comment in `pyproject.toml`, not
  `[tool.bench.frappe-dependencies]` (ADR-0007 §1). **Decisions:** ADR-0001. Issue #4.

### F-002 Master data — Implemented
- **Objective:** TMS profiles on top of ERPNext parties: Shipper (→ Customer), Carrier (→ Supplier) with
  equipment types, TMS Location, Commodity, TMS Driver, TMS Vehicle.
- **Code:** `vecto/vecto/doctype/{shipper,commodity,tms_driver,tms_vehicle}/`,
  `vecto/vecto_carrier/doctype/carrier/`, `vecto/vecto_facility/doctype/tms_location/` (F-029).
  **Tests:** creation only (`test_phase1.py`); duplicate names (`test_numbering.py`).
- **Limitations:** `Shipper.erpnext_customer` / `Carrier.erpnext_supplier` optional, and are
  created with the first invoice (brief 0020). **Decisions:** ADR-0001, ADR-0008 (UUID IDs, name as title).
- **Customers (brief 0021 part a):** `vecto/services/customer.py` (search with board 45's columns, one customer,
  credit = open loads without a submitted invoice + unpaid submitted invoices, in the customer's currency; warn
  only), `vecto/api/customer.py` (`search`, `get`, `credit`), TMS Settings `credit_warning_percent`; loads carry
  `customer_credit` (`load.get`, New Load preview). **Tests:** `test_customer.py`, `test_mcp_contract.py`.
  Create and edit (`vecto/services/customer_edit.py`, `vecto.api.customer.create|update`): preview, full-list
  contacts and addresses, stale-form check, credit limit and payment terms for finance only. **Tests:**
  `test_customer_edit.py`, `test_mcp_contract.py` (replay).
- **Customers list (brief 0021 part b):** `frontend/src/pages/Customers.vue`, `src/modules/customers.ts` (columns
  `vecto.customer.list.*`), `components/customers/{CustomerPreview,NewCustomerDialog}.vue`, `ToneBadge.vue`; tests
  `modules/customers.test.ts`, `customerPreview.test.ts`. Not yet: saved views (Near Credit Limit).
- **Customer Form (brief 0021 part c):** `frontend/src/pages/CustomerPage.vue`, `src/customerEdit.ts`,
  `components/customers/{CustomerDetailsTab,EditableRows,CustomerCreditTab,CustomerRail}.vue`, shared
  `components/form/SavePreviewDialog.vue` and `loadEdit.createRecordSave`; credit warnings in `NewLoadDialog.vue` and
  `LoadPage.vue`. Tests `customerEdit.test.ts`, `customerForm.test.ts`. Not yet: comments on customers.

### F-003 Load Order — Released
- **Objective:** one document per move with stops, commodity, sell/buy rates, fuel surcharge, accessorials,
  automatic totals and margin, status history; equipment type, miles, weight with its unit, and stop appointment
  windows with a configurable Appointment Status (brief 0014). Not submittable: the status category decides what
  can change (ADR-0009).
- **Code:** `vecto/vecto/doctype/load_order/`, `vecto/services/load.py`, Equipment Type and Appointment Status
  masters, `install.py` defaults. **Tests:** `test_phase2.py`, `test_load_data.py`.
- **Limitations:** currency fields have no explicit currency field (AGENTS.md §4) and Buy Rate shows no symbol;
  the list badge shows docstatus, not Load Status; no Shipment Order (deferred, PHASE_SPEC).

- **Currency (brief 0018a):** `Load Order.currency` defaults from the customer (`services/load.py::default_currency`,
  `LoadOrder.insert`); summary per currency (`load_query._money_group`). Tests: `test_load_currency.py`,
  `reportView.test.ts`.
- **Facility time zones (brief 0018b):** `TMS Location.time_zone` (IANA); `services/time_zones.py`; stop windows
  in facility-local time in `get_load`, `update_load`, `stop_events`. Tests: `test_facility_time_zone.py`,
  `loadCalendar.test.ts`.
### F-004 Configurable load statuses — Released
- **Objective:** users rename and add statuses; code relies on ten fixed categories.
- **Code:** Load Status DocType, `vecto/services/status.py`, `install.py`, patch `v0_1.set_load_status_categories`.
  **Tests:** `test_load_status.py`, `TestCategoryGuards`. **Decisions:** ADR-0006. Briefs 0003. PRs #94.

### F-005 Load lifecycle — Released
- **Objective:** every status change goes through one service with category guards, dry run and idempotent retries.
- **Code:** `vecto/services/load_lifecycle.py`, Load Order guard, Desk "Change Status" (`load_order.js`).
  **Tests:** `test_load_lifecycle.py`. Desk flow checked manually (headless Chrome), no automated UI test.
- **Limitations:** Draft → TONU is allowed by the guards (transition rows will narrow it). Issue #6 still open.
  PRs #95, #96.

### F-006 Configurable status transitions — Implemented (server)
- **Code:** DocType Load Status Transition (+ Role, Field and Missing Detail child tables),
  `vecto/services/transition_rules.py` (resolution, checks, save/delete, defaults), enforced in
  `vecto/services/load_lifecycle.py` (`transition`, `allowed_transitions`, `blocked_transitions`) and before a tender
  accept (`tendering._cover_rule_errors`); tools `vecto.api.transition_rule.search|get|save|delete`; default rules by
  `install.py` and patch `v0_2/default_transition_rules`. Brief 0034 part 1.
- **Tests:** `test_transition_rules.py`, `test_mcp_contract.py`.
- **Limitations:** no conditions as expressions or auto-actions; no "only listed moves" mode; rules are edited in Desk
  or through the tools until part 2 (Settings screen, Change Status showing blockers) has boards.

### F-007 Tendering — Released
- **Code:** `vecto/services/tendering.py` (options, tender, respond, counter, cancel, expiry, accept hook),
  `vecto/services/margin.py` (margin bands, brief 0033), `guards.carrier_from_tender`,
  `tendering.check_compliance` (carrier rules on every Tender save),
  `load_edit.assign_dispatch`, tools in `vecto/api/tender.py` and `vecto.api.load.assign_dispatch`; SPA
  `frontend/src/components/loads/LoadTenderTab.vue`, `WritePreviewDialog.vue`, `src/writeFlow.ts`.
- **Tests:** `test_tendering.py`, `test_margin.py`, `test_phase2.py`, `test_mcp_contract.py`; `src/writeFlow.test.ts`, `src/marginBand.test.ts`.
- **Limitations:** compliance is the carrier's status until FMCSA checks (#54); tender statuses are the Tender's own
  fixed Select; no waterfall (tender several carriers in sequence) yet. Margin bands and counters (brief 0033):
  limits are edited in Desk (TMS Settings) until the SPA has a settings screen for them; band limits are site-wide (per customer or lane with rating, #16);
  counters are recorded, never sent to the carrier.

### F-008 Trips — Implemented
- **Code:** Trip, Trip Sheet Detail, in the **Vecto Dispatch** module (`vecto/vecto_dispatch/doctype/`) since brief
  0036. **Tests:** total miles (`test_phase2.py`); Plan Trip (`test_dispatch.py`).

### F-009 Dispatch Board (brief 0036) — Implemented
- **Server:** the **Vecto Dispatch** module (`vecto/vecto_dispatch/`) with **Carrier Capacity** (truck posts, entered by
  hand), Trip and Trip Sheet Detail, and the old Desk page `dispatch` (read-only Kanban, kept).
  `vecto/services/dispatch.py` covers the board, the target buy, the own fleet, Plan Trip and truck posts with their
  matches. `tendering.carrier_options_many` runs a fixed number of queries for many loads. The tools are
  `vecto.api.dispatch.*` and `vecto.api.capacity.*`. Demo data adds today's board: six pickups in every state, four
  posts and two company drivers with a planned trip. **Tests:** `test_dispatch.py`, `test_mcp_contract.py`,
  `test_ui_registry.py`.
- **UI:** `pages/DispatchBoard.vue` (day tabs, All or My Loads, totals; Needs a Carrier with Tender, Withdraw and Mark
  Accepted; Pickups by Time; loading and empty states), `components/dispatch/DispatchSidePanel.vue` (Carriers: posts,
  Offer, Add Post, Close Post; Own Fleet: Plan Trip) and `modules/dispatch.ts`. `components/loads/TenderDialog.vue` is
  shared with the load's Tender tab. **Tests:** `modules/dispatch.test.ts`, `pages/dispatchBoard.test.ts`.
- **Not yet:** missed check calls (Tracking), posts from portal, email or API (#80), drag and drop, Next Day With
  Pickups, own-fleet trips covering a load (OPEN_QUESTIONS Q46), rate confirmation emails (F-024).

### F-010 CI and guardrails — Implemented
- **Code:** `.github/workflows/ci.yml`, `attribution.yml`, `.github/scripts/check_attribution.py`.
  **Tests:** 26 unit tests for the attribution script; every PR runs the checks. Branch protection requires
  Lint, Server tests, Attribution, Frontend. Brief 0004, PR #93.

### F-011 Tool registry with audit — Released
- **Code:** `vecto/mcp/registry.py`, Vecto Tool Call (insert-only), `vecto/exceptions.py`.
  **Tests:** `vecto/mcp/test_registry.py`, `test_vecto_tool_call.py`, `test_mcp_contract.py` (real `/api/v2/mcp`).
- **Limitations:** audit rows go through RQ (about 1 s lag; lost if Redis is down; logged). `docs/MCP_AND_CHAT.md`
  still says the decorator whitelists; in fact `@frappe.whitelist` is written above it. Brief 0005, PRs #98–#100.

### F-012 Load tools — Released
- **Code:** `vecto/api/load.py`, `vecto/services/load_query.py`, `vecto/services/load_edit.py`,
  `vecto/services/load_activity.py`, `vecto/services/load_missing.py` (what's missing, brief 0032 part 1),
  `vecto/services/titles.py`.
  **Tests:** `test_load_query.py`, `test_load_update.py`, `test_load_activity.py`, `test_load_missing.py`,
  `test_mcp_contract.py`, `test_numbering.py`.
- **Limitations:** search cursor is offset-based (opaque, can change); shipper, carrier and location columns
  aren't sortable (their IDs are UUIDs, not names). Search gained list filters, sort and `total` in brief 0012.
  `update` (brief 0013) edits until Covered (ADR-0009); Origin and Destination follow the stops. What's missing
  (brief 0032) has a fixed default set of checks and informs only; `get` returns it, and the load page header and Load
  Preview show it (part 2, boards 199–201: `MissingSummary.vue`, `MissingList.vue`, `loadMissing.ts`, tests
  `missing.test.ts`). No proof of delivery reads the load's POD Received flag, set by Mark POD Received
  (`load_edit.mark_pod_received`); POD documents (#35) will set it later. Missing actual stop times are fixed with
  Record Actual Time (`load_edit.record_stop_time`) until the Tracking module takes over. Needs Attention reads its
  carrier, dispatch and invoice facts from `load_missing`.

### F-013 Write-tool framework — Released
- **Code:** `vecto/services/idempotency.py`, Vecto Idempotency Key, write contract in the registry,
  `vecto/services/preview.py`. **Tests:** `test_idempotency.py`, `test_vecto_idempotency_key.py`,
  `TestWriteContract`, MCP double-commit test. **Decisions:** ADR-0003. Brief 0006, PR #102.

### F-014 Guards on every path — Released
- **Code:** `vecto/services/guards.py`, `record_edit.check_restricted`, `load_edit.check_dispatch`,
  `tendering.check_compliance` and `check_answer`; Load Order / Tender / Trip / Shipper / Carrier controllers.
  **Tests:** `test_guards.py`, `test_mcp_guards.py`. **Decisions:** ADR-0007 §6, ADR-0009. Brief 0007, PR #106.
- Details and stops lock from Dispatched on (`DETAILS_LOCKED`, ADR-0009); actual stop times still record.
- **Limitations:** money lock (rates, accessorials, overridden totals) covers Billing and Closed only; the details lock's categories are fixed, not yet
  configurable per company; no admin unlock; guards for future event tables
  come with them.

### F-015 Agent setup — Released
- **Code:** `vecto/mcp/instructions.py`, `docs/CONNECT_AI_CLIENT.md`. **Tests:** `test_install.py`. ADR-0007 §7.

### F-016 UUID IDs and document numbers — Released
- **Code:** `vecto/services/numbering.py`, TMS Number Format, controllers' `autoname()`.
  **Tests:** `test_numbering.py`. **Decisions:** ADR-0008 (accepted). PR #103.
- **Limitations:** no yearly counter reset; gaps after rollbacks; text UUIDs (36 bytes).

### F-017 SPA shell — Released
- **Objective:** Vecto's own app at `/vecto`, framed as on the Design canvas "Vecto UI foundation prototype"
  (briefs 0010, 0011): workspace menu (company, site, members) and notifications bell and panel (Frappe's
  Notification Log); sidebar (216 px, 52 px collapsed; matched to the canvas's rendered styles) with Search ⌘K, navigation in canvas sections showing only
  built screens, profile menu (Theme, Reset Layout to Role Default, Keyboard Shortcuts, Open Desk, Log Out);
  44 px header with sidebar toggle, breadcrumb, Vecto AI button (⌘J) and page actions; resizable assistant panel
  (300–640 px) that, until chat ships, offers the page's sample prompts to copy and how to connect an AI client through
  MCP (the site's address, Claude Desktop and Claude Code steps, MCP on or off, tool counts from the registry;
  `frontend/src/assistant.ts`, boot `assistant`, `registry.tool_counts()`). Side panels overlay the content below 1366 px; the sidebar starts collapsed below 1024 px.
  Pages: Home (brief 0025, below), load list on the canvas list framework (brief 0012 part 2: sticky
  table, pinned and resizable columns, sortable headers, Column Settings, densities, paging with page totals,
  per-user layout `load-list`; part 3: Filters with hover summary and Filter Builder, Sort, Group By with
  collapsible groups, Refresh, keys F and R; part 4: selection bar with Export Selected (CSV), Record Preview
  panel with lane, money and activity, keys P and Esc); Load Form (brief 0013 part 2: status in the breadcrumb,
  Assign Carrier, Change Status, More with Open in Desk and Cancel Load, read-only Details (grid and stops) and
  Tender and Dispatch tabs, right rail with totals, related records and activity, overlaid below 1366 px).
- **Code:** `frontend/` (Vue 3 + TypeScript + Vite + Frappe UI 1.2.0): `layouts/AppShell.vue`,
  `components/shell/`, `navigation.ts`, `shortcuts.ts`, `viewport.ts`; `vecto/www/vecto.py`, `website_route_rules`.
  **Tests:** Vitest unit tests and `@vue/test-utils` component tests (`components/shell/shell.test.ts`: sidebar,
  locks, profile menu, panel, Esc order), `vecto/tests/test_spa_page.py`; Frontend CI job. Manual walkthrough in
  headless Chrome at 768, 1280 and 1440 px, light and dark, and with a role lock. Briefs 0008, 0010; ADR-0004.
- Load Form editing (0013 part 3a): fields and stops (add, reorder, remove) while the load is before Dispatched,
  Unsaved changes marker, Save with a preview and one idempotency key (⌘S), LOAD_CHANGED banner that keeps the
  user's edits (Load Latest), field errors with a summary (board 41), Discard or Keep Editing when leaving (board 42).
- Load Form part 3b: Change Status dialog to boards 35/36/38 (allowed statuses grouped by category, Not Allowed
  aside with the rule's reason, Billable tag, reason when required, preview, LOAD_CHANGED back to choosing) and
  Add a Comment in the rail.
- Load views (brief 0015 part 1): View Switcher in the header (List, Report, Kanban, Calendar),
  saved per user and in the URL; Report view Margin by Customer with a Frappe UI bar chart, subtotals and total
  from `vecto.api.load.summary` (every filtered load), CSV export, row click opens the Record Preview.
  Kanban view (part 2): a column per active Load Status with count and sum; dragging a card checks the load's
  allowed and blocked moves on the server, refuses with the rule's reason, or opens the Change Status preview with
  the target preselected; card menu (Preview, Open Load, Change Status…) as the keyboard alternative; 40 cards per
  column, then Load More. Calendar view (part 3): Frappe UI's Calendar (`frappe-ui/experimental`), Day / Week /
  Month, pickup and delivery stops from `vecto.api.load.stop_events` (blue pickups, green deliveries, dashed until
  the appointment is Confirmed), Date Field, event click opens the Record Preview; site time (facility time, #144).
- New Load (brief 0016): New Load button and N key on the load screens, dialog per boards 39–40 with field errors
  and a summary; creates a Draft with Pickup and Delivery stops through `vecto.api.load.create` and shows it in the
  Record Preview (or opens the form).
- Home (brief 0025, board 22): three Space components, `vecto.load.categories`, `vecto.load.attention` and
  `vecto.load.today` (`components/loads/LoadCategories|LoadAttention|LoadToday.vue`, `components/space/BlockCard.vue`),
  from `vecto/services/load_overview.py` through `vecto.api.load.overview|attention`; thresholds in TMS Settings → Home.
  Needs Attention uses fixed rules computed when read. **Tests:** `test_load_overview.py`, `test_mcp_contract.py`,
  `components/loads/home.test.ts`.
- Landing (brief 0025): Vecto is on Frappe's apps screen for System Users who can read loads, customers or carriers
  (`services/access.py`); a fresh install makes it the Default App, so login opens `/vecto`. People without access are
  sent on to Desk or their account page. **Tests:** `test_spa_page.py`, `test_install.py`.
- Search Everything (brief 0026, board 48): `components/shell/SearchPalette.vue` (the only file that imports Frappe UI's
  experimental command palette), `search.ts`, and `services/global_search.py` through `vecto.api.search.everything`. It
  shares each list's text filters, so See All shows the same records. `list/listRoute.ts` lets a link search an open
  list, show every match (`?q=…&all=1`, saved filters set aside) or open its New dialog (`?new=1`). **Tests:**
  `test_global_search.py`, `test_mcp_contract.py`, `search.test.ts`, `searchPalette.test.ts`, `listRoute.test.ts`.
- **Limitations:** appointment windows show in site time (TMS Location has no time zone yet, #79); one site is one workspace (no switching);
  notifications refresh on load, focus, opening the panel and Frappe's live `notification` event (brief 0031); no per-item severity colours; the
  assistant panel can't chat yet (the prompts are copied, not sent); built assets aren't committed (`yarn build` / `bench build`).

### F-018 Per-role and per-user layouts — Released
- **Objective:** each user gets back the layout they left, on any device; new users start from their role's
  layout; admins lock paths users can't change. UI state only: never grants or hides data.
- **Code:** Vecto Layout (+ Vecto Layout Lock), `vecto/services/layout.py`, `vecto/api/layout.py`
  (`get`, `save`, `reset`; plain whitelisted, not tools; the response names the role that set the locks), App
  layout `shell` (incl. `chat.width`) seeded by `install.py`,
  `frontend/src/layoutSync.ts`, `stores/layout.ts`. **Tests:** `test_vecto_layout.py` (resolve order, priority,
  locks, reset, validation, cross-user denial via `frappe.client` and `/api/v2/mcp`, API contract),
  `layoutSync.test.ts`. Manual: save in one session, read in a fresh login. Brief 0009.
- **Limitations:** only the shell regions (nav, chat) are stored; desk users only; one layout per user per
  page; locks only on Role layouts; no admin layout editor beyond the Desk form.

### F-019 Setup wizard and demo data — Partially Implemented
- **Demo data (brief 0019):** `vecto/services/demo.py`, Vecto Demo Record, `bench --site <site> vecto-demo load|clear`,
  TMS Settings → Demo Data. **Tests:** `test_demo.py`.
- **Not yet:** setup wizard and spreadsheet import (#74); business-type and region variants of the demo.

### F-020 Business types and feature enablement — Proposed
- Per-company business types controlling what is shown; hybrid broker + carrier load model. Needs an ADR.
  Outline in `IMPLEMENTATION_PLAN.md` → Later.

### F-021 – F-026 M1 broker flow — Planned
- Order and recipe in `IMPLEMENTATION_PLAN.md` → M1. Carrier compliance follows ADR-0005 and
  `docs/integrations/CARRIER_COMPLIANCE.md`. No briefs yet.

### F-027 Billing — Partially Implemented
- **Brief 0020 part a:** `vecto/services/billing.py` (draft ERPNext Sales/Purchase Invoices from a load, party links
  on first use, undo Billing on a cancelled customer invoice), `vecto/api/invoice.py`, custom field
  `vecto_load_order`, TMS Settings line Items, the Vecto Finance Role Profile (`install.setup_billing`), demo invoices.
  **Tests:** `test_billing.py`, `test_demo.py`, `test_mcp_contract.py`.
- **Brief 0020 part b:** Load Form → Billing tab (`frontend/src/components/loads/LoadBillingTab.vue`); tests
  `billingTab.test.ts`, `writePreviewDialog.test.ts`.
- **Brief 0038 part 1:** charge codes (`Accessorial`, module Vecto Rating, `vecto/vecto_rating/`) on their own
  Items, planned and unplanned charges with approval (`vecto/services/charges.py`, `vecto/api/charge.py`), a line per
  charge code, supplemental invoices, the carrier bill tolerance and draft-or-submit (`services/billing.py`,
  `vecto.api.invoice.create_supplemental`), patches `v0_2.charge_codes` and `v0_2.charge_invoice_links` (charges billed before the upgrade stay on their invoice). **Tests:** `test_charges.py`,
  `test_billing.py`, `test_mcp_contract.py`.
- **Brief 0038 part 2:** a customer and a carrier rate per charge (`carrier_rate`, `carrier_total`,
  `default_carrier_amount`; patch `v0_2.charge_carrier_rate`), who added a charge and when (`added_by`, `added_on`;
  patch `v0_2.charge_added_by`), the Billing tab's charges (`charges.load_charges` in `vecto.api.load.get`),
  Charges to Approve (`charges.pending_list`, `vecto.api.charge.pending`), charge code save
  (`vecto.api.charge.save_code`). SPA: `components/loads/LoadBillingTab.vue`, `AddChargeDialog.vue`,
  `ChargeDecisionDialog.vue`, `InvoiceDialog.vue`, `pages/ChargesToApprove.vue` (Finance in the sidebar),
  `pages/settings/SettingsChargeCodes.vue`, the Billing card in `SettingsVecto.vue`, `modules/charges.ts`; charge rows
  named in the load's activity (`services/load_activity.py`). **Tests:** `test_charges.py`, `test_load_activity.py`,
  `test_mcp_contract.py`, `billingTab.test.ts`, `modules/charges.test.ts`, `record/liveActivity.test.ts`.
- **Brief 0040 part 1:** the Billing Queue (boards 28, 210–210b): `services/billing_queue.py` (`queue`,
  `create_invoices`), tools `vecto.api.billing.queue` and `create_invoices`; a customer invoice needs the POD and a
  customer rate (`billing.sales_blockers`, codes `NO_POD`, `NO_CUSTOMER_RATE`; `NO_POD` also on a Sales Invoice made
  in Desk, `billing.check_sales_invoice_pod` on `before_insert`), shown on the Billing tab as Missing
  for Billing with Mark POD Received (boards 209, 209a; `invoice_blocked` on the load). SPA: `pages/BillingQueue.vue`
  (Finance in the sidebar), `components/billing/CreateInvoicesDialog.vue`, `modules/billingQueue.ts`. The demo marks
  the POD received before it invoices. **Tests:** `test_billing_queue.py`, `test_billing.py`, `test_mcp_contract.py`,
  `test_ui_registry.py`, `modules/billingQueue.test.ts`, `components/billing/createInvoicesDialog.test.ts`,
  `billingTab.test.ts`.
- **Brief 0040 part 2a (backend):** freight bills in the new Vecto Billing module (`vecto/vecto_billing/`): Freight
  Bill (UUIDv7, FB- numbers from Document Numbers), Freight Bill Line, Freight Bill Status (configurable, categories
  Received, Disputed, Approved, Posted, Cancelled; a starting set on install and migrate). `services/freight_bill.py`:
  entry with the duplicate invoice check (also on a plain save), the per-line audit against the load's carrier side
  (`billing.tolerance`, the same rule as the whole-bill check), approve into the Purchase Invoice with the approved
  amounts (`billing.purchase_invoice(lines=…)`), Accept adding an approved carrier charge, dispute, resolve, Approve
  Matched, Posted and back to Received from the Purchase Invoice's events. Tools `vecto.api.freight_bill.*`.
  **Tests:** `test_freight_bill.py`, `test_mcp_contract.py`.
- **Brief 0040 part 2b (screens):** Finance → Freight Bills (`pages/FreightBills.vue`, views To Review and All Bills,
  Record Preview, Approve Matched), New Freight Bill (`components/billing/NewFreightBillDialog.vue`), the bill page
  (`pages/FreightBillPage.vue`: lines against the agreed rate with Accept or Cut and the approved amounts, checks,
  Approve, Dispute with the message to copy, Record Corrected Bill, Accept As Billed, the Purchase Invoice and its
  payment), Carrier Pay on the load's Billing tab (`components/billing/LoadCarrierBills.vue`) and the per-line
  tolerance wording in Settings → Vecto Settings. A later bill on a hand-entered total matches new charges by code.
  **Tests:** `modules/freightBills.test.ts`, `components/billing/approveMatchedDialog.test.ts`,
  `createInvoicesDialog.test.ts`, `test_freight_bill.py`, `test_ui_registry.py`.
- **Brief 0040 part 2c:** Settings → Freight Bill Statuses (`pages/settings/SettingsBillStatuses.vue`, the Load
  Statuses screen for a second kind), on one shared service `services/status_settings.py` that Load Statuses now uses
  too, with tools `vecto.api.freight_bill_status.search`, `save`, `reorder`; a category keeps one active freight bill
  status in Desk too. Dispute refuses a bill changed since its preview and records the previewed amount; a blank Bill
  Date is the previewed one; the invoice file is a PDF or an image, and a failed upload says why; Carrier Pay follows
  freight bill updates. **Tests:** `test_freight_bill.py`, `test_settings_screen.py`, `test_mcp_contract.py`,
  `pages/settings/settings.test.ts`, `components/billing/newFreightBillDialog.test.ts`.
- **Freight bill tax and review fixes:** `tax` and `payable_total` on Freight Bill; `billing.set_freight_tax` and
  `purchase_tax_template` post the tax through ERPNext's purchase tax template; `freight_bill.check_purchase_invoice`
  holds the invoice to approved plus tax at submit; patch `v0_2/freight_bill_payable` fills in existing bills. A plain
  insert starts Received (`reset_plain_insert`); status category and default changes lock against bills moving in
  (`status_settings.other_default`). The list pages open the New dialog from a link once their first answer is in
  (`list/useRecordList.ts`). **Tests:** `test_freight_bill.py`, `test_mcp_contract.py`, `list/listRoute.test.ts`.
- **Plain-save allow-list:** a saved Freight Bill changed in Desk, REST or the generic tools may change only the
  fields `freight_bill.PLAIN_EDITABLE` lists for its status category (`check_plain_edit`). **Tests:**
  `test_freight_bill.py` (`test_a_plain_save_*`).
- **Not yet:** credit notes from Vecto, auto-invoice on delivery.

### F-028 Composable UI (ADR-0010) — Partially Implemented
- **Brief 0023:** manifests and Space contracts (`vecto/ui/schema/`), registry (`vecto/services/ui_registry.py`,
  hook `vecto_ui_manifests`), standard Vecto Space (`vecto/ui/spaces/vecto.json`, hook `vecto_ui_spaces`, **Vecto
  Space** DocType synced on migrate by `services/ui_spaces.py`), tools `vecto.api.ui.registry|space`; SPA
  `src/registry/core.ts`, `stores/space.ts`, `components/space/BlockHost.vue`, `pages/SpacePage.vue`, sidebar from
  the Space. **Tests:** `test_ui_registry.py`, `test_mcp_contract.py`, `space.test.ts`, `navigation.test.ts`,
  `shell.test.ts`. Guide: `docs/ui/REGISTRY.md`.
- **Brief 0024:** blocks bound to each other: `gives`, `contexts` and `bindings` in the contracts,
  `ui_spaces.binding_problem` (sync, save and serving; state `needs_context`), component `vecto.load.summary`
  (`components/loads/LoadSummary.vue`, sharing `LoadGlance.vue` with the Record Preview); SPA `src/registry/context.ts`
  and `src/registry/data.ts` (`useBlockData`). **Tests:** `test_ui_registry.py`, `test_mcp_contract.py`,
  `registry/context.test.ts`, `registry/data.test.ts`, `components/space/bindings.test.ts`.
- **Brief 0025:** Home is the first standard page with several blocks: `refreshAll()` in the data layer behind one page
  Refresh (`R`), and blocks stack below 1024 px. **Tests:** `registry/data.test.ts`, `components/loads/home.test.ts`.
- **Brief 0031 part 1:** realtime refresh. `frontend/src/realtime/` (one socket per tab, rooms, 2 s throttle, hidden-tab
  and busy holds, polling fallback at TMS Settings' Refresh Interval); `useBlockData(..., { doctypes })`; manifest
  `refresh` as a list of modes (`ui_registry.refresh_modes`, `schema_check` gains `anyOf`, `uniqueItems`). Home blocks,
  the Loads (all views), Carriers and Customers lists, the Load Preview, the load page and its activity, the bell and
  the compliance run screen update on their own; compliance run progress sends its events (`compliance_monitor._progress`).
  **Tests:** `realtime/realtime.test.ts`, `registry/data.test.ts`, `test_ui_registry.py`, `test_spa_page.py`,
  `test_compliance_monitor.py`.
- **Brief 0031 part 2:** what the user sees (boards 192–195). The load page names someone else's change over unsaved
  edits, with See Changes and Reload, which asks before discarding (`components/record/RecordChangedNotice.vue`,
  `src/record/liveActivity.ts`); its activity marks entries by others New until seen, with an "N New" pill
  (`LoadRail.vue`); the Loads, Carriers and Customers lists say "N loads updated" with Refresh while rows are selected
  (`SelectionBar.vue`, `useLive().held`); the sidebar footer shows "Offline · updating every N s" while realtime is down
  (`components/shell/ConnectionStatus.vue`). **Tests:** `record/liveActivity.test.ts`, `components/realtimeUi.test.ts`,
  `components/loads/loadForm.test.ts`, `realtime/realtime.test.ts`.
- **Brief 0039:** block states (boards 213–218). One state per cause instead of "Component unavailable":
  Vecto was updated (a failed import of the block's code, or a server that knows a component this build doesn't), one
  bar under the top bar when the deployed build differs or several blocks wait for it, Couldn't Load with Try Again,
  Report Problem and Copy Details (Report Problem leads after two failures), Not Installed naming the app, No Access
  naming the role and who to ask; Technical Details folded; Home cards keep their title. Unsaved edits are named before
  a reload (`src/unsaved.ts`, on the load page and Vecto Settings). Report Problem saves an Error Log with technical
  details only and notifies TMS Admins and System Managers (`services/ui_reports.py`, `vecto.api.ui.report_problem`,
  ten an hour per user); the deployed build is in the boot and `vecto.api.ui.build`, checked on focus, on reconnect
  and every five minutes (`src/build.ts`). SPA: `components/space/BlockState.vue`, `blockStates.ts`,
  `ReportProblemDialog.vue`, `BlockHost.vue`, `components/shell/UpdateBar.vue`. **Tests:** `test_ui_reports.py`,
  `space.test.ts`, `blockStates.test.ts`, `reportProblemDialog.test.ts`, `build.test.ts`, `unsaved.test.ts`.
- **Limitations:** a route binding has no record yet (no Space page carries one in its URL); the Tender and Billing
  tabs read their own data when opened. Other record pages (carrier, customer) don't show the changed notice yet.
- **Not yet:** Composer, Custom and Personal Spaces, versions, resolver and layers, extension bundles, record layouts,
  AI customisation.

### F-022 Carriers and compliance (brief 0022) — Partially Implemented
- **Server:** Carrier compliance fields, **Carrier Document Type** master (defaults in `install.py`), **Carrier
  Document Detail**, equipment units and notes, Tender `compliance_override_reason`, TMS Settings
  `insurance_warning_days`; `vecto/services/carrier.py` (compliance, search, get, create, update on the shared
  `record_edit.py`, which customers now use too); tendering uses compliance and the override; tools
  `vecto.api.carrier.*`. **Tests:** `test_carrier.py`, `test_tendering.py`, `test_mcp_contract.py`.
- **UI:** Carriers registered in `vecto/ui/manifests/vecto.json` and the Vecto Space; `pages/Carriers.vue`,
  `pages/CarrierPage.vue`, `components/carriers/*`, shared `list/useRecordList.ts`, `useRecordForm.ts`,
  `recordDraft.ts`, `components/form/*`; override in `LoadTenderTab.vue`. **Tests:** `modules/carriers.test.ts`,
  `carrierForm.test.ts`.
- **FMCSA check (brief 0027 part 1, server):** **Compliance Region** (US added by `install.py` and the patch
  `vecto/patches/v0_2/add_us_compliance_region.py`, off until a key is entered; `cant_operate_state` Review or
  Blocked) and insert-only **Compliance Snapshot**; Carrier `allowed_to_operate`, `out_of_service`,
  `last_compliance_check`, `compliance_region`, set only by a check. Adapter `vecto/integrations/compliance/`
  (`base.py`, `fmcsa.py`, `registry.py`); `vecto/services/compliance_check.py` (lookup, check, reuse); reasons
  `OUT_OF_SERVICE` and `NOT_ALLOWED_TO_OPERATE` in `services/carrier.py`; refusals name the reason in
  `services/tendering.py`; tools `vecto.api.carrier.registry_lookup` and `compliance_check`. **Tests:**
  `test_fmcsa_adapter.py`, `test_compliance_check.py` with recorded answers in `vecto/tests/fixtures/fmcsa/`. Not
  tried against FMCSA yet: no key.
- **FMCSA screens (brief 0027 part 2):** `components/carriers/CarrierFmcsaPanel.vue`
  (`vecto.carrier.form.compliance.fmcsa`), `CarrierCheckHistory.vue` (`vecto.carrier.form.compliance.history`),
  `CarrierLookup.vue` in New Carrier (boot `carrier_lookup`), `fmcsaCheck.ts`; the list column
  `vecto.carrier.list.last_check` and its filter in `modules/carriers.ts`. Server: `check_summary` history and
  `registry_url`, `search_carriers(last_check=)`, `record_check` for the demo set. **Tests:** `carrierForm.test.ts`,
  `fmcsaCheck.test.ts`, `modules/carriers.test.ts`, `test_compliance_check.py`, `test_demo.py`.
- **Compliance gate (brief 0028 part 1):** `services/compliance_gate.py` (`gate`, `compliance_errors`,
  `regions_for_load`), called by `tendering.create_tender`, `tendering.respond` (accept) and
  `load_lifecycle.transition` (into Dispatched); Compliance Region `require_fresh_check`; patch
  `v0_2.block_cant_operate_carriers`; `vecto.api.load.transition(override_reason)`. **Tests:**
  `test_compliance_gate.py`.
- **Compliance gate screens (brief 0028 part 2, boards 140–148):** `complianceGate.ts` and
  `components/loads/ComplianceNotice.vue` (`vecto.load.tender.compliance`, `vecto.load.tender.answer.compliance`,
  `vecto.load.status.compliance`) in the tender and accept dialogs (`LoadTenderTab.vue`, `WritePreviewDialog.vue`
  `notice` slot) and Change Status (`ChangeStatusDialog.vue`, override reason). **Tests:** `complianceGate.test.ts`,
  `statusChange.test.ts`, `loadForm.test.ts`.
- **Daily re-checks and change alerts (brief 0029 part 1, server):** `services/compliance_monitor.py` (`run_daily`,
  `run_now`, `execute_run`, `record_changes`, `notify`, `events`, `regions_overview`, `region_summary`,
  `update_region`), called by `compliance_check.check_carrier` and `vecto.tasks.recheck_carriers` (`daily_long`);
  DocTypes Compliance Event and Compliance Run; Compliance Region `recheck_daily`, `daily_check_limit`,
  `web_key_set_on`, `web_key_set_by`; Compliance Snapshot `compliance_run`; patch
  `v0_2.compliance_monitoring_defaults`; tools `vecto.api.carrier.compliance_events`, `vecto.api.compliance_region`
  (`get`, `update`, `run_now`). Compliance messages give dates in the System Settings format. **Tests:**
  `test_compliance_monitor.py`.
- **Compliance screens (brief 0029 part 2, boards 165-175):** Settings › Carrier Compliance at `/settings/compliance`
  (`pages/SettingsCompliance.vue`, component `vecto.settings.compliance`, Space page `settings-compliance` under
  Admin › Settings for TMS Admin, System Manager and Carrier Manager; logic in `complianceRegion.ts`); Check History
  event marks (`CarrierCheckHistory.vue`, `fmcsaCheck.eventLine`); bell notifications with a body, who checked and a
  state-coloured dot (`NotificationsPanel.vue`, `notifications.ts`, `stores/notifications.ts`; alerts carry
  `source_doctype` Compliance Event and no sender for daily runs); carrier and region notifications open in the SPA;
  the breadcrumb adds a page's title when the sidebar names it differently. **Tests:** `complianceRegion.test.ts`,
  `notifications.test.ts`, `fmcsaCheck.test.ts`, `navigation.test.ts`, `test_ui_registry.py`,
  `test_compliance_monitor.py`.
- **Compliance policies (brief 0030 part 1, server):** `services/compliance_policy.py` (`RULES`, `fixed_rules`,
  `policies_for`, `get_policy`, `update_policy`, `set_default_region`, `ensure_policy`, `validate_policy`); DocTypes
  Compliance Policy and Compliance Policy Rule (Vecto Carrier); `carrier._compliance` takes each finding's action
  from the carrier's region policy (the default region's when it has none) and the state is the worst one; state
  `expiring` renamed `warning`; TMS Settings `default_compliance_region` replaces `insurance_warning_days`; install
  `create_default_compliance_policies`, a policy for every new region; patch `v0_2.compliance_policies`; tools
  `vecto.api.compliance_region.update_policy` and `.set_default`, the policy in `.get`. **Tests:**
  `test_compliance_policy.py`, `test_carrier.py`, `test_mcp_contract.py`.
- **Compliance policy screen (brief 0030 part 2, boards 186–191):** the Compliance Policy tab of Settings › Carrier
  Compliance (`components/compliance/PolicySection.vue`, `PolicyEffect.vue`, `compliancePolicy.ts`), the Default
  Region picker and badge (`pages/SettingsCompliance.vue`), the policy rule and "For dispatch" line on the carrier's
  Compliance tab (`CarrierComplianceTab.vue`). Server: `get_policy` gives each rule's allowed actions, help and
  carrier count, the carrier states and who saved it; Insurance Missing and Expired take Block or Review only (patch
  `v0_2.insurance_rules_block_or_review`); `update_policy` and `set_default_region` return `blocked_loads` and notify
  the dispatchers of open loads whose carrier becomes Blocked (`_notify_dispatchers`; a policy save only); a policy
  save records a `POLICY_CHANGED` Compliance Event per moved carrier (`_record_events`), shown in Check History;
  reasons carry the rule label, and on one carrier the region and who set the rule (`rule_set_by`, Version log).
  **Tests:** `compliancePolicy.test.ts`, `carrierForm.test.ts`, `complianceRegion.test.ts`,
  `test_compliance_policy.py`.
- **Not yet:** registry correction (Q44), regions from the load's stops,
  insurance data and fraud signals; claims; scorecards; expiry reminders.

### F-029 Facilities (brief 0035) — Partially Implemented
- **Server:** TMS Location moved to the **Vecto Facility** module (`vecto/vecto_facility/`) with **TMS Location Hours
  Detail** (receiving and shipping per weekday), **TMS Location Contact Detail**, Holiday List, appointment rules, free
  time, dock notes; patch `vecto/patches/v0_2/facility_contacts_and_hours.py` (old phone and hours text). Stops have
  Actual Departure. `vecto/services/facility.py` (validation, search with 90-day figures, get, create, update on
  `record_edit.py`, stop warnings); load create and update return `warnings`; tools `vecto.api.facility.*`. TMS
  Settings Map Style URL and Map API Key (`settings.map_style`). **Tests:** `test_facility.py`, `test_mcp_contract.py`,
  `test_ui_registry.py`.
- **UI:** Facilities in the manifest and the Vecto Space; `pages/Facilities.vue`, `pages/FacilityPage.vue`,
  `components/facilities/*`, `components/map/VectoMap.vue` (MapLibre GL JS, OpenFreeMap by default), `facilityEdit.ts`,
  `modules/facilities.ts`; stop warnings in the load save preview and after New Load; Actual Departure in Record
  Actual Time. **Tests:** `modules/facilities.test.ts`, `facilityEdit.test.ts`.
- **Not yet:** dated hours, geocoding, detention charges, dock notes on load stops and rate confirmations, facilities in
  Search Everything, a dark map style.

### F-030 Settings screen (brief 0037) — Partially Implemented
- **Server:** `vecto/services/settings.py` (`overview`, `update`: an allowlist of TMS Settings fields, write-only API
  keys, number formats, margin limits; `can_manage` = TMS Admin, System Manager, Administrator),
  `vecto/services/load_status.py` (`statuses`, `save`: add, rename with Frappe's rename, CATEGORY_IN_USE; `reorder` within a category),
  `services/carrier.py` (`document_types`, `save_document_type`), `services/layout.py` (`admin_view`,
  `save_admin_layout`), `numbering.peek`; tools `vecto.api.settings.*`, `vecto.api.load_status.*`,
  `vecto.api.carrier_document_type.*`, `vecto.api.role_layout.*`. **Tests:** `test_settings_screen.py`,
  `test_mcp_contract.py`, `test_ui_registry.py`.
- **UI:** Space pages `settings` (Load Statuses, the sidebar's Settings item), `settings-numbers`,
  `settings-documents`, `settings-layouts`, `settings-vecto`, with `settings-compliance`; `components/settings/
  SettingsFrame.vue` (section list, breadcrumb), `pages/settings/*`, `settings.ts`; `secondaryNav.ts` folds the app
  sidebar to the rail beside a page sidebar. **Tests:** `pages/settings/settings.test.ts`.
- **Not yet:** Transition Rules (brief 0034 part 2), Fuel Surcharge, Accessorials, Integrations, the AI sections,
  Customize, load document requirements, a user's own layout from the admin side, Billing tolerance.
