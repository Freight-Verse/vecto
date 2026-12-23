# MCP and chat — contract and UX rules

## Part A — MCP

**Server:** Frappe's built-in MCP server (Frappe ≥ 16.54.0) at `https://<site>/api/v2/mcp`,
Streamable HTTP. Vecto runs no MCP server of its own (ADR-0007). Switch: *System Settings → AI Agents →
Enable MCP*.
**Auth:** Frappe OAuth (turn on Dynamic Client Registration in OAuth Settings) or API key/secret.
Desk users only; every call runs as that user with normal permissions.
**How agents reach Vecto:** through Frappe's 13 generic tools. Vecto actions are whitelisted methods
`vecto.api.<noun>.<verb>`: agents find them with `search_methods`, read arguments and docstring with
`get_method_schema`, and run them with `call_method`. Plain reads use `list_documents` / `get_document`.
**In-app chat:** calls the same functions in-process through `vecto/mcp/registry.py`, which presents them
to the model as named tools (`vecto.api.load.search` ↔ `vecto_load_search`).

### One definition, two doors
Each Vecto tool is one function in `vecto/api/<noun>.py` decorated with `@vecto_tool(...)` from
`vecto/mcp/registry.py`. The decorator:
- whitelists it — `methods=["GET"]` for reads (Frappe's MCP then runs it read-only and rolls back),
  `methods=["POST"]` for writes;
- registers it for the chat agent: name `vecto_<noun>_<verb>`, schema from type hints + docstring,
  annotations (read-only / destructive / idempotent);
- writes a Vecto Tool Call row (source `chat`; `mcp` when the request path is `/api/v2/mcp`; else `api`);
- turns `VectoError` into `{code, message, hint}`.

### Agent Instructions (default text)
Set on install only if *System Settings → AI Agents → Agent Instructions* is empty; never overwritten:

> Vecto (transport management) is installed. For loads, carriers, quotes, tenders, tracking and billing,
> use Vecto methods: `search_methods` with "vecto.api", then `get_method_schema`, then `call_method`.
> Vecto write methods return a preview by default (`dry_run=true`). Show the preview to the user and
> commit only after they confirm, by calling again with `dry_run=false` and a new `idempotency_key`.
> Never change Load status, Load charges or Tracking Events with `create_document`, `update_document`
> or `delete_document`.

### Guards below the tools
No door can bypass these (ADR-0007 §6): lifecycle-owned fields change only through their service;
Tracking Event, Vecto Tool Call, Compliance Snapshot/Event and EDI Message are insert-only; Load money
fields lock at the Billing category. Each guard has a test through `/api/v2/mcp`.

### Tool design rules
1. **Task-shaped, not CRUD.** A method exists for a TMS action with rules (`vecto.api.tender.send`), not
   to repeat `create_document`. Read methods only when they add joins, computed fields or summaries.
2. **Names:** method `vecto.api.<noun>.<verb>`, chat tool `vecto_<noun>_<verb>`; snake_case, stable.
   Renames keep the old name as an alias for one minor release.
3. **Docstrings are prompts.** First line starts with `READ:` or `WRITE:`, then when to use it, when NOT
   to, and what the output means. External agents see only this via `get_method_schema`. Reviewed like UI copy.
4. **Typed arguments** (type hints + Google-style docstring Args). Enums for statuses and modes as
   names validated by category. Dates ISO 8601 with time zone.
5. **Bounded output.** Lists paginate (`limit` ≤ 50, `cursor`). Return IDs + the 5–10 fields a human
   needs, plus a `url` to the record. Never dump whole documents.
6. **Annotations** set in `@vecto_tool` on every tool (used by the chat; external clients see
   `call_method` as destructive).
7. **Writes:** `dry_run: bool = True` → returns a preview (what will change, money impact, who gets
   notified). Commit repeats with `dry_run=False` and an `idempotency_key`.
8. **Errors:** structured `{code, message, hint}` — e.g. a carrier that isn't compliant, with a hint about what
   fixes it. No stack traces to the client. `CARRIER_NOT_COMPLIANT` names that family; the codes sent are
   `CARRIER_BLOCKED` (no override) and `COMPLIANCE_REVIEW` (override with a reason), each with `reasons`, the
   failing rules (brief 0028).
9. **Audit:** the decorator writes a Vecto Tool Call row for every call (secrets redacted).
10. **Tests:** each tool has a contract test: schema snapshot, permission denial, dry-run vs commit,
    idempotent replay, and one call through `/api/v2/mcp` `call_method`.

### Tool catalog
Maintained here as tools land.

| Method | Chat tool | R/W | Purpose | Service |
|---|---|---|---|---|
| `vecto.api.search.everything` | `vecto_search_everything` | R | Find loads, carriers and customers by one text, best matches first (exact, starts with, contains, other field); per type `items` (id, title, subtitle, note, tone) and `total`; only what the user may read; 2 characters or more, limit 1 to 20 per type | `global_search.search_everything` |
| `vecto.api.load.search` | `vecto_load_search` | R | Find Load Orders by text, status names (`status`), status categories (in / not in), shipper (in / not in), carrier or carrier assigned, load type, equipment, pickup dates, carrier cost present (`costed`); multi-field sort; `group_by` (rows of a group together); limit ≤ 50, cursor; returns `total`, list fields (money, dispatcher, equipment, miles, weight + unit) | `load_query.search_loads` |
| `vecto.api.load.summary` | `vecto_load_summary` | R | Count, sell, buy, margin and margin % per group (status, shipper, carrier, equipment, load type) and in total, per currency (never converted; flat totals only when one currency covers the group) over every load matching the search filters (including `status`) | `load_query.summarize_loads` |
| `vecto.api.load.stop_events` | `vecto_load_stop_events` | R | Pickup and delivery appointments (stops) in a date range for the loads matching the search filters; `date_field` both, pickup or delivery; window, or scheduled time plus an hour; site time; up to 500 loads (`truncated`); `start`/`end` in site time plus `local_start`, `local_end`, `time_zone_abbr` at the facility | `load_query.stop_events` |
| `vecto.api.load.overview` | `vecto_load_overview` | R | Load counts per status category (all ten, lifecycle order) and today's pickups, deliveries and loads at risk (site time) | `load_overview.overview` |
| `vecto.api.load.attention` | `vecto_load_attention` | R | What needs fixing now, most urgent first: `NO_CARRIER`, `NOT_DISPATCHED`, `CARRIER_COMPLIANCE` (one per carrier), `NOT_INVOICED` (only for users who can invoice); message, detail, where to fix it (`tender`, `carrier`, `billing`), `total`; limit ≤ 50 | `load_overview.attention` |
| `vecto.api.load.missing` | `vecto_load_missing` | R | What one load (`load_id`) or up to 50 (`load_ids`) still lack for their next step, danger first: per status category (customer, stops, times, equipment and sell rate before tendering; carrier and open tender; carrier compliance, insurance ending before delivery, not dispatched after pickup time, buy rate and appointments while Covered; actual times, proof of delivery and invoices after delivery), each with a `detail` line and `fix` (tab, action, carrier, stop). Informs only; invoice and tender checks left out for users who can't read them | `load_missing.missing`, `missing_many` |
| `vecto.api.load.mark_pod_received` | `vecto_load_mark_pod_received` | W | Set (or clear with `received=false`) a Delivered or Billing load's POD Received flag; the fix for "No proof of delivery". Preview first. Errors POD_NOT_DELIVERED, LOAD_CHANGED, NO_CHANGE | `load_edit.mark_pod_received` |
| `vecto.api.load.record_stop_time` | `vecto_load_record_stop_time` | W | Record a stop's actual arrival and/or departure (`actual`, `departure`; local to its facility), from In Transit on; the fix for "no actual pickup/delivery time" (`fix.stop`); arrival and departure give the facility's wait time. Preview first. Errors REQUIRED, DEPARTURE_BEFORE_ARRIVAL, STOP_TIME_NOT_YET, STOP_NOT_FOUND, INVALID_TIME, TIME_IN_FUTURE, AMBIGUOUS_TIME, NONEXISTENT_TIME, LOAD_CHANGED, NO_CHANGE | `load_edit.record_stop_time` |
| `vecto.api.load.get` | `vecto_load_get` | R | One Load Order summary: lane, stops (with IDs, location and place, appointment window and status category, contact), dispatcher, driver and vehicle, created, `modified`, totals and margin %, tenders, trips, recent status log, allowed transitions, blocked transitions with reasons, `missing` (as `vecto.api.load.missing`), `margin_band` (none until the load has a carrier cost), tenders with margin, band and `counters`, url; stop times in the facility's time zone (`time_zone`, `time_zone_abbr`) | `load_query.get_load` |
| `vecto.api.load.activity` | `vecto_load_activity` | R | What happened to a load, newest first: status changes (from the status log), field and stop edits (from Version) and comments; limit ≤ 50 | `load_activity.load_activity` |
| `vecto.api.load.allowed_transitions` | `vecto_load_allowed_transitions` | R | Statuses a Load Order can move to now, for the current user, with `billable` for cancellation statuses that can still be invoiced | `load_lifecycle.allowed_transitions` Each status carries its transition `rule` (brief 0034) and `blockers` (FIELDS_REQUIRED, MISSING_BLOCKS); moves the rule's roles leave out are not listed. |
| `vecto.api.load.transition` | `vecto_load_transition` | W | Move a Load Order to another status; optional `modified` from `get` refuses a stale move with `LOAD_CHANGED`; `dry_run` defaults to true, commit needs `idempotency_key`. A move into the Dispatched category checks the assigned carrier like a tender (`CARRIER_BLOCKED`, `COMPLIANCE_REVIEW`); `override_reason` from a Carrier Manager or TMS Admin dispatches a Review carrier and goes in the status log. Runs the compliance gate (brief 0028): FMCSA first when the last check is out of date and the region requires a fresh one; output `compliance_check` (`{at, reused, ran_now, result, message}`, else null) and `warnings` (`REGISTRY_OUT_OF_DATE`). | `load_lifecycle.transition` Transition rules (brief 0034) add ROLE_NOT_ALLOWED, REASON_REQUIRED, FIELDS_REQUIRED (`fields`) and MISSING_BLOCKS (`items`). |
| `vecto.api.load.add_comment` | `vecto_load_add_comment` | W | Add a plain-text comment to a load's activity (anyone who can read the load); `dry_run` defaults to true, commit needs `idempotency_key` | `load_activity.add_comment` |
| `vecto.api.load.update` | `vecto_load_update` | W | Edit a Load Order's details (allow-list, including currency); stop windows in the facility's time zone and stops until it's dispatched (ADR-0009) (add, update, reorder, remove); field-by-field preview; `modified` from `get` refuses a stale edit with `LOAD_CHANGED`; `warnings` for stops it adds or re-times when the facility is closed that day, outside its hours or on a holiday (FACILITY_CLOSED, OUTSIDE_HOURS, FACILITY_HOLIDAY; warn only); `dry_run` defaults to true, commit needs `idempotency_key` | `load_edit.update_load` |
| `vecto.api.load.create` | `vecto_load_create` | W | Create a Draft Load Order with a Pickup stop at the origin and a Delivery stop at the destination (customer, origin, destination required; currency defaults to the customer's billing currency, else the site's; dates, commodity, weight, PO, sell rate); field errors; `warnings` when a facility is closed on the pickup or delivery day (warn only); `dry_run` defaults to true and creates nothing, commit needs `idempotency_key` | `load_edit.create_load` |
| `vecto.api.load.assign_dispatch` | `vecto_load_assign_dispatch` | W | Set a load's driver, vehicle (both of the assigned carrier) and trailer number until it's Delivered; `modified` check; `dry_run` defaults to true | `load_edit.assign_dispatch` |
| `vecto.api.tender.carrier_options` | `vecto_tender_carrier_options` | R | Carriers for a load, best first: compliance (compliant, warning, review, blocked, with reasons; brief 0022), equipment, loads on this lane, last offer and the margin at it (full carrier cost); blocked carriers last; `margin_band` (low, fair, good by the TMS Settings limits, brief 0033) | `tendering.carrier_options` |
| `vecto.api.tender.create` | `vecto_tender_create` | W | Offer a load to a carrier; the load moves to Tendering; blocked carriers and duplicate open offers refused; a carrier in compliance Review needs `override_reason` from a Carrier Manager or TMS Admin (stored on the Tender, shown in the load's activity); FMCSA not answering, or no USDOT or MC, is Review with reason `REGISTRY_UNCHECKED`. Runs the compliance gate (brief 0028): FMCSA first when the last check is out of date and the region requires a fresh one; output `compliance_check` (`{at, reused, ran_now, result, message}`, else null) and `warnings` (`REGISTRY_OUT_OF_DATE`). | `tendering.create_tender` |
| `vecto.api.tender.respond` | `vecto_tender_respond` | W | Record accept (carrier and rate on the load, Covered, other offers cancelled; a second accept, or an offer to a carrier marked Do Not Use since it was sent, refused) or reject (reason; back to Planning when no offer is open). Accept runs the same gate: a carrier now in Review passes only when the tender was sent with an override reason (`COMPLIANCE_REVIEW`). Runs the compliance gate (brief 0028): FMCSA first when the last check is out of date and the region requires a fresh one; output `compliance_check` (`{at, reused, ran_now, result, message}`, else null) and `warnings` (`REGISTRY_OUT_OF_DATE`). | `tendering.respond` |
| `vecto.api.tender.counter` | `vecto_tender_counter` | W | Record a counter on a Pending tender, from the carrier or us (`side`); the tender stays Pending and its rate becomes the counter, kept in its history. Preview shows the load's margin and band now and after; LOW_MARGIN warns, never refuses. Takes the tender number; optional new expiry and notes. Errors TENDER_CLOSED, TENDER_EXPIRED, ALREADY_COVERED, INVALID_RATE, INVALID_SIDE, INVALID_EXPIRY, NO_CHANGE | `tendering.counter` |
| `vecto.api.tender.cancel` | `vecto_tender_cancel` | W | Withdraw an open tender; back to Planning when no offer is open | `tendering.cancel_tender` |
| `vecto.api.invoice.for_load` | `vecto_invoice_for_load` | R | A load's ERPNext Sales Invoices (customer) and Purchase Invoices (carrier) the user may read: status, totals, outstanding, url | `billing.load_invoices` |
| `vecto.api.invoice.create_sales` | `vecto_invoice_create_sales` | W | Draft (or, with `submit`, submitted) ERPNext Sales Invoice from a delivered load (lines = total sell); creates and links the ERPNext Customer on first use; the load moves to Billing | `billing.sales_invoice` |
| `vecto.api.invoice.create_purchase` | `vecto_invoice_create_purchase` | W | Draft (or submitted) ERPNext Purchase Invoice from a delivered load (lines = total buy), with the carrier's bill number and date; creates and links the Supplier on first use | `billing.purchase_invoice` |
| `vecto.api.customer.search` | `vecto_customer_search` | R | Find customers (Shipper) by name or code, credit status (good, near, over, none), payment terms, billing city; sort by any list column; credit used, limit and %, open loads, 90-day revenue, last pickup; limit ≤ 50, cursor | `customer.search_customers` |
| `vecto.api.customer.get` | `vecto_customer_get` | R | One customer: details, contacts, shipping addresses, ERPNext Customer and portal user, credit, last 90 days (loads, revenue, average margin, on-time once deliveries record actual times), top lanes, recent loads, activity, `modified`, `editable`, `can_edit_credit` | `customer.get_customer` |
| `vecto.api.customer.credit` | `vecto_customer_credit` | R | Credit used against the limit: open loads (no submitted Sales Invoice; billable cancellations count) + unpaid submitted invoices, each load once, in the customer's currency (other currencies counted, not added); status good, near (TMS Settings warning %), over, none. Warn only | `customer.credit` |
| `vecto.api.customer.create` | `vecto_customer_create` | W | Create a customer with details, contacts and shipping addresses; credit limit and payment terms only for finance (`NOT_PERMITTED_FIELD`); field and row errors; `dry_run` defaults to true, commit needs `idempotency_key` | `customer_edit.create_customer` |
| `vecto.api.customer.update` | `vecto_customer_update` | W | Edit a customer: details, and contacts and shipping addresses as full lists (kept by `name`, added, removed; one default address); field-by-field preview; `modified` from `get` refuses a stale edit with `CUSTOMER_CHANGED`; finance-only credit fields; `dry_run` defaults to true, commit needs `idempotency_key` | `customer_edit.update_customer` |
| `vecto.api.carrier.search` | `vecto_carrier_search` | R | Find carriers by name, MC or USDOT, compliance (compliant, warning, review, blocked), equipment, home base, insurance expiry, last FMCSA check (never, stale); sort; loads (90 days), on-time %, top lane; limit ≤ 50, cursor | `carrier.search_carriers` |
| `vecto.api.carrier.get` | `vecto_carrier_get` | R | One carrier: details, equipment with units, compliance detail, documents, links, last 90 days, recent loads, activity, `modified`, `editable`, `can_edit_compliance` | `carrier.get_carrier` |
| `vecto.api.carrier.compliance` | `vecto_carrier_compliance` | R | Whether a carrier can be tendered and why not: state (the worst action among its reasons, from its region's Compliance Policy) and reason codes with their `action` (incl. `OUT_OF_SERVICE`, `NOT_ALLOWED_TO_OPERATE`, `AUTO_LIABILITY_BELOW_MINIMUM`), `blocked_by`, insurance (amount, expiry, days left), documents per Carrier Document Type (required, expiry), `last_check`, the last 10 checks (`history`), `registry_configured`, `can_run_check`, `registry_url` | `carrier.compliance` |
| `vecto.api.carrier.create` | `vecto_carrier_create` | W | Create a carrier with details, equipment, compliance and documents; status and compliance only for Carrier Manager or TMS Admin; `dry_run` defaults to true, commit needs `idempotency_key` | `carrier.create_carrier` |
| `vecto.api.carrier.update` | `vecto_carrier_update` | W | Edit a carrier; equipment and documents as full lists; `modified` refuses a stale edit with `CARRIER_CHANGED`; compliance fields for carrier managers; `dry_run` defaults to true | `carrier.update_carrier` |
| `vecto.api.carrier.registry_lookup` | `vecto_carrier_registry_lookup` | R | Find a carrier in the regulator's registry (FMCSA in the US) by USDOT (`dot`) or MC (`mc`) number, to fill a new carrier; flags an existing Vecto carrier; needs Carrier create or write; `REGION_NOT_CONFIGURED` without a key | `compliance_check.registry_lookup` |
| `vecto.api.carrier.compliance_check` | `vecto_carrier_compliance_check` | W | Check a carrier against the registry: preview of the carrier changes and the compliance state, then commit writes a Compliance Snapshot and the carrier; reuses a check within the region's freshness window unless `force`; Dispatcher, Carrier Manager, TMS Admin; `dry_run` defaults to true, commit needs `idempotency_key`. A commit whose answer changes authority, safety, out of service, allowed to operate or insurance on file records a Compliance Event (output `event`) and, when the state gets worse or is Compliant again, notifies the people involved (brief 0029) | `compliance_check.check_carrier` |
| `vecto.api.carrier.compliance_events` | `vecto_carrier_compliance_events` | R | What changed in carriers' registry answers, newest first: kinds (`STATE_CHANGED`, `OUT_OF_SERVICE`, `BACK_IN_SERVICE`, `AUTHORITY_CHANGED`, `ALLOWED_TO_OPERATE_CHANGED`, `SAFETY_RATING_CHANGED`, `INSURANCE_CHANGED`, `POLICY_CHANGED` for a policy change that moved the carrier, with `policy_change` in words), field changes, state before and after, message (dates in the System Settings format), people notified; filter by `carrier_id` and `since`; paginated; only carriers you can read | `compliance_monitor.events` |
| `vecto.api.compliance_region.get` | `vecto_compliance_region_get` | R | The compliance regions and one region's settings, web key status (set, when, by whom; never the key), last re-check run, the carriers it affects now and its Compliance Policy (fixed rules, editable rules with action, allowed actions, threshold and how many carriers each reports, carriers by state, who saved it last, currency, whether it is the default region); Carrier Manager, TMS Admin, System Manager | `compliance_monitor.regions_overview` |
| `vecto.api.compliance_region.update` | `vecto_compliance_region_update` | W | Change a region's settings (enabled, web key, freshness, timeout, require fresh check, re-check daily, daily check limit) with a preview of their effect on carriers; can't-operate state is fixed; optional `modified` refuses a stale edit (`REGION_CHANGED`); TMS Admin or System Manager; `dry_run` defaults to true, commit needs `idempotency_key` | `compliance_monitor.update_region` |
| `vecto.api.compliance_region.run_now` | `vecto_compliance_region_run_now` | W | Start the daily re-check for one region now, in the background: Active carriers with a USDOT or MC whose check is out of date, oldest first, up to the daily limit; one run per region (`RUN_IN_PROGRESS`); TMS Admin or System Manager; `dry_run` defaults to true, commit needs `idempotency_key` | `compliance_monitor.run_now` |
| `vecto.api.compliance_region.update_policy` | `vecto_compliance_region_update_policy` | W | Change what a region's findings do: each rule's action (Block, Review, Warn, Off) and days or minimum amount; the preview gives the changes and how many carriers change state, with up to five names; the fixed rules can't be changed; Insurance Missing and Insurance Expired take Block or Review only; `AUTHORITY_TOO_NEW` and `BOC3_MISSING` stay Off (`RULE_NEEDS_DATA`); optional `modified` refuses a stale edit (`POLICY_CHANGED`); the preview lists open loads whose carrier becomes Blocked, and on commit their dispatchers get one notification each; TMS Admin or System Manager; `dry_run` defaults to true, commit needs `idempotency_key` | `compliance_policy.update_policy` |
| `vecto.api.compliance_region.set_default` | `vecto_compliance_region_set_default` | W | Make a region the default: its policy judges carriers with no USDOT or MC; the preview gives how many of them change state and the open loads of those that become Blocked (they stay on them; no one is notified); TMS Admin or System Manager; `dry_run` defaults to true, commit needs `idempotency_key` | `compliance_policy.set_default_region` |
| `vecto.api.facility.search` | `vecto_facility_search` | R | Find facilities (TMS Location) by name, city or ZIP, customer, type, state; sort by any list column; appointments, free time, and from the last 90 days: stops, average wait (arrival to departure), % over free time, on-time arrivals; limit ≤ 50, cursor | `facility.search_facilities` |
| `vecto.api.facility.get` | `vecto_facility_get` | R | One facility: address, time zone, pin, weekly receiving and shipping hours, holidays in the next 90 days (from its Holiday List), appointment rules, how to book, free time, dock notes, contacts, last 90 days, activity, `modified`, `editable` | `facility.get_facility` |
| `vecto.api.facility.create` | `vecto_facility_create` | W | Create a facility with hours (one row per day; empty day = closed; a To before From runs past midnight) and contacts; field and row errors; `dry_run` defaults to true, commit needs `idempotency_key` | `facility.create_facility` |
| `vecto.api.facility.update` | `vecto_facility_update` | W | Edit a facility; hours and contacts as full lists (kept by `name`, added, removed); field-by-field preview; `modified` from `get` refuses a stale edit with `FACILITY_CHANGED`; loads already booked keep their appointments; `dry_run` defaults to true, commit needs `idempotency_key` | `facility.update_facility` |
| `vecto.api.dispatch.board` | `vecto_dispatch_board` | R | The Dispatch Board for a day (brief 0036; default today, `mine` for the user's loads): counts (pickups, needs a carrier, not dispatched, problems), loads that need a carrier with the best match (compliant carrier, last lane rate or the target buy from the Good margin band) or the pending tender, and every pickup by hour with its state (no carrier, tender pending, covered, dispatched, problem from a danger What's Missing item). Lists up to 200 loads by load number (`shown`, `truncated`); the counts cover the whole day. A load that names equipment is never matched to a carrier without it. Errors INVALID_DATE | `dispatch.board` |
| `vecto.api.dispatch.fleet` | `vecto_dispatch_fleet` | R | The company's own fleet for a day: Active drivers and vehicles with no carrier, each driver's trip that day (on trip when In Progress), and the trip each vehicle is committed to (`busy_on`). Errors INVALID_DATE | `dispatch.fleet` |
| `vecto.api.dispatch.plan_trip` | `vecto_dispatch_plan_trip` | W | Plan a trip for a load with an own driver and vehicle: a Planned Trip on the load's pickup day; the load doesn't change. Refuses NOT_OWN_DRIVER, NOT_OWN_VEHICLE, DRIVER_BUSY and VEHICLE_BUSY (on another trip that day or still In Progress), REQUIRED (no vehicle); `dry_run` defaults to true, commit needs `idempotency_key` | `dispatch.plan_trip` |
| `vecto.api.capacity.search` | `vecto_capacity_search` | R | Truck posts for a day (Carrier Capacity, entered by hand): open posts free by the day's end, with compliance and the open loads each fits (same city and state, equipment, free by pickup) or is near (same state); Blocked carriers get no matches. Errors INVALID_DATE | `dispatch.search_capacity` |
| `vecto.api.capacity.create` | `vecto_capacity_create` | W | Post a carrier's free truck: carrier, empty city and state, free from, equipment, trucks, notes; preview first; `dry_run` defaults to true, commit needs `idempotency_key` | `dispatch.create_capacity` |
| `vecto.api.capacity.close` | `vecto_capacity_close` | W | Close a truck post (no longer free); `modified` refuses a stale close with CAPACITY_CHANGED; `dry_run` defaults to true, commit needs `idempotency_key` | `dispatch.close_capacity` |
| `vecto.api.settings.get` | `vecto_settings_get` | R | Company-wide settings (brief 0037): company, currency, accounts and invoice Items, FSC update, automation, margin band limits, Home thresholds, refresh interval, default weight unit, map style; which API keys are set (never the keys); number formats with each next number | `settings.overview` |
| `vecto.api.settings.update` | `vecto_settings_update` | W | Change those settings, TMS Admin or System Manager only; API keys are write-only (a value sets or replaces, "" clears; the preview says Set, Replaced or Cleared); number formats need a prefix or suffix. Errors NOT_PERMITTED, SETTINGS_CHANGED, FIELD_NOT_EDITABLE, INVALID_VALUE, INVALID_MARGIN_BANDS; `dry_run` defaults to true, commit needs `idempotency_key` | `settings.update` |
| `vecto.api.load_status.search` | `vecto_load_status_search` | R | Every load status with its fixed category, color, order, labels and how many loads have it now | `load_status.statuses` |
| `vecto.api.load_status.save` | `vecto_load_status_save` | W | Add a load status, or rename or change one (a rename moves loads, logs and rules with it), TMS Admin or System Manager only. A status loads use keeps its category (CATEGORY_IN_USE); statuses are turned off, never deleted; `dry_run` defaults to true, commit needs `idempotency_key` | `load_status.save` |
| `vecto.api.load_status.reorder` | `vecto_load_status_reorder` | W | Put the load statuses in a new order (boards 29a, 29b), TMS Admin or System Manager only. A status moves only within its category: each category's sequence numbers go to its statuses in the new order. Errors NOT_PERMITTED, INVALID_ORDER, NO_CHANGE; `dry_run` defaults to true, commit needs `idempotency_key` | `load_status.reorder` |
| `vecto.api.carrier_document_type.search` | `vecto_carrier_document_type_search` | R | The document types carriers keep on file: required, expires, active, and how many carriers have one | `carrier.document_types` |
| `vecto.api.carrier_document_type.save` | `vecto_carrier_document_type_save` | W | Add or change a carrier document type (the name is set when added), TMS Admin or System Manager only; `dry_run` defaults to true, commit needs `idempotency_key` | `carrier.save_document_type` |
| `vecto.api.role_layout.get` | `vecto_role_layout_get` | R | The layout everyone (App) or a role starts from on a page: each setting's value, whether the role locks it, its priority, and how many users of the role have their own layout | `layout.admin_view` |
| `vecto.api.role_layout.save` | `vecto_role_layout_save` | W | Set an App or Role layout's values, a role's locks and priority, TMS Admin or System Manager only; a locked setting overrides users' own values; `dry_run` defaults to true, commit needs `idempotency_key` | `layout.save_admin_layout` |
| `vecto.api.transition_rule.search` | `vecto_transition_rule_search` | R | Transition rules (brief 0034): from (or any) → to status, customer and load type scope, roles, reason, required fields, blocking What's Missing codes; `to_status` filter, limit ≤ 50, cursor. Errors INVALID_LIMIT, INVALID_CURSOR. |
| `vecto.api.transition_rule.get` | `vecto_transition_rule_get` | R | One transition rule, as in search. Errors RULE_NOT_FOUND. |
| `vecto.api.transition_rule.save` | `vecto_transition_rule_save` | W | Create a rule, or change one with `name` (TMS Admin, System Manager); preview first; `modified` check. A rule can't open a move the category guards forbid. Errors RULE_NOT_FOUND, NOT_PERMITTED, RULE_CHANGED, SAME_STATUS, STATUS_NOT_FOUND, MOVE_NOT_ALLOWED, DUPLICATE_RULE, INVALID_FIELD, INVALID_MISSING, INVALID_VALUE, NO_CHANGE. |
| `vecto.api.transition_rule.delete` | `vecto_transition_rule_delete` | W | Delete a rule (TMS Admin, System Manager); preview first. Errors RULE_NOT_FOUND, NOT_PERMITTED. |
| `vecto.api.ui.registry` | `vecto_ui_registry` | R | UI components registered by every installed app's manifest that the user can use: id, version, title, kind, contexts (record types it takes), gives (types it publishes), refresh, chat, app (ADR-0010) | `ui_registry.components` |
| `vecto.api.ui.space` | `vecto_ui_space` | R | A Space as the user sees it: navigation filtered by role and capability, pages with blocks, their bindings and each block's state (ok, no_access, needs_update, unavailable, needs_context with a message) | `ui_spaces.space_for_user` |

## Part B — In-app chat ("Vecto Assistant")

### Runtime
- User message → `vecto.api.chat.send` → enqueues agent run (RQ, `long` queue) → model loop with the
  in-process tool registry → streams tokens and tool events via `frappe.publish_realtime` to the user.
- LLM provider is pluggable (`integrations/llm/`): Anthropic, OpenAI, and any OpenAI-compatible
  endpoint (for example DeepSeek, Gemini or a self-hosted model). Providers and models are records in the
  Vecto AI module: company models set by admins and limited by role, and personal models a user adds with
  their own key when their role allows it and the provider is on the admin's allowed list. A chat uses the
  person's chosen model, else their role's default, else the company default. Keys stored as Password fields.
- Context sent to the model: system prompt (role, company, user role, today's date and time zone),
  the page/record the user is on, and tool results — not raw database dumps.
- Limits: max tool calls per turn, max tokens per session, per-user daily budget (Settings).
- Safety: tools only within the user's permissions; write tools always preview first; prompt-injection
  hygiene — text from emails, documents and EDI is treated as data, never as instructions.

### UX rules
- **Layout:** left nav · centre workspace (lists, load board, map) · chat as a right-side panel that
  also opens full-screen; global `⌘K` / `Ctrl+K` to ask anything from any page.
- **Context-aware:** chat knows the open record ("tender this load to the usual carrier" works on a
  Load page).
- **Generative UI cards, not walls of text:** tool results render as Load card, Carrier card, Rate
  comparison table, Timeline, Map. Each card links to the record.
- **Confirmation cards for writes:** preview with diff and money impact, buttons Confirm / Edit / Cancel.
- **Show the work:** collapsible "Used 3 tools" row per answer; links to the Tool Call audit.
- **Suggested prompts** per page (e.g. on a Load: "Find 3 carriers for this lane", "Draft rate con").
- **Forms remain first-class.** Everything the chat does is possible by hand; chat is a faster path.
- **Design system:** one token set (colour, spacing, type) shared by SPA and portal; accessible
  contrast; dark mode; responsive down to tablet for dispatch floors and phone for carrier portal.
