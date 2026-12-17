# Task 0023: Component registry, manifests and the default Vecto Space from configuration
Issue: #175 · Branch: `feat/0023-ui-registry` · Phase: v0.1.0 · Modules: Vecto (`vecto/ui/`, `vecto.api.ui`,
Vecto Space DocType), UI (`frontend/src/registry/`, shell)
Depends on: ADR-0010 (accepted, amended on #167) phases 1 and 3; 0010 (shell); 0012 and 0021 (lists built as parts).
Canvas: P01 Space switcher (single Space for now), P04 Space Designer (the definition it edits), P12 Component
Library (the registry it lists), WsCanvas (block states).

## Goal
The first real piece of ADR-0010: every screen Vecto shows in its sidebar comes from a **registered component**
placed as a **block** on a **page** of the standard **Vecto Space**, read from configuration, not hard-coded. Core
Vecto registers its components through the same manifest contract another app will use. Nothing changes for users:
the sidebar, Home, Loads and Customers look and work as today, at the same URLs.

## Decisions (ADR-0010, applied here)
- Dotted IDs `<app>.<domain>.<name>`; component versions are semver, separate from the ID; block instances have
  UUIDs; duplicate registrations are rejected (§1).
- Standard Spaces are JSON in the app repository, synced into the database on migrate, read-only on a site (§11).
- Missing or incompatible components are preserved and render as placeholders, never dropped or hidden (§4).
- Customisation never grants data access: capability hints only hide what the user can't use; every request is
  still checked on the server (§8).
- One PR (AGENTS.md §5, soft cap about 1,500 lines excluding tests, docs and generated JSON).

## In scope
### Server
- **Manifest contract** `vecto/ui/schema/manifest.schema.json` (JSON Schema) and **`vecto/ui/manifest.py`**:
  - A manifest: `{app, sdk: "^1.0", components: [...]}`. A component: `id`, `version`, `title`, `description`,
    `kind` (`page` | `list` | `record` | `widget` | `action`), `props` (JSON Schema for its configuration, defaults
    included), `contexts` (record types it accepts, e.g. `Load Order`), `refresh` (`realtime` | `poll` | `none`),
    `chat` (bool), `capabilities` (`[{doctype, ptype}]` hints).
  - Validation: ID pattern `^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$`, the first segment equals the declaring app, semver
    version, schema-valid props; errors name the app, file and component.
- **Registry** `vecto/ui/registry.py`: collects manifests from every installed app's hook `vecto_ui_manifests`
  (paths to JSON files), validates them, rejects duplicate IDs (both apps named), caches per deploy (cleared on
  migrate and `clear-cache`). Vecto's own manifest `vecto/ui/manifests/vecto.json` registers `vecto.home`,
  `vecto.load.list`, `vecto.customer.list` (each `kind: page`, full-width) and declares the list column parts as
  documentation only (registry entries for parts come with record layouts).
- **Space definition** `vecto/ui/schema/space.schema.json` and the standard Space `vecto/ui/spaces/vecto.json`:
  `{id: "vecto", title, icon, sdk, navigation: [{section, items: [{id, label, icon, page, roles?}]}], pages: [{id,
  slug, title, legacy_path?, blocks: [{instance (UUID), component, version ("^1.0"), layout: {x, y, w, h}, config}]}]}`.
  Pages: `home` (legacy `/`), `loads` (`/loads`), `customers` (`/customers`). Navigation reproduces today's sidebar
  (Home; Operations: Loads, Customers).
- **Vecto Space DocType** (module Vecto): `space_id` (unique), `title`, `icon`, `is_standard`, `app`, `definition`
  (JSON), `definition_hash`; `track_changes`; UUIDv7 name (ADR-0008). Read for all Desk users; write only through the
  sync (standard records are read-only: validate refuses changes unless the sync flag is set). Custom Spaces,
  drafts and versions are phase 4.
- **Sync** in `install.after_migrate`: each app's hook `vecto_ui_spaces` (paths to Space JSON) is validated and
  upserted by `space_id` when its hash changed; idempotent; a Space whose JSON was removed from its app is marked
  `is_standard` 0 and kept (never deleted silently), with a log line.
- **Tools** (`vecto/api/ui.py`, read-only, `@vecto_tool`):
  - `vecto.api.ui.registry()`: components the user can use (capability hints checked with `frappe.has_permission`),
    each with `id, version, title, description, kind, contexts, refresh, chat, app`.
  - `vecto.api.ui.space(space="vecto")`: the Space for this user: navigation filtered by `roles` and by the
    capabilities of each item's page; pages with their blocks; each block carries `state`: `ok`, `no_access` (the
    user lacks a capability), `needs_update` (registered, but its version doesn't satisfy the block's range) or
    `unavailable` (not registered: the app is missing or disabled). Errors: `SPACE_NOT_FOUND`.
- **Boot:** `default_space` (`vecto`).

### Frontend
- **`src/registry/`**: `core.ts` maps core component IDs to lazy Vue components (`vecto.home` → Home,
  `vecto.load.list` → Loads, `vecto.customer.list` → Customers); `space.ts` (Pinia store: loads the Space once per
  session, exposes navigation and pages).
- **`BlockHost.vue`**: renders one block by component ID inside an error boundary (`onErrorCaptured`): a failure
  shows "Component unavailable" in that block only, with the component ID and a Retry; plus the states from the
  server (`no_access`: "No Access"; `needs_update`: "Needs an update"; `unavailable`: "Component unavailable" with
  the app name). Each state has `data-part` and accessible text.
- **`SpacePage.vue`**: a page as a 12-column grid of blocks (`layout.x/w`; single full-width block today). Route
  `/s/:space/p/:page` (ADR-0010 §7) and the legacy paths from `legacy_path` (`/`, `/loads`, `/customers`) render
  through it. Record routes (`/loads/:loadRef/:tab?`, `/customers/:customerId/:tab?`) are unchanged.
- **Sidebar and breadcrumb** come from the Space navigation (`navigation.ts` keeps its helpers, fed by the Space
  instead of `NAV_ITEMS`). If the Space can't load, the shell shows the error state with Retry; no hard-coded
  fallback list.

### Docs (definition of done, ADR-0010)
- `docs/ui/REGISTRY.md`: the manifest and Space formats with a worked example of another app registering a
  component (`fleetpulse.driver.hours`) and adding it to a page; the block states; how sync works; the two JSON
  Schemas linked as the contract.
- ARCHITECTURE §9 updated from "planned" to what exists; FEATURE_REGISTRY, CHANGELOG, tool catalog rows.

## Out of scope (do NOT build)
- Composer, Custom Spaces, Personal Spaces, drafts, versions, publish, import/export (phases 4, 5).
- Layers System → App → Company → Role → User and the resolver; Preview As Role (phase 5).
- Loading other apps' frontend bundles and the SDK (phase 6); this brief registers their manifests on the server
  and shows their blocks as `unavailable` until phase 6.
- The context provider, central data layer and realtime refresh (next brief); record layouts and form tabs as
  registry parts; the Space switcher menu (one Space today); AI.

## Acceptance criteria
- [ ] Sidebar, Home, Loads and Customers look and behave as before at the same URLs; `/vecto/s/vecto/p/loads` shows
      the same Loads page.
- [ ] Removing Customers from `vecto/ui/spaces/vecto.json` and migrating removes it from the sidebar without a code
      change; restoring it brings it back.
- [ ] A manifest with a bad ID, wrong app prefix, invalid semver or props schema fails validation with a clear error;
      two apps registering the same ID are both named in the error.
- [ ] A block whose component isn't registered renders "Component unavailable" in place; one whose version range
      isn't met renders "Needs an update"; a block that throws while rendering shows its error state and the rest of
      the page keeps working.
- [ ] A user without read on Shipper doesn't see Customers in the sidebar, and a direct visit shows "No Access" in
      the block (the server still refuses the data).
- [ ] Migrate twice changes nothing the second time; standard Space records can't be edited in Desk.

## Tests to write
- `vecto/tests/test_ui_registry.py`: manifest validation cases, duplicate IDs, Vecto's own manifest loads, Space
  schema validation, sync idempotency and read-only standard records, removed Space kept and flagged,
  `vecto.api.ui.registry` / `space` per role (navigation filtered, block states), tool contract (MCP lists them).
- Frontend: `BlockHost` states and error isolation; `SpacePage` grid; sidebar from a Space fixture; legacy and
  `/s/:space/p/:page` routes resolve to the same page.

## Notes for the implementer
- Keep the existing page components as they are; they become the bodies of the registered page components. Don't
  move list code.
- No new dependencies: JSON Schema validation on the server uses the `jsonschema` package only if Frappe already
  ships it; otherwise a small validator for the subset the schemas use (document which).
- Name Mapping (PHASE_SPEC) already lists Vecto Space; add the `vecto_ui_manifests` and `vecto_ui_spaces` hooks to
  ARCHITECTURE.
