# Task 0043: Reports
Issue: F-031 (Reports: margin, carrier scorecards, on-time, receivables aging; new row) · Phase: v0.2 · Modules: Vecto (TMS
Settings), `services/`, `api/`, `frontend/`
Depends on: 0038 and 0040 (invoices and freight bills), 0042 (stop times, exception reasons), 0041 (tenders, quotes).
Boards: `reports-and-analytics` 96 (Margin), 97 (Carrier Scorecards), 98 (On-Time), 99 (Receivables Aging).
Parts (each starts after the one before is merged):
- **Part 1: Reports, backend** (branch `feat/0043-reports-backend`): one report service and its read tools for all
  four reports, and the new settings.
- **Part 2: Reports, screen** (branch `feat/0043-reports-screen`): the Reports page under Finance (boards 96–99).

## Goal
Managers and finance read margin by customer and lane, compare carriers, track on-time by week and cause, and check
receivables aging, for a date range they pick, with the same numbers in the KPIs, charts, tables and export.

## What exists today (facts)
- Load Order: `status` (category from Load Status), `shipper`, `assigned_carrier`, `origin`, `destination`,
  `pickup_date`, `delivery_date`, `currency`, `total_sell`, `total_buy`, `margin`, `margin_pct`, `rate_override`,
  `miles`. Stops carry `window_start`, `window_end`, `actual_datetime` and the facility's time zone.
- Tenders record each offer to a carrier with its answer (`services/tendering.py`).
- Load Events hold check calls (brief 0042). Load Exceptions are resolved with an Exception Reason whose fixed
  category is Carrier, Shipper, Receiver, Weather, Internal, Other or Cleared.
- Customer invoices are ERPNext Sales Invoices linked from the load's charges; Shipper links its ERPNext Customer
  (`erpnext_customer`). Payments are ERPNext Payment Entries.
- No Claims module exists yet.

## Decisions (maintainer, 2026-12-28)
1. **One currency per report, picked.** A Currency picker defaults to the company's currency. KPIs, charts and
   tables count only loads and invoices in that currency; the header says how many in other currencies were left
   out. Nothing is converted.
2. **On time** means the stop's actual arrival is no later than its window end plus a grace: new setting
   **On-Time Grace** (minutes, default 30). Stops with no arrival time aren't counted; each figure shows its n.
3. **Carrier grade** comes from on-time delivery: Excellent from 95%, Good from 90%, Watch from 80%, else Poor. The
   three limits are settings (**Scorecard Excellent From**, **Good From**, **Watch From**).
4. **Two PRs**, backend first. The **Claims** column and KPI are left out until a Claims module exists.

## Proposals (for the maintainer's OK)
- **Which loads:** loads whose status category is Delivered or Closed, by `delivery_date` in the range (the board
  says "by delivery date"); Cancelled and Draft are left out. The header states the range, the basis, the currency
  and the company.
- **Range:** 30 Days, 90 Days (default), This Year, Custom From and To, in the system time zone. At most 2 years.
- **Margin (board 96):** Revenue = sum of `total_sell`, Margin = sum of `margin` (loads entered by hand with
  `rate_override` count with their totals), Margin % = margin ÷ revenue, Margin per Load. Margin by Customer: top 10
  shippers by margin; Top Lanes: origin city → destination city, top 10 by loads, with loads, revenue, margin, margin %.
- **Carrier Scorecards (board 97):** carriers with at least 5 delivered loads in the range (a setting would be
  YAGNI; the board says 5). Per carrier: loads, on-time pickup, on-time delivery, tender acceptance (accepted ÷
  answered offers to that carrier in the range), check calls on time (in-transit hours covered by a check call within
  Check Calls Every), cost per mile (sum of `total_buy` ÷ sum of `miles`, only over loads with miles; "—" when none),
  and the grade. KPIs: carriers used, on-time delivery, tender acceptance.
- **On-Time (board 98):** on-time pickup and delivery with n, late loads (any stop late), average delay of late
  stops; on-time delivery by week (Monday weeks, at most 26 bars); late deliveries by cause = the category of the
  reason on the resolved exceptions of late loads in the range (Cleared and unresolved shown as "No reason").
- **Receivables Aging (board 99):** from ERPNext submitted Sales Invoices with an outstanding amount, as of now
  (the header says when): buckets Current (not yet due), 1–30, 31–60, 61–90 and Over 90 days past due date; Overdue;
  Over 60; by customer, top 10 then Others. Days to Pay = average days from posting date to the last payment for
  invoices fully paid in the range. Only invoices in the picked currency; the company is the default company.
- **Who sees it:** TMS Finance, TMS Admin and System Manager see all four; Account Manager and Dispatcher see
  Margin, Carrier Scorecards and On-Time but not Receivables Aging. Every figure reads only records the user may
  read (`frappe.get_list`), so a user limited to some customers sees only theirs.
- **Export:** CSV of the table on screen (part 2), with formula-looking cells escaped as elsewhere.

## Part 1: Reports, backend
- `services/reports.py`: `margin(range, currency)`, `carriers(range, currency)`, `on_time(range)`,
  `aging(currency)`; one shared range and load query; Query Builder, no N+1, money with `flt(x, precision)`.
- Tools `vecto.api.report.margin`, `.carriers`, `.on_time`, `.aging` (all READ, GET), each returning
  `{range: {from, to, basis}, currency, left_out: {loads, currencies}, kpis, ...}`.
- TMS Settings: `on_time_grace_minutes` (default 30), `scorecard_excellent_from` (95), `scorecard_good_from` (90),
  `scorecard_watch_from` (80), with Settings → Vecto Settings rows.

## Part 2: Reports, screen
- **Reports** in the sidebar under Finance: tabs Margin, Carrier Scorecards, On-Time, Receivables Aging; the range
  picker (30 Days, 90 Days, This Year, Custom), the Currency picker, Export; KPI tiles, one-series bar charts with
  Frappe UI's `BarChart` (`frappe-ui/charts`, as the Loads Report view uses), each with a table view.

## Out of scope (do NOT build)
- Claims figures, mileage lookups, saved or scheduled reports, drill-down beyond opening a load or carrier, charts
  beyond the boards, currency conversion, Excel export (CSV only).

## Acceptance criteria
- [ ] Each report's KPIs, chart and table agree for the same range and currency.
- [ ] A load in another currency is left out and counted in `left_out`.
- [ ] A Website User or a role without access gets PermissionError; a user limited to some shippers sees only theirs.
- [ ] Dispatcher can't read Receivables Aging.

## Tests to write
- `vecto/tests/test_reports.py`: each figure on a small fixed data set; range edges (midnight, the last day); mixed
  currencies; loads with `rate_override` and no lines; on-time with and without grace; stops without arrival; grade
  bands at their limits; ties in top lists; aging buckets at their edges; permissions.
- Tool contract test for the four tools; frontend tests for the range, currency and export (part 2).

## Notes for the implementer
- Stop times are stored in system time and windows in the facility's local time: compare in the same zone
  (`services/tracking.py` has the helpers).
- Never compare status names: use status categories (ADR-0006).

## Open questions
- None at approval (maintainer, 2026-12-28: brief and proposals approved).
