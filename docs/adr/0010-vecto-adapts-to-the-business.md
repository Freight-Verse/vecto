# ADR-0010: Vecto is a composable logistics platform: one component registry, workspaces built from it, and a builder
Status: **Accepted** (2026-12-15) · Proposed and revised after Anupam's architecture review on #163 · Decider: Anupam

> **Vecto adapts to your business; you don't adapt to Vecto.**

## Context
- Vecto is meant to be a highly extensible, customisable **logistics application platform**, not a TMS with a few
  configurable screens. Brokers, carriers, shippers and 3PLs work differently. One company builds a Dispatch
  workspace from load lists, tracking widgets and a report; another adds a customs component from its own app;
  a third hides Billing from dispatchers.
- Today the SPA (`/vecto`, ADR-0004) is one compiled bundle of fixed screens. Only the Loads list is configurable:
  columns, sort, filters, group-by and view, per App, Role and User, with role locks (Vecto Layout, brief 0009).
  The Load Form, the preview and the navigation are hard-coded. Custom fields don't reach the SPA, and no other app
  can contribute a page, tab or widget.
- Frappe v16 models Desk navigation as records: **Dock** (an app's rail, layered App, standard and User) and
  **Sidebar / Sidebar Item** (items that link to DocTypes, reports, pages, URLs or routes). Customize Form, Custom
  Field and Property Setter shape DocTypes.
- What this ADR fixes becomes a contract for core screens, customer configurations and other apps. These contracts
  are therefore defined **before** production implementation of further screens.

## Decision

### 1. One versioned component registry for everything
- Every page, tab, section, record component (e.g. Load Details, Stops), list, form and report view, widget,
  preview panel and action is a **registered component**. Core Vecto and external apps register through the same
  registry and share one set of contracts:
  - **Registration:** a stable, namespaced ID (`vecto.load.details`, `acme_customs.load.entry`), a version, the
    slots it fits (page, tab, section, rail card, preview panel, list column, row action, chat), its lazy loader,
    and the capability it needs.
  - **Configuration:** a JSON schema for its settings (title, fields shown, filters, size), with defaults, so the
    builder can render a settings form for it and validate saved configuration.
  - **Context:** the contexts it accepts (none, a record such as a Load Order, a list or filter set, the current
    user or company) and what it publishes (a selected record, a filter change), so components on one page can
    talk to each other.
  - **Data binding:** declared data sources: Vecto tools (`vecto.api.*`), a DocType query or a report, an app's
    whitelisted method. Its configuration chooses one; components never hard-code where their data comes from.
  - **Rendering:** a Vue component built on Frappe UI and Vecto design tokens, light and dark themes, given its
    configuration and context, with loading, empty and error states.
- **Error isolation:** each component renders inside a boundary. If it fails to load or throws, it shows its own
  error card and the rest of the page keeps working.

### 2. Workspaces and pages are compositions of registered components
- A **workspace** has a title, an icon, navigation (groups and items) and pages. A **page** is a layout (a grid of
  regions) holding configured component instances and their context bindings.
- **The default Vecto workspaces** (Operations, Billing, …) are predefined compositions shipped as standard
  configuration, rendered by the same framework, with no special hard-coded frontend. The current Loads list, Load
  Form and preview are rebuilt as registered components and then composed.
- Customers create their own workspaces by combining standard and externally contributed components, without
  forking or rebuilding Vecto. Portals are workspaces for portal roles (DECISION_LOG 2026-12-15).

### 3. A workspace and page builder inside Vecto
- Built into the SPA, with the same design system. End users and customer admins never need Desk; Desk stays for
  technical administration and development.
- Capabilities:
  - navigation editing;
  - page composition: drag and drop, resize, reorder;
  - a component library, and settings forms generated from each component's schema;
  - data sources, filters and context bindings;
  - preview, then publish.
- **Configuration lifecycle:** draft → preview → publish, with version history, restore to an earlier version,
  and export and import (JSON) to move configuration between sites.

### 4. Configuration inheritance, deterministic
- Layers, lowest to highest: **system → app → company → role → user**. Objects merge key by key and other values
  replace, as Vecto Layout does today (brief 0009). Locks set at a layer keep the layers above it from changing
  that path. When a user has several roles, their priority decides the order.
- **Customisation is never authorisation.** Hiding or showing a component doesn't grant or deny data. The server
  checks every read and write (AGENTS §4). The detailed backend permission design for components and data sources
  is a separate discussion and decision.

### 5. The extension contract (SDK), defined early
- An app declares its Vecto bundle in `hooks.py` (e.g. `vecto_ui_extensions = ["/assets/<app>/vecto.js"]`). The
  SPA loads it lazily, only for installed apps, and the bundle registers its components.
- A **versioned SDK** (`@vecto/sdk`) exposes the registry, the contracts above, shared UI components and helpers.
  **Dependency sharing:** Vue, Frappe UI and Vecto's shared components are provided by the host at runtime (an
  import map and peer versions), not bundled again by each extension, so extensions don't rebuild the core.
- **Compatibility:** the SDK follows semver. A component declares the SDK range it supports. Breaking changes need
  a major version, a deprecation notice and a migration window. Saved configurations carry the component version
  they were made with and are migrated, never silently broken.

### 6. Frappe navigation records: evaluate, don't depend
- Frappe's Sidebar, Sidebar Item and Dock are evaluated for reuse. Where they fit (rail order, simple links), Vecto
  reads them. Vecto isn't constrained to Desk's architecture: workspaces, pages, compositions and configuration
  versions get **dedicated Vecto configuration records** wherever Frappe's records can't express them.

### 7. AI chat
- Registered components can appear in the Vecto AI chat only through an explicit **chat-compatible rendering
  contract** (compact rendering, no page context, actions via ConfirmCard, ADR-0003). Not every component needs to
  support chat; those that do declare it.

## UX validation before implementation
Extend the existing mockups (canvas), keeping the design system and light and dark themes. Include:
- a workspace switcher, manager and designer;
- the page builder;
- the component library and component settings;
- a record layout designer (e.g. the Load Form's tabs and sections);
- list and report configuration;
- an extension manager;
- the configuration lifecycle: draft, preview, publish, version, restore.

Show a **custom Dispatch workspace** that combines the standard Load List, Load Details, tracking widgets, a report
and a component from an external app, plus one chat-compatible component. Walk through the whole create-to-publish
journey without Desk access.

## Acceptance
- The default workspace is rendered by the same framework, from registered components and standard configuration.
- An external Frappe app registers a component, and a customer admin combines it with core components in a new
  workspace and publishes it, without modifying Vecto.
- The contracts above (registry, configuration schema, context, data binding, rendering, inheritance, SDK
  versioning) are written down and tested before more screens move to production.

## Consequences
- The near-term roadmap changes order: the contracts and the UX validation come before more hand-built screens.
  Screens built before then (Loads, Load Form, Billing) are rebuilt as registered components.
- From now on new UI is built as parts with stable IDs and slots, so the move to the registry is mechanical
  (DECISION_LOG 2026-12-15).
- The SDK and configuration format are public contracts. Documentation, a sample extension app and contract tests
  become part of every release.
- More upfront design work. The benefit is that a customer or partner never forks Vecto to fit their business.

## Alternatives considered
- *Configurable screens only (the first draft of this ADR).* It covers hiding and reordering, but not composing
  new workspaces from mixed components, and not a builder for admins. Rejected after review.
- *Desk's workspace and sidebar editor.* It needs Desk access, has a different look and is limited to Desk's
  model. Kept for technical administration only.
- *Fork-and-edit the SPA per customer.* Impossible to upgrade.

## Phasing (each phase needs a brief; order is the maintainer's)
1. Contracts: registry, configuration schema, context and data binding, rendering, error isolation, inheritance.
   Written spec and contract tests.
2. UX validation in mockups (the list above), reviewed before any builder code.
3. Rebuild the current screens (Loads list, Load Form, preview, Billing) as registered components; the default
   workspace as a composition.
4. Configuration records and lifecycle (draft, publish, versions, export and import).
5. The builder (workspace, page, record layout, list and report configuration).
6. The SDK, the extension loading and a sample external app; the extension manager.
7. Chat-compatible rendering for components that opt in.

## Open questions
- The detailed backend permission design for components and data sources (deferred by the maintainer to a separate
  discussion).
- Where configuration versions are stored and how large they may grow (one record per version, or diffs).
