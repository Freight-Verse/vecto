# Task 0010: Rebuild the SPA shell to the Design canvas
Issue: #TBD · Branch: `feat/0010-shell-to-canvas` · Phase: M0 follow-up · Module: UI (`frontend/`)
Depends on: 0008 and 0009 merged; DECISION_LOG 2026-12-13 (the canvas is the source of truth for mockup UI).

## Goal
The SPA's frame (sidebar, header, profile menu, assistant panel) looks and behaves like the Design canvas
**"Vecto UI foundation prototype"** (https://claude.ai/artifact/UBZx6EMbUyCmvRaBEW87Hr). Today's shell (0008, #119)
predates the canvas and differs almost everywhere. Page bodies (Home, load list, load page) keep their content
in this brief; each gets its own brief from its board later.

**Boards:** 01 (expanded sidebar), 02 (collapsed sidebar), 04 (assistant panel), 21 (Vecto AI page, for the nav
item only), 33 (role-locked layout), 50 (profile menu), 61 (laptop 1280: panels overlay). Shared source:
`project/Main.dc.html` on the canvas.

## In scope
- **Sidebar** (`nav` region), 216 px wide, 52 px collapsed, `surface` background, `line` right border:
  - Top row: the Vecto lockup (light/dark variants), linking to Home. Collapsed: the mark only.
  - **Search** button with `⌘K` hint under the top row.
  - Navigation from **one config list** (label, icon, route, section, roles). Sections and order as on the
    canvas: Home · Intake · Vecto AI, then **Operations**, **Sales**, **Finance**, **Admin**. **Only items whose
    screen exists are shown** (decision 2026-12-14); today that is Home and Loads (Operations). A section with no
    visible item is hidden. Collapsed: icons only, section titles become divider lines, every item has a tooltip.
  - Active item: `raised` fill, `line` inset border, `signal` marker on the left edge (BRAND.md).
  - Bottom: **profile button** (avatar initials, full name, first TMS role) opening the profile menu.
- **Profile menu** (board 50), built items only: Theme (Light / Dark, replaces the header toggle), Reset Layout
  to Role Default, Keyboard Shortcuts, Open Desk, Log Out. My Settings, My AI Models and My AI Usage appear with
  their screens.
- **Header**, 44 px, `surface` background:
  - Sidebar toggle (panel icon) before the breadcrumb; disabled with a lock badge and the tooltip
    "Locked by <Role> Role Layout" when `nav.collapsed` is locked (board 33).
  - Breadcrumb: section / page (e.g. Operations / Loads; Operations / Loads / L-00042).
  - Right: page actions slot (each page passes its own buttons), then the **Vecto AI** sparkle icon button
    (`⌘J`) toggling the assistant panel; locked state as for the sidebar toggle.
  - The header search box and the Light/Dark and Assistant text buttons are removed.
- **Assistant panel** (`chat` region, board 04): 384 px, resizable 300–640 px from its left edge; header 40 px with
  the sparkle, "Vecto AI Assistant", Open Full Page (hidden until board 21 is built) and Close. Body keeps
  today's empty state until the chat epic. Full screen stays as today.
- **Widths:** below **1366 px** side panels overlay the content with `shadow-overlay` (board 61; this replaces
  the 1024 px panel rule from #119). Below **1024 px** the sidebar starts collapsed and opens over the content
  (DECISION_LOG 2026-12-13). Touch targets 40 px below 1024 px.
- **Keyboard:** `⌘K` / `Ctrl+K` search, `⌘J` / `Ctrl+J` assistant, `?` shortcuts dialog, `Esc` closes the top
  overlay first (menus, then dialogs, then panels; a locked panel stays open).
- **Type and controls:** Inter 13 px base in the shell; 28 px buttons and icon buttons; every icon-only button
  has an accessible name and a tooltip (Frappe UI Tooltip).
- **Layout state (0009):** keys stay `nav.collapsed`, `chat.open`, `chat.fullScreen`; add `chat.width` (saved
  per user, lockable like the others). Narrow-screen states are never saved.
- **Brand assets:** export the Vecto lockup (light and dark) and mark used on the canvas into `docs/brand/vecto/`
  and serve them from the SPA.

## Out of scope (do NOT build)
- Page bodies to their boards: Home (22), list framework and toolbar (01, 05–10), load form (11, 23–26), status
  flows (35–38). Separate briefs.
- Search Everything palette (48): until its brief, Search goes to the load list and focuses its search box.
- Notifications bell (49) and workspace menu (51): need a data source; separate brief.
- Vecto AI page (21), chat, AI models and usage (M1 Vecto AI epic).
- Any backend change except what `chat.width` needs in the default App layout.

## Design notes
- Shell config lives in `frontend/src/navigation.ts` (items, sections, icons, roles), tested without mounting.
- Icons: Frappe UI's `lucide-*` class icons where the canvas icon matches a Lucide one; otherwise inline SVG
  copied from the canvas paths. The sparkle is the canvas's two-path sparkle (body and small star).
- Colours only from tokens (`tokens.css`); add `shadow-overlay` and any missing canvas token to `tokens.css`
  and BRAND.md in the same PR.
- Follow `.claude/skills/vecto-ui-component`. Component tests with `@vue/test-utils` (added by this brief).

## Acceptance criteria
- [ ] At 1440 px the shell matches boards 01, 02, 04 and 50 side by side (screenshots in the PR, light and dark).
- [ ] Only Home and Loads show in the sidebar; Loads sits under Operations; adding a config entry adds an item.
- [ ] Collapsing, opening the assistant, resizing it and the theme survive a reload and another browser
      (layout saved per user; theme in `localStorage`).
- [ ] With a Dispatcher role layout locking `nav.collapsed` and `chat.open`, the toggles are disabled with the lock
      badge and tooltip; Esc doesn't close a locked panel (board 33).
- [ ] At 1280 px the assistant overlays the workspace (board 61); at 768 px the sidebar starts collapsed and
      overlays when opened; everything works by keyboard.
- [ ] `⌘K`, `⌘J`, `?` and Esc behave as above.
- [ ] Frontend CI passes; server tests still pass.

## Tests to write
- Vitest: `navigation.ts` (built-only filtering, sections, role filter), shortcut handling, width rules.
- `@vue/test-utils`: sidebar expanded/collapsed, lock badge and disabled state, profile menu items, Esc order.
- Manual: headless Chrome at 768, 1024, 1280, 1440 and 1920, light and dark, compared with the boards.

## Notes for the implementer
- Read the canvas source for exact sizes and labels; where this brief and the canvas differ on layout, the canvas
  wins; data and rules still come from the repo docs (DECISION_LOG 2026-12-13).
- Split if source passes ~400 lines: (1) sidebar, profile menu, header; (2) assistant panel, widths, shortcuts.

## Open questions (Anupam)
- Profile button subtitle: first TMS role, or "Role · Company" as on board 50?
- Keep the full-screen assistant toggle (not on board 04, which offers Open Full Page instead)?
