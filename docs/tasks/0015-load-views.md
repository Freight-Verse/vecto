# Task 0015: Load views: View Switcher, Report, Kanban, Calendar
Issue: #TBD · Branch: `feat/0015-load-views` · Phase: M0 follow-up · Modules: UI (`frontend/`), Vecto (`vecto.api.load`)
Depends on: 0012 (list framework), 0014 (equipment, stop windows, appointment status). Canvas: "Vecto UI
foundation prototype", boards 07, 12, 13, 14 (`ReportBody`, `KanbanBody`, `CalendarBody`, `Main.dc.html`).

## Goal
The Loads module offers the canvas views beside the list, all sharing the same search and filters: Report,
Kanban and Calendar, chosen from the View Switcher in the header.

## In scope
- **View Switcher** (board 07): header button with the current view's icon and name; menu of List, Report,
  Kanban, Calendar with notes; "Your choice is remembered for this module" (saved per user in the `load-list`
  layout page from 0012). The view is part of the URL (`/vecto/loads?view=kanban`).
- **Report** (board 12): bar "Margin by Customer · Grouped by Customer · Sum of Customer Rate, Carrier Cost,
  Margin"; Show Chart / Hide Chart (bar chart of margin per customer, accessible label) and Export (CSV);
  table grouped by customer with subtotal rows (count, sums, margin %) and a total row; row click opens Record
  Preview. Server side: new read tool `vecto.api.load.summary(group_by, filters…)` returning groups with counts
  and sums for the whole filtered set (not one page).
- **Kanban** (board 13): bar "Columns from Status · same search and filters as the list · moves follow the status
  category rules"; one column per active Load Status in sequence order (dot colour, count, sum of customer rate);
  cards with load number, pickup, lane, carrier ("No carrier yet") and rate. Dragging a card onto another column
  runs the transition preview (`vecto.api.load.transition`, dry run): allowed moves show the Change Status preview
  (board 36) and commit on Confirm; refused moves show the reason from the server. Keyboard alternative: card
  menu "Move To…". Columns lazy-load beyond 40 cards.
- **Calendar** (board 14): Day / Week / Month; range label and Previous / Next / Today; Date Field (Pickup and
  Delivery, Pickup, Delivery); pickup and delivery events from stops with their appointment windows (0014),
  solid border when Confirmed, dashed otherwise (by appointment status category); overlapping events share the
  slot in lanes; Month shows up to three per day and "+N more"; event click opens Record Preview.
- Loading, empty and error states per view (boards 17–19 pattern).

## Out of scope (do NOT build)
- Grid view (board 32), Saved Views, Group By options beyond Customer in Report.
- Schedule Appointment (emails the facility): needs facility contacts and email intake.
- Undo after a Kanban move (the move is a confirmed status change; Change Status can move it on if allowed).

## Acceptance criteria
- [ ] Matches boards 07, 12, 13 and 14 by measurement at 1440 px, light and dark.
- [ ] Switching views keeps search and filters; the choice survives a reload.
- [ ] Report totals equal the sum over all filtered loads, not one page.
- [ ] A Kanban drop never changes status without the preview and Confirm; refused moves change nothing.
- [ ] Calendar shows each stop on its window in the site time zone; Month caps at three per day.

## Tests to write
- `vecto/tests/test_load_query.py`: `summary` groups and sums, filters, permissions; MCP contract test.
- Vitest: lane layout, month cells, column building from Load Statuses; `@vue/test-utils`: switcher, drop →
  preview → confirm, refused drop.
