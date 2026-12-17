# Task 0026: Search Everything — find a record or run an action from any screen (⌘K)
Issue: #189 · Branch: `feat/0026-search-everything` · Phase: v0.1.0 · Modules: Vecto (`services/global_search.py`,
`vecto.api.search`), UI (`frontend/`)
Depends on: 0010 (shell, shortcuts), 0021 (customers), 0022 (carriers), 0023 (Spaces).
Canvas: 48 Search Everything (⌘K).

## Goal
A dispatcher on the phone types a load number, PO, customer or carrier name and is on that record in seconds, from any
screen and without the mouse. The same palette opens pages and starts common actions. AI clients get the same search as
one tool instead of calling three.

## Decisions
- **Records are loads, customers and carriers**, the ones with a screen in the SPA. Locations, drivers, invoices and
  quotes join when they get one.
- **Picking a record opens its form.** The board opens the Record Preview, which exists only on list pages; the palette
  works everywhere, and a form has its own URL. Results are links, so ⌘-click opens a new tab.
- **Plain matching on the fields people know, no search index.** "Contains" matching, best matches first. Full-text search,
  typo tolerance and Frappe's Global Search index are a later step if sites outgrow this.
- **Actions live in the SPA** as a short fixed list, shown only when the user may use them. They are navigation, not tools.
- **No AI wording beyond opening the assistant.** "Ask Vecto AI Assistant" opens the panel; sending the typed text to it comes
  with the chat (#10–#14).
- **Nothing is remembered:** no recent searches or records. A shared computer would show them to the next person.
- **Built on Frappe UI's CommandPalette inside a Vecto wrapper.** It is experimental, so only the wrapper imports it
  (ADR-0004).
- One PR (AGENTS.md §5).

## Service and tool
**`services/global_search.py`**, `search_everything(query, limit=5)` →
`{query, groups: [{type, items: [{id, title, subtitle, note, tone}], total}]}`

- `type` is `load`, `carrier` or `customer`, in that order. A type the user can't read is left out, and a type with no match
  has no group. No matches at all is an empty list, not an error.
- Records come from `frappe.get_list`, so results and `total` cover only what the user may read.

| Type | Matches | `title` | `subtitle` | `note` |
|---|---|---|---|---|
| `load` | load number, PO number, and the customer, location and carrier names, as `_text_filters` does today | "L-00042" | "Dallas → Atlanta · Acme Retail" | the Load Status name |
| `carrier` | name, MC number, DOT number | "Ridgeline Freight" | "MC 731552" | compliance state |
| `customer` | name, customer code | "Acme Retail" | customer code | "3 open loads" |

- **Order in a group:** the number, code or name is exactly the query; then it starts with it; then it contains it; then, for
  loads, a match on another field. Inside each, the last changed first. This order decides which items are returned, not
  just how a page is shown.
- `tone` is the status colour's name for a load and the compliance state for a carrier; the SPA maps them as the lists do.
- The query is trimmed, and `%` and `_` in it are literal. It needs 2 characters (`QUERY_TOO_SHORT`); `limit` is 1 to 20 per
  type (`INVALID_LIMIT`).
- A fixed number of queries per call. Don't reuse `search_customers` or `search_carriers`: they compute credit and compliance
  for every match. Compute compliance for the returned carriers only. Share the text filters, so the palette and the lists
  always find the same records; make the customer and carrier lists treat `%` and `_` literally too.
- **Tool** (`vecto/api/search.py`): `vecto.api.search.everything` (R), a thin adapter, for "find Acme" or "open load 42".

## UI
- **Opening:** ⌘K / Ctrl+K and the sidebar Search button, on every screen, also while typing in a field. Not over an open
  dialog: an unsaved form there would be lost. ⌘K again or Esc closes it, and focus returns to where it was.
- **Look:** board 48: 560 px wide, 90 px from the top, 44 px input, 32 px rows with the kind at the left (Load, Carrier,
  Customer, Action, Page), the text, and a note at the right. At most 320 px of results, then it scrolls. Placeholder
  "Search loads, carriers, customers, actions…".
- **Before typing:** the actions, then the pages of the user's Space.
- **While typing:** actions and pages are filtered at once in the browser; records follow from the server 200 ms after the last
  key, and an earlier request is aborted so an old answer never replaces a newer one. With 1 character, only actions
  and pages.
- **Order on screen:** loads, carriers, customers, actions, pages. The first result is active, so typing a load number and
  Enter opens it. Enter waits for the answer to the current text rather than opening a result for an older one.
- **See All:** a group with more matches ends with "See all 23 loads", which opens the list with that search (`?q=`). It shows
  every match: the user's saved filters are set aside for that visit, as Home's category links do. It also works when that list
  is already open.

| Action | Shown when | Does |
|---|---|---|
| New Load, New Customer, New Carrier | the user may create one | opens that list with its New dialog |
| Ask Vecto AI Assistant (⌘J) | the role layout doesn't lock the panel | opens the assistant panel |
| Switch Theme | always | light or dark |
| Keyboard Shortcuts (?) | always | opens the shortcuts dialog |

- **States:** a quiet loading line that doesn't make the list jump; "No matches for “xyz”."; an error with Retry that leaves actions
  and pages usable.
- **Accessibility:** a combobox with a listbox; arrow keys, Home, End and Enter; the number of results is announced; the kind is
  text, not colour alone. Works at 768 px, in light and dark.
- `?` lists ⌘K as "Search Everything".

## Out of scope (do NOT build)
- Asking the AI from the palette, recent items, saved searches, filters inside the palette (`status:covered`), searching
  comments, documents or Frappe doctypes without an SPA screen, record actions ("Tender L-00042"), actions from other apps
  (a later ADR-0010 step), a search index.

## Acceptance criteria
- [ ] On any screen, ⌘K, a load number and Enter open that load, without the mouse.
- [ ] An exact load number, PO, customer code or MC number is the first item of its group, however many records contain it.
- [ ] A user sees only records they may read, in `total` too; a role without Carrier read gets no carriers and no error.
- [ ] Fast typing never shows or opens a result for older text.
- [ ] "See all 23 loads" opens a list of exactly those 23, and the user's saved filters are unchanged afterwards.
- [ ] Actions the user may not perform aren't offered.
- [ ] ⌘K doesn't open over a dialog, and closing the palette returns focus.
- [ ] Renaming a Load Status changes only the label shown.

## Tests to write
- `vecto/tests/test_global_search.py`: each matched field; the order exact, prefix, contains, other field, with more matches than
  the limit; `%` and `_` as text; short query and limits; totals; permissions per type and User Permissions; a query-count check;
  same matches as each list for the same text.
- `test_mcp_contract.py`: the tool is listed and returns the documented shape.
- Frontend: opening and closing, focus and the open-dialog rule; keyboard picking; actions by permission and layout lock; debounce,
  abort and Enter during loading; See All from the same and another list; empty, error and no-match states.

## Notes for the implementer
- Don't sort in Python after a `limit`: the exact match could be cut off first. Rank in the query with `frappe.qb`, or fetch
  exact, prefix and other matches as separate limited queries.
- Today `openSearch()` in `AppShell.vue` goes to the load list and focuses `#loads-search`; remove that.
- `useRecordList.ts` reads `?q=` only when the page opens; See All from the same list needs it to follow the URL, as Loads does.
- The New dialogs belong to the list pages. A one-off query parameter that the page clears after opening is enough.
- Check whether the wrapper needs `frappe-ui/experimental` stubbed in Vitest, as the Calendar view does.
- Add the tool to the catalog in `docs/MCP_AND_CHAT.md`.
