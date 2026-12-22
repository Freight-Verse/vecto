# UI registry and Spaces — developer guide

How screens get into the Vecto app at `/vecto` (ADR-0010, briefs 0023 and 0024). Vecto's own screens use exactly this
contract; another Frappe app uses it to add its own.

## The pieces
| Piece | What it is | Where |
|---|---|---|
| **Component** | A registered building block with a stable dotted ID (`vecto.load.list`), a semver version and a description of its configuration. | the app's manifest |
| **Manifest** | One JSON file per app listing its components. | hook `vecto_ui_manifests` |
| **Space** | Navigation and pages. A page is a 12-column grid of **blocks**; a block places one component with its own UUID, a version range and configuration. | hook `vecto_ui_spaces` (standard), **Vecto Space** records |
| **Binding** | Where a block's record comes from: another block, the route or a fixed record. | the block, in the Space |
| **Block state** | What the user's block can show: `ok`, `no_access`, `needs_update`, `unavailable`, `needs_context`. | `vecto.api.ui.space` |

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
   "contexts": [{"doctype": "Load Order", "required": true}],
   "refresh": ["realtime", "poll"],
   "chat": true,
   "capabilities": [{"doctype": "TMS Driver", "ptype": "read"}]
  }
 ]
}
```

Rules, checked on every migrate (an invalid manifest fails the migrate, like an invalid DocType):
- the ID matches `<app>.<domain>.<name>` and starts with the declaring app; IDs are never renamed;
- `version` is semver (`1.0.0`), separate from the ID; one ID is registered once;
- `contexts` are the record types the component **takes** (`required` when it can't work without one), `gives` the
  types it **publishes** as its selected record; see Bindings;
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
  {"instance": "9a7e…", "component": "fleetpulse.driver.hours", "version": "^1.0", "layout": {"x": 8, "y": 0, "w": 4},
   "bindings": {"record": {"from": "block", "instance": "3f1c…"}}}
 ]
}
```

- `instance` is a UUID that never changes, so a user's preferences for that block survive reordering.
- `version` is a range: `^1.0` (same major), `~1.2` (same minor), `>=1.2` or an exact `1.2.3`.
- A page with `legacy_path` (e.g. `/loads`) keeps that URL; every page is also at `/vecto/s/<space>/p/<slug>`.
- Navigation items point to page IDs and may list `roles`.

## Bindings: blocks that work together
A component declares what it `gives` and takes (`contexts`); a block says where its record comes from. This page shows
the load picked in the Loads list in a Load Summary beside it, with no code for the page:

```json
{
 "id": "dispatch",
 "slug": "dispatch",
 "title": "Dispatch",
 "blocks": [
  {"instance": "3f1c…", "component": "vecto.load.list", "version": "^1.0", "layout": {"x": 0, "y": 0, "w": 8}},
  {"instance": "b52d…", "component": "vecto.load.summary", "version": "^1.0", "layout": {"x": 8, "y": 0, "w": 4},
   "bindings": {"record": {"from": "block", "instance": "3f1c…"}}}
 ]
}
```

| `record` source | The block gets |
|---|---|
| `{"from": "block", "instance": "<UUID>"}` | the record selected in that block, on the same page |
| `{"from": "record", "doctype": "Load Order", "name": "<ID>"}` | always that record |
| `{"from": "route"}` | the record the page is opened for. No Space page carries a record in its URL yet, so a component that requires one shows `needs_context` |

`vecto.load.list` gives `Load Order`, `vecto.customer.list` gives `Shipper` and `vecto.carrier.list` gives `Carrier`:
the row open in the Record Preview.

Migrate and saving a Space refuse a binding to a block that isn't on the page, to one that gives no type the component
takes, to a fixed record of another type, and a required context with no binding. A binding that breaks later (an app
changed its component) keeps its block in place as `needs_context`. Components that aren't registered can't be
checked; their own block says "Component unavailable".

Context only names a record and never grants access: the component reads it through the permission-checked tools.

### In the component (Vue)
- A bound component gets two props: `record` (`{doctype, name, title}`, or `null` until something is selected) and
  `contextSource` (the title of the block it follows). Show an empty state for `null`.
- A component that `gives` calls `usePublishRecord(() => record)` from `src/registry/context.ts`. It returns `followed`:
  when another working block shows the record, the lists only highlight the row and don't open their own Record Preview.
- Read data with `useBlockData(method, () => args)` from `src/registry/data.ts`; return `null` while there is nothing to
  read. It returns `data`, `error`, `loading` and `refresh()`. Blocks asking for the same thing share one request; the
  answer is cached until another page opens; a network error is retried once; a request nobody waits for is aborted.
  A `PermissionError` turns the block into "No Access"; show other errors yourself.
- A page with several blocks has a Refresh button (`R`) that reads everything its blocks show through `useBlockData`
  again. Don't add your own.
- **Staying current (brief 0031).** Pass the DocTypes the result shows: `useBlockData(method, () => args, { doctypes:
  ["Load Order"] })`. A saved change to one of them reads it again, quietly (the data stays on screen meanwhile), at
  most every 2 s and not while the tab is hidden; when realtime is down, it reads again every Refresh Interval (TMS
  Settings). Which of these apply is the manifest's `refresh`: a list of `realtime` and `poll`; `[]` means only when
  asked. The older single string (`"poll"`, `"none"`) still validates. Reads outside the data layer use `useLive` from
  `src/realtime/`; its `held` counts the records that changed while the read waited, for a "N updated · Refresh" mark
  (board 194). A record page shows someone else's change over unsaved edits with `RecordChangedNotice` and
  `useLiveActivity` (board 192).
- Below 1024 px the blocks of a page stack at full width, in the order the Space lists them.

## What users see when something is wrong
| State | When | Shown |
|---|---|---|
| `no_access` | the user lacks a capability the component declares, or can't read the record it is bound to | "No Access" in the block |
| `needs_context` | the component requires a record and its binding is missing or broken | "Needs a connection" with the reason |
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
