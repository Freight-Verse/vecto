# UI registry and Spaces — developer guide

How screens get into the Vecto app at `/vecto` (ADR-0010, brief 0023). Vecto's own screens use exactly this
contract; another Frappe app uses it to add its own.

## The pieces
| Piece | What it is | Where |
|---|---|---|
| **Component** | A registered building block with a stable dotted ID (`vecto.load.list`), a semver version and a description of its configuration. | the app's manifest |
| **Manifest** | One JSON file per app listing its components. | hook `vecto_ui_manifests` |
| **Space** | Navigation and pages. A page is a 12-column grid of **blocks**; a block places one component with its own UUID, a version range and configuration. | hook `vecto_ui_spaces` (standard), **Vecto Space** records |
| **Block state** | What the user's block can show: `ok`, `no_access`, `needs_update`, `unavailable`. | `vecto.api.ui.space` |

The contracts are JSON Schemas: [`vecto/ui/schema/manifest.schema.json`](../../vecto/ui/schema/manifest.schema.json)
and [`vecto/ui/schema/space.schema.json`](../../vecto/ui/schema/space.schema.json). Vecto validates them with a small
built-in checker for the keywords those schemas use (`services/schema_check.py`); a schema using anything else is
refused, so the contract can't silently stop being checked.

## Registering a component (example: another app)
An app `fleetpulse` adds a Driver Hours widget.

`fleetpulse/hooks.py`:
```python
vecto_ui_manifests = ["ui/manifest.json"]
```

`fleetpulse/ui/manifest.json`:
```json
{
 "app": "fleetpulse",
 "sdk": "^1.0",
 "components": [
  {
   "id": "fleetpulse.driver.hours",
   "version": "1.0.0",
   "title": "Driver Hours",
   "description": "Hours of service left for the load's driver.",
   "kind": "widget",
   "contexts": ["Load Order"],
   "refresh": "poll",
   "chat": true,
   "capabilities": [{"doctype": "TMS Driver", "ptype": "read"}]
  }
 ]
}
```

Rules, checked on every migrate (an invalid manifest fails the migrate, like an invalid DocType):
- the ID matches `<app>.<domain>.<name>` and starts with the declaring app; IDs are never renamed;
- `version` is semver (`1.0.0`), separate from the ID; one ID is registered once;
- `capabilities` are **hints**: a block whose capabilities the user lacks shows "No Access", and its page is left
  out of the sidebar. The server still checks every data request; a layout never grants access (ADR-0010 §8).

Until extension loading exists (ADR-0010 phase 6), another app's component is registered on the server but its
blocks show "Component unavailable" in the SPA.

## Adding it to a page
A standard Space is JSON in an app, listed in `vecto_ui_spaces` and synced into **Vecto Space** on migrate
(read-only on a site). A page with the widget beside the Loads list:

```json
{
 "id": "dispatch",
 "slug": "dispatch",
 "title": "Dispatch",
 "blocks": [
  {"instance": "3f1c…", "component": "vecto.load.list", "version": "^1.0", "layout": {"x": 0, "y": 0, "w": 8}},
  {"instance": "9a7e…", "component": "fleetpulse.driver.hours", "version": "^1.0", "layout": {"x": 8, "y": 0, "w": 4}}
 ]
}
```

- `instance` is a UUID that never changes, so a user's preferences for that block survive reordering.
- `version` is a range: `^1.0` (same major), `~1.2` (same minor), `>=1.2` or an exact `1.2.3`.
- A page with `legacy_path` (e.g. `/loads`) keeps that URL; every page is also at `/vecto/s/<space>/p/<slug>`.
- Navigation items point to page IDs and may list `roles`.

## What users see when something is wrong
| State | When | Shown |
|---|---|---|
| `no_access` | the user lacks a capability the component declares | "No Access" in the block |
| `needs_update` | the registered version is outside the block's range | "Needs an update" with the installed version |
| `unavailable` | no app registers the component (missing or disabled), or its frontend isn't loaded | "Component unavailable" naming the app |
| error | the component throws while loading or rendering | "Component unavailable" with the error and Retry; the rest of the page keeps working |

Blocks are never dropped or hidden: the configuration is preserved (ADR-0010 §4).

## Syncing
`bench migrate` runs `install.sync_ui`: it clears the registry cache, validates every manifest, and upserts each
standard Space whose JSON changed (by `space_id`, compared by hash). A standard Space that no app ships any more is
kept and marked non-standard, with a line in the migrate output. Standard Space records can't be edited or deleted on
a site; change the app's JSON instead.

## Tools
- `vecto.api.ui.registry` (R): the components the current user can use.
- `vecto.api.ui.space` (R): a Space as the current user sees it, with every block's state.
