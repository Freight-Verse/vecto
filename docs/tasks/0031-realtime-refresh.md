# Task 0031: realtime refresh
Issue: #228 · Branch: `feat/0031-realtime-refresh` · Phase: v0.2 ·
Modules: UI (`frontend/`), Vecto (`www/vecto.py` boot, TMS Settings, `ui/` manifests), Vecto Carrier
(`services/compliance_monitor.py`)
Depends on: ADR-0010 §6 (Q31, Q32), 0023 (component manifests), 0024 (the shared data layer), 0013 (load page and
activity), 0029 (compliance runs).
Canvas: boards requested in vecto-UI-mockup#34 (192 onward); part 2 waits for them.
Parts: 1 the realtime service, polling fallback and silent refresh of read-only views (no new UI pieces); 2 the
"updated" notices on records and lists, the live activity timeline and the connection status, after part 1 is
merged and the boards exist.

## Goal
Vecto's screens update on their own when someone else changes the data: lists, Home, the load page, the bell and a
compliance run's progress. A user who is in the middle of something is told there's an update and chooses when to
take it; their work is never replaced under them. When realtime isn't available, screens poll instead.

## What exists today (facts)
- **Server.** Frappe already sends, after each committed save, `doc_update` `{doctype, name, modified}` to the
  record's room and `list_update` `{doctype, name, user}` to the DocType's room (not for single or child DocTypes,
  and not during import, patches or migrate). A new Comment sends `docinfo_update` to its record's room; a new
  Notification Log sends `notification` to its user. Joining a DocType or record room (`doctype_subscribe`,
  `doc_subscribe`) checks read permission. Vecto publishes nothing itself.
- **Compliance runs** write their progress with `frappe.db.set_value` (`compliance_monitor.py`), which sends no
  event; only the run's start and end are saves.
- **SPA.** No socket connection. The bell's unread count refreshes on window focus (`AppShell.vue`). Settings › Carrier
  Compliance polls every 4 s while a run is going (`complianceRegion.ts`, `POLL_MS`). Lists refresh on R; the load
  page reads the load and its activity when it opens, after a save and after a comment.
- **Data layer** (`registry/data.ts`, brief 0024): one entry per method and arguments, with `refresh(entry)` and
  `refreshAll()`.
- **Manifests** (`vecto/ui/manifests/vecto.json`) have `"refresh": "none"` on every component; the schema allows one
  of `realtime`, `poll`, `none`.
- **Frappe UI 1.2** no longer opens a socket; apps open their own with `socket.io-client`, which Frappe UI already
  depends on (^4.5.1).

## Decisions
Answered on 2026-12-21.
1. **Connection.** **Decided:** one socket per browser tab to Frappe's realtime server, with `socket.io-client` as a
   direct dependency at the version Frappe UI already uses (DECISION_LOG row in this brief's part 1). The URL follows
   Desk: the site's origin plus `/<site>`, and in developer mode the `socketio_port` from the boot. Credentials are
   the session cookie (`withCredentials`).
2. **Events.** **Decided:** Frappe's built-in events only: `list_update`, `doc_update`, `docinfo_update` and
   `notification`. No Vecto event names. The one server change: compliance run progress is written so that it sends
   the run's `list_update` and `doc_update` (see Design).
3. **What updates.** **Decided:** each read declares the DocTypes it shows; an event for one of them refreshes it, at
   most once every **2 s** per read (events in between are merged into one refresh). While the tab is hidden nothing
   refreshes; on becoming visible again each read that had an event refreshes once.
   - **When the user is working on something, the update is shown, not applied** (2026-12-21). "Working" means: the
     record has unsaved edits, a dialog or a write preview is open, rows are selected, or an inline edit is open. The
     screen then shows that there's an update, and applies it when the user asks or when they finish (the dialog
     closes, the selection clears).
4. **Protecting the user's work.** **Decided:**
   - Read-only views (Home blocks, summaries, the bell count, run progress) update silently.
   - Lists update in place and keep the selection, scroll position, keyboard focus and open preview. A row that no
     longer matches the filter leaves; if it's the previewed row, the preview stays until the user moves on.
   - **A record with unsaved edits is never overwritten.** It shows "Changed by {name} · Reload"; Reload asks before
     discarding the edits (board 42's dialog). The save's existing `modified` check still refuses a stale save.
   - A change the user made themselves in this tab doesn't show a notice.
5. **Polling.** **Decided:** when realtime is unavailable (no realtime server, or the connection is down for more than
   10 s), reads that support it poll every **60 s**, on visible tabs only. The interval is a TMS Settings field
   (Refresh Interval, seconds, minimum 15). When the connection comes back, polling stops and every read refreshes
   once. The run screen keeps its 4 s polling only while realtime is down.
6. **Manifests.** **Decided:** each component declares the modes it supports (ADR-0010 §6): `refresh` becomes a list,
   for example `["realtime", "poll"]`; an empty list means it never refreshes on its own. The old string values stay
   valid (`"none"` is `[]`).
7. **Scope.** **Decided:** in: Home and the other data-layer blocks, the Loads, Carriers and Customers lists, the load
   page and its activity, the carrier and customer previews, the bell, and the compliance run progress. Out: chat
   streaming (#11), "who's viewing" presence, a Composer screen for refresh settings, and the load board (#30).
8. **Live record timeline.** **Decided** (2026-12-21): the load page's activity updates live: a status change, an edit
   or a comment by someone else appears at the top without a reload and is marked new until the user has seen it. The
   "Changed by … · Reload" notice names the author of the newest entry and points to it in the activity. Edits and
   status changes come from the load's `doc_update`, comments from `docinfo_update`.
9. **Boards.** **Decided:** part 2 follows boards requested in vecto-UI-mockup#34: the update notice on a record, the
   "updates available" mark on a list or block for a user who is working, the live activity timeline with new
   entries, and a small connection status ("Live" / "Offline · updating every 60 s"). Part 1 adds no visible UI.

## Design
### Part 1: the service (no new UI)
- **`frontend/src/realtime/`** (new):
  - `socket.ts`: opens the one connection after boot; reconnects with socket.io's own backoff; exposes `status`
    (`connecting`, `live`, `offline`) as a ref. In tests and with no realtime server it stays `offline`.
  - `subscriptions.ts`: `watchDoctype(doctype, cb)` and `watchDoc(doctype, name, cb)` return a stop function;
    reference-counted rooms (`doctype_subscribe` / `doc_subscribe` on first use, unsubscribe on last), rejoined on
    reconnect. `cb` gets `{doctype, name, user?, event}`.
  - `throttle.ts`: the 2 s per-read merge and the hidden-tab hold, plain functions tested with fake timers.
  - `poll.ts`: one timer for the page, ticking at the TMS Settings interval while `status` is `offline` and the tab is
    visible.
- **Data layer** (`registry/data.ts`): `acquire(method, args, { doctypes })`; the layer watches those DocTypes and
  refreshes the entry through the throttle, or on the poll tick. A refresh keeps the current data on screen until the
  new data arrives (no skeleton flash) and, as today, drops it on a permission error. An entry can be put **on hold**
  (decision 3): events mark it `stale` instead of refreshing; `release hold` refreshes it if stale.
- **Reads that aren't in the data layer** use the same pieces directly: the lists (`list/useRecordList.ts`), the load
  page and its activity, the previews, the bell (`AppShell.vue`, `notification` event plus the poll tick, keeping the
  focus refresh) and the run screen (`SettingsCompliance.vue`: its run's `doc_update` replaces the 4 s timer when
  live).
- **Lists:** the refresh reads the same page with the same filter and sort, then keeps the selection and the
  previewed row by name. While the user is working (decision 3) the list is held and marked stale; part 1 applies it
  when they finish, part 2 adds the mark.
- **Load page:** watches its load (`doc_update`, `docinfo_update`). No unsaved edits → reload the load and activity
  silently. Unsaved edits → reload only the activity and keep a `changedBy` value for part 2's notice. A `doc_update`
  whose `modified` equals what this tab just saved is its own change and is ignored.
- **Boot** (`www/vecto.py`): add `socketio_port` (developer mode only) and `refresh_interval` from TMS Settings.
- **TMS Settings:** new field `refresh_interval` (Int, "Refresh Interval (Seconds)", default 60, minimum 15, in a
  Realtime section). Read with a fallback to 60 when empty; no patch needed.
- **Compliance runs** (`compliance_monitor.py`): write progress with `doc.db_set(counts, update_modified=False,
  notify=True)` instead of `frappe.db.set_value`, so each progress write sends the run's events after commit. The
  progress writes stay as frequent as today.
- **Manifests:** `vecto/ui/schema/manifest.schema.json` accepts `refresh` as a list of `realtime` / `poll` (or the
  old string); `vecto.json` sets each component's modes (all eight: `["realtime", "poll"]`); the registry exposes them
  and the block host only wires the modes a component declares.
- **No new tools, no new DocTypes.** The MCP_AND_CHAT catalog doesn't change.
- **DECISION_LOG:** a row for `socket.io-client` as a direct UI dependency (decision 1).

### Part 2: the visible pieces (boards from vecto-UI-mockup#34)
- The record notice "Changed by {name} · Reload" on the load page (and the same component for later record pages).
- The list and block mark for held updates, e.g. "Updated · Refresh".
- The live activity: new entries animate in (respecting `prefers-reduced-motion`), are marked new until seen, and
  the notice links to the newest one.
- The connection status, where the boards put it.

## Out of scope (do NOT build)
- Chat streaming (#11), presence ("who's viewing"), typing indicators.
- Vecto-specific realtime events or a Vecto realtime server; any change to Frappe's realtime setup or nginx.
- A Composer or settings screen for refresh (the interval is a TMS Settings field in Desk for now).
- Realtime for the load board (#30), reports and Desk.
- Merging another user's edits into unsaved ones field by field.

## Acceptance criteria
- [ ] With two sessions, a status change on a load in one updates the other's Loads list, Home counts and load page
      within about 2 s, without a reload.
- [ ] A burst of 20 saves on one DocType causes at most one refresh per read per 2 s.
- [ ] A hidden tab makes no requests for events; on becoming visible each affected read refreshes once.
- [ ] A load with unsaved edits is not replaced by another user's change; the edits stay, the activity shows the new
      entry, and saving still refuses the stale `modified`.
- [ ] A list with rows selected or a dialog open isn't refreshed until the selection clears or the dialog closes; then
      it refreshes once.
- [ ] A user without read permission on a DocType receives no events for it (Frappe's room check), and a refresh that
      is refused drops the data as today.
- [ ] With the realtime server stopped, reads poll every Refresh Interval seconds on visible tabs; when it's back,
      polling stops.
- [ ] A compliance run's progress updates the run screen live, with no 4 s timer while realtime is up.
- [ ] A component whose manifest has `refresh: []` never refreshes on its own; the old string values still validate.
- [ ] Part 2: the boards' notice, held-update mark, live activity and connection status, in light and dark.

## Tests to write
- Vitest: `realtime/throttle` (merge, hidden tab, hold), `subscriptions` (reference counts, resubscribe on
  reconnect) with a fake socket, `poll` (only offline and visible), the data layer with `doctypes`, the list's
  keep-selection refresh, the load page's own-save check.
- `test_ui_manifest` (or the existing manifest test): `refresh` as a list and as the old string.
- `test_compliance_monitor`: a progress write calls `notify_update` (patch `publish_realtime` and check the events
  after commit).
- `test_boot` or the `www` test: `refresh_interval` and `socketio_port` in the boot.

## Notes for the implementer
- Frappe UI's `resources/realtime.ts` (`onDocUpdate`) shows the subscribe-and-resubscribe pattern; Desk's
  `socketio_client.js` shows the URL and the room calls. Don't import Desk code.
- `list_update` carries the user who saved; `doc_update` doesn't. Use the activity's newest entry for "Changed by".
- Keep the realtime code free of Vue components in part 1 so part 2 only adds views.
- The dev proxy (`vite.config.ts`) already forwards WebSockets for Frappe routes; add `/socket.io` to it for `yarn dev`.
- Test with `bench start` (it runs the realtime server); `bench serve` alone has none, which is how to try polling.
