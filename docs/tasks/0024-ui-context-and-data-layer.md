# Task 0024: Context between blocks and a shared data layer
Issue: #182 · Branch: `feat/0024-ui-context` · Phase: v0.1.0 · Modules: Vecto (`vecto/ui/`, `services/ui_*`),
UI (`frontend/src/registry/`, `components/space/`)
Depends on: 0023 (registry, Spaces, BlockHost), ADR-0010 §1 (data layer, Q29) and §6 (context, Q31).
Canvas: WsCanvas (Page Builder) "Context links blocks: a list gives a Load; details, map, driver hours and lane rate get
it" (P10 Context binding).

## Goal
Blocks on one page work together: selecting a load in a list block shows it in a details block beside it, with no code
written for that page. A component declares the record types it **gives** and **takes**; a block binds what it takes
to another block, to the route, or to a fixed record; the page validates the binding. Components fetch their data
through one shared layer that caches, deduplicates, retries and checks access the same way for every component.

## Decisions (ADR-0010, applied here)
- Context is typed by DocType (`Load Order`, `Shipper`, `Carrier`, `Trip`, or an app's own); a component may take
  several types (§6).
- A binding names its source: `{"from": "block", "instance": <UUID>}`, `{"from": "route"}` (the record in the URL),
  or `{"from": "record", "doctype": ..., "name": ...}`. Required context is validated (§6).
- Context never grants access: the receiving component reads through the same permission-checked tools; a record the
  viewer can't read shows "No Access" in that block (§8).
- Refresh (realtime and polling) is the next brief; this one re-reads when the context changes or on demand.
- One PR (AGENTS.md §5).

## In scope
### Contracts
- **Manifest** (`manifest.schema.json`): a component gains `gives` (record types it can publish as the selected
  record, e.g. `["Load Order"]`) next to its existing `contexts` (what it takes); `contexts` items may mark
  `required`.
- **Space** (`space.schema.json`): a block gains `bindings`: `{"record": <source>}` (one binding per block today).
- **Validation** (`services/ui_spaces.py`, at sync and when serving): the source block exists on the same page, gives a
  type the target takes; a `record` source names a type the target takes; a required context without a binding is
  flagged. A block with a broken binding keeps its place and gets `state: "needs_context"` with a message (never
  dropped).

### Server
- `vecto.api.ui.space` returns each block's `bindings` and `needs_context` state; `vecto.api.ui.registry` returns
  `gives` and `contexts`.
- Vecto's manifest: `vecto.load.list` gives `Load Order`; `vecto.customer.list` gives `Shipper`;
  `vecto.carrier.list` gives `Carrier`.
- New component **`vecto.load.summary`** (`kind: widget`, takes `Load Order`, required): the load at a glance (number,
  status, customer, lane, pickup and delivery, carrier, sell, buy, margin), built from the Record Preview's parts.

### Frontend
- **Context provider** (`src/registry/context.ts`): one per page; blocks publish `{doctype, name, title}` and
  subscribe by binding. `BlockHost` resolves a block's binding and passes `record` to the component; a list block
  publishes its previewed row. Typed, with a test.
- **Data layer** (`src/registry/data.ts`): `useBlockData(method, args)`: one request per `(method, args)` at a time
  (deduplicated), cached for the page's life, retried once on a network error, aborted when the context changes;
  returns `{data, loading, error}` with `ApiError` codes (`PermissionError` → the block's "No Access"). The new widget
  uses it; existing list pages keep their own fetching for now.
- **States:** `needs_context` placeholder ("Pick a load in {source}" or "This block needs a Load"); the widget's own
  empty state before anything is selected.

### Example and docs
- `docs/ui/REGISTRY.md`: a "Bindings" section with a two-block page (Loads list + Load Summary bound to it).
- The standard Vecto Space is unchanged (no new sidebar item); the two-block page is a test fixture and a documented
  example. (Open question: ship a "Dispatch Desk" page in the standard Space?)

## Out of scope (do NOT build)
- Realtime and polling refresh (next brief); Composer UI to create bindings (phase 5); several bindings per block;
  moving existing list pages onto the data layer; maps, driver hours or lane rate widgets.

## Acceptance criteria
- [ ] A page with a Loads list block and a Load Summary block bound to it: selecting a load in the list shows it in
      the summary; selecting another replaces it; nothing selected shows the summary's empty state.
- [ ] A binding to a missing block, or to a block that gives another type, fails validation at sync with a clear
      message; served blocks with such bindings show "needs_context" in place.
- [ ] A summary bound to a load the viewer can't read shows "No Access"; nothing leaks through context.
- [ ] Two blocks asking the data layer for the same load make one request.
- [ ] The standard Vecto Space looks and behaves as before.

## Tests to write
- `vecto/tests/test_ui_registry.py`: `gives` and `contexts` in manifests; binding validation (missing source,
  incompatible type, record source, required context); `needs_context` served state.
- Frontend: context provider (publish, subscribe, replace, clear); `useBlockData` (dedupe, cache, abort, error to "No
  Access"); `BlockHost` passes the bound record; the two-block fixture page end to end with mocked tools.

## Notes for the implementer
- Keep the existing Record Preview; the summary widget reuses its parts rather than copying them.
- Name Mapping: "Load" in labels, `Load Order` in contexts (PHASE_SPEC).
