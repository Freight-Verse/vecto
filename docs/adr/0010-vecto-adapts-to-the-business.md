# ADR-0010: Vecto is a composable, AI-native logistics platform: one registry, Spaces built from it, and Composer
Status: **Accepted** (2026-12-15) · Amended 2026-12-15 after Anupam's architecture reviews on #167 (Q17–Q36,
import of missing extensions, Personal and Shared Spaces, storage) · Decider: Anupam

> **Vecto adapts to your business; you don't adapt to Vecto.**

## Context
- Vecto is meant to be a highly extensible, customisable, AI-native **logistics application platform**, not a TMS
  with a few configurable screens. Brokers, carriers, shippers and 3PLs work differently. One company builds a
  Dispatch Space from load lists, tracking widgets and a report; another adds a customs component from its own app;
  a third hides Billing from dispatchers.
- Today the SPA (`/vecto`, ADR-0004) is one compiled bundle of fixed screens. Only the Loads list is configurable:
  columns, sort, filters, group-by and view, per App, Role and User, with role locks (Vecto Layout, brief 0009). The
  navigation (`navigation.ts`), the Load Form and the preview are hard-coded. Custom fields don't reach the SPA, and no
  other app can contribute a page, tab or widget.
- The approved mockups (canvas boards P01–P23) and the review on #167 settle the open points below. What this ADR
  fixes becomes a contract for core screens, customer configurations, other apps and the AI agent, so it is fixed
  **before** implementation.

## Terms
| UI term | Meaning | Persistent record |
|---|---|---|
| **Space** | A composed working area: its navigation and pages. The default **Vecto** Space is one; customers make more. | Vecto Space |
| **Page** | A 12-column grid of blocks inside a Space. | part of the Space's JSON definition (§11) |
| **Block** | One placed instance of a registered component on a page, with its own UUID. | inside the page composition |
| **Component** | A registered, versioned building block (list, record details, widget, chart, action). | app manifests (not a DocType) |
| **Part** | A stable piece of a record screen (tab, section, rail card), changed by record layouts. | record layout configuration |
| **Composer** | The editor for Spaces, pages, record layouts and lists, inside `/vecto` under Customize. | none (an editor) |

"Space" is distinct from the site and company ("Workspace" menu, brief 0011) and from Frappe Desk **Workspace**
records, which keep their Desk meaning.

## Decision

### 1. One versioned component registry, read from server manifests (Q19, Q27)
- Every page, tab, section, record component, list, form and report view, widget, preview panel and action is a
  **registered component**. Core Vecto and external apps register through the same contracts:
  - **Identity:** a stable, namespaced ID in dotted form, `<app>.<domain>.<name>`, for components and parts alike:
    `vecto.load.list`, `vecto.load.details`, `vecto.load.form.tab.tracking`, `fleetpulse.driver.hours`. Component
    **versions** are semver and separate from the ID. Each placed **instance** has a UUID. Duplicate registrations are
    rejected. URL slugs are separate from registry IDs.
  - **Manifest:** each app ships a server-readable manifest: IDs, versions, typed props, configuration schema (JSON
    schema), slots, data requirements, supported contexts, supported refresh modes, chat compatibility, required
    capability hints. Manifests are the source for discovery and for publish and import validation. Composer, the AI
    agent and the frontend consume the same contract.
  - **Rendering:** a Vue component built on Frappe UI and Vecto design tokens (light and dark), given its
    configuration and context, with loading, empty, error, "No Access", "Needs an update" and "Component unavailable"
    states. Each block renders in an error boundary: a failure stays in its block.
- **Data:** a central data layer resolves components' declared data requirements (Vecto tools, DocType queries,
  reports, an app's whitelisted methods) with caching, retries and access checks, so components don't duplicate
  fetching logic (Q29).

### 2. Spaces and pages are compositions; one model for default and custom (Q18, Q22, Q24)
- A **Space** has a title, icon, navigation (groups and items) and pages. The navigation is generated from the Space
  configuration, the default Space included. There is no runtime dependency on, or automatic mirroring of, Frappe
  Desk Sidebar or Dock (Q24).
- The default **Vecto** Space is a standard, read-only composition rendered by the same framework, with no special
  frontend.
- **Duplicate to Customize** creates an **inheriting child** Space that references its parent and stores only
  explicit overrides and hide operations. Upstream additions and fixes in the parent flow through unless overridden.
  Record layouts use the same layered inheritance (Q18).
- **Three kinds of configuration stay separate (Q22):** component defaults (manifest), instance configuration (in
  the page composition, keyed by the block's UUID) and personal preferences (stored per user against the stable
  instance ID).
- Portals are Spaces for portal roles (DECISION_LOG 2026-12-15).

### 3. Inheritance and resolution (Q17)
- Layers, lowest to highest: **System → App → Company → Role → User**. Layers store overrides, not full copies.
- A single deterministic resolver merges them (objects key by key, other values replace), applies multiple-role
  precedence (role priority, then a stable tiebreak) and honours locks: a lock at one layer keeps the layers above it
  from changing that path.

### 4. Configuration lifecycle (Q21, Q29, Q33)
- **Shared configuration** (Spaces, pages, record layouts, custom lists, AI Suggested Action definitions) goes
  draft → preview → validation → publish. Published versions are **immutable**; rollback restores an earlier version as
  a new draft.
- **Personal and Shared Spaces have the same editing experience:** autosaved drafts, preview, undo, validation and
  publish. They differ only in **scope and permissions** (a Personal Space is visible to its owner; a Shared Space to
  the roles or company it's published for), not in lifecycle.
- **Personal preferences** inside any Space (column widths, a user's own filters, a collapsed panel) are lighter: they
  auto-save, with reset and a lightweight undo history (Q21).
- **Manual editing never depends on AI.** Saving, preview, validation and publishing work fully in Composer without AI
  access; the AI agent uses the same actions (§10).
- **AI-proposed configuration changes** are reviewable drafts with accept and reject and rollback (Q29).
- **Portability (Q33):** versioned JSON packages for Spaces, pages, layouts and component configurations, with IDs,
  schema versions and extension dependencies, never business data or secrets. Import validates compatibility, shows
  diffs, offers keep existing, replace, or import as new, and always imports as a draft.
- **Missing extensions (policy, confirmed):** configuration that references a component whose app is missing,
  disabled or incompatible is **preserved, never dropped or silently hidden**. Its blocks render as placeholders
  ("Needs an update" or "Component unavailable"), validation flags them, and **publishing anything that contains them
  is blocked** until it is resolved. **On import**, Vecto shows a warning listing the missing extensions, keeps their
  blocks as placeholders and offers explicit choices per extension or block: **Install** (or update) the extension,
  **Replace** the block with another component, or **Remove** it.

### 5. Composer, inside Vecto (Q20, Q26, Q34)
- Built into the SPA under **Customize**, with the same design system. Customer admins never need Desk; Desk stays
  for technical administration and development.
- Composer covers navigation editing; page composition (drag and drop, resize, reorder, Tabs); a component library;
  settings forms generated from each component's schema; data sources, filters, context bindings and refresh;
  record layouts; custom lists; preview; publish, versions, compare, restore, export and import.
- **Preview As Role** simulates **layout and navigation visibility only**; data stays under the current user's
  permissions. Composer labels this limitation explicitly; there is no impersonation (Q26).
- **Responsive layouts (Q34):** sensible default reflow, breakpoint overrides, desktop, laptop and tablet previews,
  and pre-publish validation. A phone preview and phone layouts only for portal Spaces (carrier portal, driver view),
  keeping the 2026-12-13 decision that the app works down to tablet.

### 6. Context and refresh (Q31, Q32)
- A typed **context provider** supports Load, Customer, Carrier, Trip and external DocTypes. Manifests may declare
  several compatible types. A block binds to a selected record in another block, the route context or a configured
  record; required context is validated.
- A central **realtime subscription service** delivers context-aware events with throttling and shared data
  invalidation. Configurable polling is available where realtime isn't; components declare the modes they support.

### 7. Routing (Q23)
- A central route resolver serves dynamic Space and page routes, e.g. `/vecto/s/<space>/p/<page>`, without manual
  router changes for new pages. Legacy URLs and bookmarks (`/vecto/loads`, `/vecto/loads/<load>/<tab>`) keep working.
  Record deep links are stable and carry typed record context. Renamed slugs redirect.

### 8. Customisation access (Q25)
- **Vecto Admin** and **Vecto Customizer** capabilities are separate from business data access. Customise, publish
  and restore are scoped to authorised configurations. Regular users manage their personal preferences.
- The AI agent inherits the user's capabilities and never gets extra privilege.
- **Permissions (Q35, decided at design level):** Composer customisation permissions are separate from Frappe business
  data permissions. Layout and Space changes never grant data access. The backend enforces the actual user's
  permissions on every request, including requests made by the AI agent on a user's behalf. The detailed
  implementation (capability records, checks per action) is part of the implementation briefs and must be enforced
  before production.

### 9. Extensions and the SDK (Q28)
- An app declares its Vecto UI bundle in `hooks.py` (`vecto_ui_extensions`) with a compatible **Vecto UI SDK/API**
  version range. The SDK/API is versioned independently of the app's release version.
- Vue, Frappe UI and Vecto host components are shared at runtime (import maps or externals, evaluated during
  implementation), not bundled again. Compatibility is validated at install and import, with actionable errors;
  extension failures stay isolated. Vecto shows each extension as Compatible, Deprecated API or Not compatible.

### 10. AI as a first-class configuration interface (Q30)
- Claude-style side-by-side chat with an interactive live preview, using the same registry and rendering engine as
  Composer and Spaces, with two-way editing against the same draft.
- Components declare chat-compatible contexts explicitly. **Pin to Space** asks for an authorised, editable Space and
  page (never the read-only default), creates a draft, previews it and needs confirmation before publishing (ADR-0003).
  Undo and discard are supported; errors are clear.
- The agent exposes discoverable, authorised actions with validation, preview, confirmation, progress, results and
  undo or rollback. Target: 95–100% coverage of supported routine customisation tasks, measured by automated task
  evaluations. This is a target, not a claim of current capability.

### 11. Storage: Standard and Custom, like Frappe's Standard and Custom DocTypes (Q36, decided at design level)
- **Standard Spaces** (the default Vecto Space and any Space an app ships) are JSON in the app repository,
  version-controlled in Git and synced into the database during `bench migrate`. They are read-only on a site.
- **Custom Spaces** are created in Composer and stored as versioned JSON in the database.
- **Customisations of a Standard Space** are stored as separate overrides that reference it, so the original
  definition is preserved across app updates. When an update changes something an override touches, validation flags
  the conflict for review instead of overwriting either side.
- Both kinds share the rendering engine, the configuration schema and the component registry.
- **Developer Mode** can export a Custom Space as a Standard JSON package for Git and for deployment across
  environments.
- Versions: **immutable published versions** with an **active-version pointer**; **idempotent imports** (importing the
  same package twice changes nothing); JSON-based diff and rollback.
- **Binary assets** (images, icons, files) are stored separately and referenced from the JSON, never embedded.

## Definition of done (cross-cutting, every phase)
- **Documentation in the same PR:** ADRs, diagrams, developer and customer guides, versioned SDK/API contracts,
  machine-readable schemas and manifests, working examples, migration and troubleshooting guidance.
- **Diagnostics and audit:** frontend, backend and agent events correlated by trace ID. Structured failure reports
  hold the instance, Vecto, SDK, extension and component versions, Space, page and block instance IDs, the
  configuration revision, the failed operation, an execution trace and sanitised error details. Safe recovery and
  rollback. Privacy-preserving incident reporting only with customer consent, under the telemetry policy (Q9).
- **Automated regression tests and CI gates** for inheritance, registration, compatibility, instance isolation,
  routing (legacy, dynamic, record, redirects), the configuration lifecycle, import and export, responsive rendering,
  agent execution and recovery.

## Acceptance
- A customer-created **Dispatch Space** combines the standard Load List, Load Details, reports and an external
  component, without core changes or Desk access.
- The default Vecto Space is rendered by the same framework from the same contracts.
- An external Frappe app registers a component through its manifest, and a customer admin combines it with core
  components in a new Space and publishes it.
- The mockups are extended to show Composer and AI-assisted customisation.

## Consequences
- Contracts and mockups come before more hand-built screens. Screens built before then (Loads, Load Form, Billing,
  Customers) are rebuilt as registered components; new UI uses dotted part IDs from now on.
- The default Space's navigation moves from `navigation.ts` to Space configuration.
- The manifest, SDK and configuration package format are public contracts, documented and tested with every release.
- More upfront design work, in exchange for customers and partners never forking Vecto.

## Alternatives considered
- *Configurable screens only (the first draft).* Covers hiding and reordering, not composition or a builder.
- *Full copies on duplicate.* Simple, but customers miss upstream fixes; rejected for inheriting children (Q18).
- *Frappe Desk Sidebar, Dock and Workspace for the SPA.* Needs Desk access, ties Vecto to Desk's model; kept for
  technical administration only (Q24).
- *Fork-and-edit the SPA per customer.* Impossible to upgrade.

## Phasing (each phase needs a brief; order is the maintainer's)
1. Contracts: manifest schema, registry and dotted IDs, resolver and inheritance, context provider, data layer,
   rendering states, error isolation. Written spec and contract tests.
2. Mockups extended: Spaces (inheriting duplicates), Composer, AI-assisted customisation, missing-extension states.
3. Registry and block rendering in the SPA; the default Space and its navigation from configuration; the route
   resolver.
4. Configuration records and the lifecycle (drafts, immutable versions, rollback, packages).
5. Composer (pages, settings, record layouts, custom lists, preview, publish).
6. The SDK, extension loading, the Extension Manager and a sample external app.
7. AI customisation (side-by-side chat and preview, Pin to Space, task evaluations).

## Open
- None at the design level. Q35 (permissions) and Q36 (storage) are decided above; their detailed implementation
  belongs to the briefs.
