# Task 0009: Per-role and per-user SPA layout
Issue: #TBD · Branch: `feat/0009-spa-layout` · Phase: M0 · Module: Vecto
Depends on: task 0008 merged (SPA shell at `/vecto`).

## Goal
Each user opens `/vecto` to the layout they left, on any device. A new user starts from the layout set
for their Frappe Role. An admin can lock parts of a role layout so users can't change them.

## In scope
- DocType `Vecto Layout` (+ child `Vecto Layout Lock`).
- `vecto/services/layout.py`: resolve, save, reset, lock rules.
- `vecto/api/layout.py`: thin whitelisted methods for the SPA.
- SPA: load the resolved layout on boot, save changes (debounced), "Reset to role default", lock
  indicator on locked parts.
- Default App layout created by `install.py` (+ patch for existing sites). Not a fixture (ADR-0006: users edit it).

## Out of scope (do NOT build)
- Saved list views (filters/columns shared with a role): separate brief.
- Layout editor UI for admins beyond the Desk form for `Vecto Layout`.
- Any permission effect. A layout never grants or hides data; the server checks permissions on every call.
- `@vecto_tool` / MCP exposure (layout is UI state, not a business action).

## Design
- **DocType `Vecto Layout`** (`track_changes` on, autoname `hash`):
  - `scope` Select: App / Role / User
  - `role` Link → Role (mandatory when scope = Role; standard Frappe Role, no new role concept)
  - `user` Link → User (mandatory when scope = User)
  - `page` Data: SPA route key (e.g. `home`, `load-board`, `load-list`, `load-detail`)
  - `priority` Int (Role scope only; higher wins when a user has several roles)
  - `layout_json` JSON: `{ "version": 1, ... }`. The schema of the body follows the 0008 shell components.
  - `locks` Table → `Vecto Layout Lock` (`path` Data: a key path in `layout_json`, e.g. `panels.chat.visible`). Role scope only.
  - Unique: (scope, role, page) for Role, (scope, user, page) for User, (scope, page) for App.
- **Permissions:** TMS Admin: full on all scopes. All desk users: read App/Role rows; read/write/delete
  **only their own** User rows (`has_permission` hook + `permission_query_conditions`). Users can't
  create Role or App rows.
- **Service `vecto/services/layout.py`:**
  - `get_layout(page, user=None) -> dict`: start from App, apply the highest-priority Role layout among the
    user's roles, deep-merge the User layout on top, **dropping any user value at a locked path**.
    Returns `{layout, locked_paths, source}`.
  - `save_user_layout(page, layout_json) -> dict`: validate `version` and size (cap e.g. 64 KB), strip locked
    paths, upsert the user's row, return the resolved layout.
  - `reset_user_layout(page) -> dict`: delete the user's row, return the role/app layout.
  - Role/App rows are edited in Desk; the controller only validates shape (scope fields, JSON parse, lock paths exist).
- **API `vecto/api/layout.py`:** `get(page)`, `save(page, layout)`, `reset(page)`. Thin: parse → service → shape.
  Errors as `{code, message, hint}`.
- **SPA:** fetch layout before the first render of a page; save on change (debounce ~1 s); show a lock icon on
  locked controls; "Reset to role default" in the user menu.
- **Patches:** `patches/v0_0/create_default_app_layout.py` (insert-if-missing).

## Acceptance criteria
- [ ] A user changes the layout, logs out, logs in on another browser: same layout.
- [ ] A new Dispatcher with no User row gets the Dispatcher role layout; a user with no role layout gets the App layout.
- [ ] User with two roles gets the higher-priority role's layout.
- [ ] A user's change to a locked path is not saved and the resolved layout shows the role value.
- [ ] Admin locks a path after a user already overrode it: the user sees the locked value on next load.
- [ ] Reset deletes the user's row and returns the role layout.
- [ ] User A can't read, write or delete user B's layout (Desk, REST, `/api/v2/mcp` `get_document`/`update_document`).
- [ ] A non-admin can't create or edit Role/App layouts.

## Tests to write
- `vecto/vecto/doctype/vecto_layout/test_vecto_layout.py`: resolve order, priority, locks, reset, size/version
  validation, cross-user permission denials (incl. via `frappe.client` calls).
- API contract test for `vecto.api.layout.get/save/reset` (input/output shape, error codes).

## Notes for the implementer
- Look at `frappe.model.utils.user_settings` (per-user list settings) for prior art. Don't reuse it: it has no
  role level or locks, and it isn't a DocType we can permission and audit.
- Keep the merge a plain deep-merge of dicts; arrays are replaced, not merged.

## Open questions (Anupam)
- Exact `layout_json` body (panels, widths, pinned views, chat open/closed…): fix it in 0008 or here?
- Do portal roles (TMS Customer, TMS Carrier Portal) get layouts too, or desk users only?
- Max layouts per user (one per page is assumed).
