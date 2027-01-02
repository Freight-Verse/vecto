# Task 0052: Vecto AI table and chart answers, saved as reports
Issue: FEATURE_REGISTRY F-021 (Vecto AI chat: later boards) · Phase: v0.2 · Modules: Vecto AI (saved reports),
`services/`, `api/`, `frontend/`
Depends on: 0043 (Reports page), 0049 (chat core, tools, preview cards), ADR-0003 (preview, then confirm with one
key), ADR-0004 (frontend), ADR-0007 (MCP and tools), ADR-0008 (IDs and numbers).
Boards: `vecto-ai` 185 (Chat Answer · Save as Report, light and dark). Reports · From Vecto AI has no board: it is
built from the Reports page's pieces (decision 4).
Two PRs: `feat/0052-report-backend`, then `feat/0052-report-screens`.

## Goal
Vecto AI can answer with a table or a bar chart ("late deliveries by carrier, last 30 days"), and the person can
save that answer as a report. A saved report keeps the question, not the numbers: it runs again each time someone
opens it, with that person's permissions.

## What exists today (facts)
- Chat answers hold text, tool steps, preview cards, notices, problems and files (brief 0049, 0051). No table or
  chart part exists.
- The Reports page (brief 0043, boards 96–99) has fixed reports: margin, carrier scorecards, on-time and
  receivables aging, with a date range switch (30 days, 90 days, year, custom), charts with one series and a table
  view.
- The chat loads tools on demand (`load_tools`) and for the record the person is on (`_page_tools`).
- Open question Q14 (who runs scheduled jobs) belongs to brief 0053, not this one.

## Decisions (maintainer, 2027-01-02)
1. **Two briefs, reports first.** This brief is board 185; scheduled AI jobs (135) are brief 0053 and may reuse
   these answers.
2. **A safe report tool, not SQL.** A READ tool runs a small report spec through `frappe.get_list` with the
   viewer's permissions. The chat shows the result as a table or bar chart card with Save as Report. Saving stores
   the spec, never the rows. No SQL and no code from the model.
3. **Six record types, readable fields.** Load Order, Tender, Carrier, Quote, Freight Bill and Claim. Filters and
   group by on their fields; sums and averages of their number and currency fields. No password fields, child
   tables or fields above permission level 0. Money never mixes currencies: a sum or average is per currency.
4. **Reports · From Vecto AI is built without a board**, from the Reports page's own pieces, and listed as such in
   the PR.
5. **Sharing:** anyone who can chat may save. They share with Only Me or with roles they hold; TMS Admins may
   share with any TMS role. Each viewer still sees only records they may read.
6. **Two PRs:** backend, then screens.

## Proposals (for the maintainer's OK)
### The report spec and tool (PR 1)
- **Spec** (JSON, checked by `services/ai_reports.py`):
  - `doctype`: one of the six;
  - `filters`: a list of `[field, operator, value]`, with operators `=`, `!=`, `<`, `<=`, `>`, `>=`, `in`,
    `not in`, `like`, `is set`, `is not set`;
  - `date_field` and `period`: a rolling `30d`, `90d` or `year` counted from the day it runs, or a fixed `from`
    and `to` (board 185's Last 30 Days, Rolling or 20 Nov – 19 Dec 2026). The same ranges as the Reports page,
    through `reports.date_range`;
  - `group_by`: at most one field, or none for a single figure. A Link field groups by the record's title (carrier
    name, not its ID); a Select field by its option; a Date field by day, week or month;
  - `measure`: `count`, or `sum` or `avg` of a number or currency field. A currency measure is grouped by its
    currency as well;
  - `show_as`: `table` or `bar` (board 185's Bar Chart and Table).
  - A status filter uses the status *category* for Load Order (ADR-0006), never a status name.
- **Limits:** the first 50 groups, largest first (a `left_out` count for the rest); at most 10 filters; at most
  100,000 records read, else `TOO_MANY_RECORDS` with a hint to narrow the filters.
- **Tools** (`vecto/api/ai_reports.py`; the catalog rows in `docs/MCP_AND_CHAT.md`):
  - `vecto.api.ai_reports.run` (READ, `vecto_report_run`): runs a spec and returns `{rows, columns, currency,
    total, left_out, description}`, where `description` is the spec in words (Data, Period, Grouped By, Measure, as
    board 185 shows them). Codes: INVALID_VALUE, NOT_ALLOWED (a type or field outside the allow-list),
    NOT_PERMITTED, TOO_MANY_RECORDS. The chat offers it in every chat, like `load_tools`;
  - `vecto.api.ai_reports.save` (WRITE): saves a spec with its name and who can see it. Dry run first;
  - `vecto.api.ai_reports.update` (WRITE): rename, change who sees it, or change the date range, by its owner;
  - `vecto.api.ai_reports.delete` (WRITE, destructive): by its owner or a TMS Admin;
  - `vecto.api.ai_reports.list` (READ): the reports the person may open, with cursor paging;
  - `vecto.api.ai_reports.open` (READ): a saved report run now for the person opening it.
- **Vecto AI Saved Report** (module Vecto AI, UUIDv7, `track_changes`, a configurable number such as `AIR-00001`
  per ADR-0008): `title` (Report Name), `spec` (JSON, service-owned), `show_as`, `conversation` and `message` (the
  chat it came from; the chat keeps its answer as it was, board 185's Source), `only_me` (Check), `roles` (Table
  MultiSelect of roles, its own child table as Suggested Actions do, not Has Role, so disabling a role can't open
  it to everyone), and the owner. Read permission: the owner, and people holding one of its roles when `only_me`
  is off. A plain save through Desk or REST can't change `spec` or the owner.
- **Running with the viewer's permissions:** `open` and `run` always read as the person asking, through
  `frappe.get_list`. A viewer who can't read the record type gets NOT_PERMITTED, not an empty report.

### Screens (PR 2)
- **The answer card** in the chat: a table or a one-series bar chart, with the spec in words above it, and Save as
  Report. It reuses the Reports page's chart and table pieces.
- **Save as Report** (board 185): Report Name, Show As (Bar Chart or Table), Date Range (Rolling or the fixed dates
  shown), What It Shows (Data, Period, Grouped By, Measure), Who Can See It (Only Me or the roles the person may
  share with), the preview (Report, Where, Who Can See It, Source), then Save Report. "Saves the question, not the
  numbers. It runs again each time someone opens it, with their permissions."
- **Reports · From Vecto AI:** a tab on the Reports page, shown to anyone who can open at least one saved report.
  A list (name, made by, who can see it, last opened). Opening one runs it and shows the table or bar chart with
  the date range switch. Its owner renames it, changes who sees it or deletes it, each with a preview. An empty
  state says how to make one from a chat answer.

## Out of scope (do NOT build)
- Scheduled AI jobs (brief 0053).
- Charts other than one-series bars; pie, line and stacked charts.
- Joins across record types, child-table fields, formulas, or more than one group by.
- Exporting saved reports (the Reports page's export stays as it is).
- Frappe's Report Builder or Desk reports.

## Acceptance criteria
- [ ] Asked "late deliveries by carrier in the last 30 days", Vecto AI answers with a bar chart card; Save as Report
  previews, then saves, and the report shows in Reports · From Vecto AI.
- [ ] A Dispatcher it is shared with sees only the loads they may read; a role without read on Load Order gets
  NOT_PERMITTED.
- [ ] A rolling range counts from the day it is opened; a fixed range stays fixed.
- [ ] A spec naming another record type, a password field or a child table is refused with NOT_ALLOWED.
- [ ] Sums of money are per currency, never added across currencies.
- [ ] Only its owner renames, reshares or deletes a report; a TMS Admin may delete any. Sharing with a role the
  person doesn't hold is refused, except for a TMS Admin.
- [ ] Nobody else can list or open an Only Me report, through Vecto, Desk or REST.

## Tests to write
- `vecto/tests/test_ai_reports.py`: each record type; filters and operators; rolling and fixed ranges; group by
  Link (by title), Select and Date; count, sum and avg; currencies kept apart; the 50-group cap and `left_out`;
  TOO_MANY_RECORDS; NOT_ALLOWED cases; a viewer limited by User Permissions; save, update and delete (dry run,
  commit, idempotent replay); sharing rules; a plain Desk save can't change `spec`; a disabled role doesn't open a
  report to everyone; a Website User; contract tests for every tool.
- `vecto/tests/test_chat.py`: the report tool in a chat answer becomes a table or chart part.
- Frontend: the card, the Save as Report dialog and its preview, the From Vecto AI tab (list, open, empty, error).

## Notes for the implementer
- Reuse `reports.date_range` and the Reports page's chart and table pieces; don't add a chart library.
- The allow-list lives in one place in `services/ai_reports.py`; field checks come from DocType metadata.
- Catalog rows in `docs/MCP_AND_CHAT.md`; FEATURE_REGISTRY, CHANGELOG, DECISION_LOG (the allow-list and the
  sharing rule), HANDOVER.
- AGENTS.md's module table (Vecto AI's DocTypes) is the maintainer's to update.

## Open questions
- None at approval (maintainer, 2027-01-02: decisions and proposals approved).
