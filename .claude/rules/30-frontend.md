---
paths:
  - "frontend/**/*.{vue,ts,js}"
---
# Vue 3 SPA and chat UI conventions

- Vue 3 Composition API + <script setup lang="ts">, Pinia for state. Stack per ADR-0004.
- Use design tokens; no hard-coded colours/spacing. Support dark mode and keyboard navigation.
- Tool results render as cards (LoadCard, CarrierCard, RateTable, Timeline, ConfirmCard).
  Reuse existing cards before creating new ones.
- Write actions from chat always show ConfirmCard (preview → Confirm/Edit/Cancel).
- Realtime via Frappe socket.io events; handle reconnect and streaming partial messages.
- Every screen has an empty state, loading state and error state.

## Repeated review findings (AGENTS.md §8)
- Stale responses: a response that arrives after the record, scope, role or filter changed is dropped (a request
  ticket or a match check), and Save stays disabled until the view on screen matches the selection.
- Live refresh and polling never overwrite unsaved edits, the baseline a diff compares against, or `modified`; a
  quiet request that supersedes a foreground one clears its loading state.
- Creating a record sends every value; a diff against a made-up baseline drops values such as Active off.
- After a write, refresh every shared store and view that depends on it (for example `session.statuses`). Watch
  identities (names, ids), not counts.
- The UI applies the server's rule, not its own reading of it; options come from DocType metadata.
- A load's totals entered by hand (`rate_override`) show and count even with no lines. Datetimes the server sends
  carry their offset (or are read in the system time zone); never parse a naive time as the browser's.
