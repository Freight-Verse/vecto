# Task 0011: Workspace menu and notifications in the sidebar
Issue: #TBD · Branch: `feat/0011-workspace-and-notifications` · Phase: M0 follow-up · Module: UI (`frontend/`)
Depends on: 0010 merged (shell matched to the Design canvas).

## Goal
The sidebar's top row matches canvas boards 01, 02, 49 and 51: the Vecto lockup with a chevron that opens the
workspace menu, and a notifications bell with an unread dot that opens the notifications panel. Both show real
data from Frappe; nothing is sample data.

## In scope
- **Workspace button** (board 51): ghost button, 32 px high, lockup + 14 px chevron; tooltip "Switch Workspace".
  Collapsed: the mark, 36 px wide. Opens a 248 px menu under it:
  - "Workspaces" label, then the current workspace: initials square (22 px, `primary`), the company name, and
    "<site> · <n> members" below (`n` = enabled desk users), with a check mark (`signal-text`).
  - Separator, **Workspace Settings** (Desk TMS Settings), **Open Desk**.
- **Notifications bell** (board 49): 28 px icon button right of the workspace button (below it when collapsed),
  red dot when anything is unread; tooltip and accessible name "Notifications · N Unread". Opens a 320 px panel
  beside the sidebar (left = sidebar width + 6 px, top 8 px):
  - Header "Notifications" and **Mark All Read** (22 px ghost button, 12 px text).
  - Up to 20 of the user's Notification Log entries, newest first: dot, subject as plain text, relative time
    ("5 min ago", "Yesterday"). Clicking one marks it read and opens its record: a Load Order in the SPA, any
    other DocType in Desk.
  - Empty state "No Notifications".
- **Data:** Frappe's own Notification Log and its whitelisted methods (`get_notification_logs`,
  `mark_as_read`, `mark_all_as_read`); unread count with `frappe.client.get_count`. Boot data gains `company`
  (user default, else global default) and `member_count`.
- Esc closes the open menu or panel; clicking outside closes it; menus close when the other opens.

## Out of scope (do NOT build)
- Switching between workspaces (one site is one workspace today); the Sandbox entry on board 51.
- Live push of new notifications (Frappe realtime): the count refreshes on load, when the panel opens and when
  the window regains focus.
- Notification preferences and new notification types.

## Design notes
- **Dot colours:** Frappe's Notification Type has no colour or severity, so the board's per-item colours
  can't come from data. Unread items use `info`, read items `line-strong`; the bell's dot uses `danger`.
- Logic in plain modules (`notifications.ts`: relative time, plain text, record route) with Vitest tests;
  components tested with `@vue/test-utils`.
- Sizes and colours from the canvas markup (`.pop`, `.mi`, `.lbl`, `.ib`), matched by measuring.

## Acceptance criteria
- [ ] Top row matches boards 01 and 02 (expanded and collapsed) by measurement.
- [ ] The menu shows the real company, site and member count; Workspace Settings and Open Desk go to Desk.
- [ ] With unread notifications the bell shows the dot and the count in its tooltip; Mark All Read clears both.
- [ ] Clicking a Load Order notification opens it in the SPA and marks it read.
- [ ] Esc and clicking outside close the menu and the panel.

## Tests to write
- `vecto/tests/test_spa_page.py`: boot has `company` and `member_count`.
- Vitest: `notifications.ts`; `@vue/test-utils`: workspace menu items, panel states (empty, unread, mark all).

## Open questions (Anupam)
- Per-item severity colours as on board 49 would need a colour on Notification Type (a Frappe DocType) or a Vecto
  mapping. Leave as unread/read for now?
