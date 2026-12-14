# Task 0012: Load list to the Design canvas (list framework, part 1)
Issue: #TBD · Branch: `feat/0012-load-list` · Phase: M0 follow-up · Modules: UI (`frontend/`), Vecto (`vecto.api.load`)
Depends on: 0010, 0011 merged. Canvas: "Vecto UI foundation prototype", boards 01, 03, 05, 06, 08, 09, 10, 17,
18, 19, 20, 61 (`Main.dc.html`, Loads module).

## Goal
`/vecto/loads` looks and works like the canvas list: a toolbar with search, filters and sort, a dense table with
sticky header, pinned columns and column settings, row selection, paging, and a Record Preview panel. The list
is built as a reusable framework so Carriers, Billing Queue and the other lists reuse it later.

## In scope
- **Backend: extend `vecto.api.load.search`** (additive; the tool contract stays compatible):
  - Output adds `load_type`, `dispatcher` (+ title), `weight`, `po_number`, `total_sell`, `total_buy`, `margin`,
    `margin_pct`, `modified`, and `total` (rows matching, for "All Loads · 124").
  - Filters: `status_category` and `status_category_not` (lists of categories), `shipper` / `shipper_not`,
    `carrier` or `carrier_assigned` (true/false), `load_type`, `pickup_from` / `pickup_to`.
  - `sort`: a list of `{field, dir}` from an allow-list (load number, status, shipper, pickup, delivery, carrier,
    margin, modified); default pickup date ascending.
  - Paging stays the opaque cursor; the UI pages forward and back with it.
  - Contract test and tool catalog row updated (`docs/MCP_AND_CHAT.md`).
- **Toolbar** (40 px, board 01): view title ("All Loads") with the match count; search field (240 px, search
  icon); right side: filter button with condition count, Sort, Refresh (R). Filter hover summary (board 05);
  click opens the Filter Builder (board 06): rows of Field / Operator / Value with the canvas fields that exist
  in data (Status Category, Pickup Date, Carrier, Customer, Load Type), Match All Conditions, Clear All,
  Apply Filters. Sort popover: multiple sorts, shift-click headers to add one.
- **Table** (boards 01, 10, 20): sticky 32 px header, row height by density (30 / 36 / 44 px), checkbox column
  and load number pinned left, row-actions column pinned right holding the Column Settings button; horizontal
  scroll for the rest; resizable columns; sortable headers with `aria-sort`; status badge from Load Status
  colours; money right-aligned in the site currency; selected row uses `signal-tint`.
  Columns, in canvas order where data exists: Load Number, Status, Customer, Origin, Destination, Pickup Date,
  Delivery Date, Carrier, Customer Rate, Carrier Cost, Margin, Margin %, Dispatcher, PO Number, Last Update,
  Load Type.
- **Column Settings** (board 08): find a column, Pinned and Scrolling groups, show/hide, reorder, pin/unpin,
  Row Density, Rows per Page (30 default).
- **Paging footer**: rows per page, range ("1–30 of 124"), Previous / Next.
- **Selection** (board 09): per-row and page checkboxes; selection bar replaces the toolbar's left side with
  "N Selected", Clear, and **Export Selected** (CSV of the visible columns). Assign Carrier and Update Status
  appear with their flow briefs.
- **Record Preview** (board 03): clicking a row opens the preview in the right panel (same panel as the
  assistant, 384 px, overlays below 1366 px): load number, status, lane with pickup and delivery, key fields,
  actions (Open Form View, Change Status), recent status changes. Double-click or Enter opens the load page.
  Keyboard: arrow keys move between rows, Space selects, P toggles the preview, Esc closes it.
- **States** (boards 17–19): skeleton rows, empty ("No Loads Match" + Clear Search and Filters), error with Retry.
- **Saved per user** through the 0009 layout service, page `load-list`: visible columns and order, pinned
  columns, widths, density, rows per page, sort and filters. Role layouts can set and lock them.

## Out of scope (do NOT build)
- Saved Views (named, shared or private views; board 01 menu): needs its own DocType and sharing rules.
- Grid, Report, Kanban and Calendar views and the View Switcher (boards 07, 12–14, 32).
- Group By, Share View, Import/Export menu, Customize Module.
- Bulk Assign Carrier, Update Status, Add Tag, Post to Load Board, Print, Delete (each needs a preview flow).
- Equipment, Miles and Weight columns (see open questions).

## Design notes
- Framework pieces in `frontend/src/components/list/` (ListToolbar, FilterBuilder, DataTable, ColumnSettings,
  SelectionBar, PagingFooter, RecordPreview) driven by a module definition (`frontend/src/modules/loads.ts`:
  columns, filters, sorts, preview fields); logic in plain `.ts` modules with Vitest tests.
- Filters and sorts are sent to the server; the client never filters a page.
- Status names, colours and categories come from data (ADR-0006).
- Match the canvas by measuring computed styles, as in 0010.

## Acceptance criteria
- [ ] At 1440 and 1920 px the list matches boards 01, 10 and 20; at 1280 px the preview overlays (board 61).
- [ ] Search, each filter and each sort change the server query; the count and paging stay right.
- [ ] Column changes, density and rows per page survive a reload and another browser; a role lock holds.
- [ ] Selecting rows and Export Selected produces a CSV of the visible columns for those rows.
- [ ] The preview opens on click, Enter opens the load page, Esc closes the preview; all by keyboard.
- [ ] Loading, empty and error states match boards 17–19.

## Tests to write
- `vecto/tests/test_load_query.py`: new fields, filters (incl. negatives and carrier assigned), sort allow-list,
  total; permission (users see only loads they may read).
- MCP contract test for `vecto.api.load.search` input/output.
- Vitest for the framework logic (column state, filter serialisation, paging); `@vue/test-utils` for table,
  column settings, filter builder, selection and preview.

## Notes for the implementer
- Ship as stacked PRs: (1) backend search; (2) table, column settings, paging, persistence; (3) toolbar, filters,
  sort, selection, preview and states.

## Open questions (Anupam)
- **Customer or Shipper?** The canvas says "Customer"; the DocType is Shipper (PHASE_SPEC). Label the column
  "Customer" in the UI?
- **Equipment, Miles, Weight:** Load Order has no equipment type or miles, and `weight` has no unit (AGENTS §4:
  value + UOM). Add them in a data-model brief, or leave the columns out until then?
- **Dispatcher:** show `dispatcher` (User) as the person's full name?
