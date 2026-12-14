# ADR-0010: Vecto adapts to the business: configurable workspaces, pages and an extension API
Status: **Proposed** (2026-12-15) · Decider: Anupam · Drafted at Anupam's request

**Context.**
- The product promise is "Vecto adapts to your business; you don't adapt to Vecto" (Anupam, 2026-12-15).
  Brokers, carriers, shippers and 3PLs work differently. One company wants a Tracking workspace with its own
  sidebar, another hides Billing from dispatchers, a third adds a Customs tab from its own app.
- Today the SPA (`/vecto`, ADR-0004) is one compiled bundle with fixed screens. Only the Loads list is
  configurable: columns, sort, filters, group-by and view per App, Role and User, with role locks (Vecto Layout,
  brief 0009). The Load Form, the preview and the shell's navigation are hard-coded. Custom fields on Load Order
  show in Desk but not in the SPA, and no other app can add a page, tab or widget.
- Frappe already models much of this as records. In v16, **Dock** (an app's rail, layered App, standard and
  User) and **Sidebar / Sidebar Item** (a module's navigation, with items that link to DocTypes, reports, pages,
  URLs or routes) drive Desk navigation. **Custom Field**, **Property Setter** and **Customize Form** shape
  DocTypes. **Report** and **Dashboard Chart** cover reporting.
- Everything Vecto adds here becomes a contract that other apps and customer configurations depend on. Changing it
  later is expensive, so the shape is decided now, even though most of it is built later.

**Decision (proposed).** Three levels of adaptation, each built on the one below.

1. **Configure, no code (admins, per company, role and user).**
   - **Workspaces are records.** A workspace has a title, an icon, a sidebar (groups and items) and a default page.
     Each item opens a page: a Vecto page, a DocType list or form, a report, a dashboard or a URL. Vecto reads
     Frappe's own **Sidebar / Sidebar Item** (and **Dock** for the rail) instead of inventing a parallel model.
     Vecto ships its default workspaces (Operations, Billing, …) as `standard` records that a site can copy and
     change. Portals are workspaces for portal roles (DECISION_LOG 2026-12-15).
   - **Every screen is built from parts with stable IDs.** For example, `load-form` → tabs (`details`, `tender`,
     `billing`) → sections (`load-details`, `stops`) → fields and widgets; the rail's cards; the preview's blocks;
     list columns. A layout (Vecto Layout, per App, Role and User, with role locks) can hide, reorder and rename
     parts. Layouts change what is shown, never what data a user may read or write (brief 0009's rule).
2. **Extend with Frappe's own tools, no code (implementers).**
   - **Custom fields appear by themselves.** Custom fields on Vecto DocTypes show in an "Additional Details" section
     of the form, as optional list columns and filters, and in `get` / `update`. They follow the field's permission
     level, read-only and mandatory settings, and Property Setters (labels, hidden, order).
   - **Generic pages for any DocType.** A list page and a form page that work from DocType metadata, so a customer's
     own DocType gets a proper page in a workspace. Vecto's hand-built screens (the Load Form, …) stay as the
     default, richer pages for their DocTypes, overridable by layout.
   - Reports and dashboard charts can be added to a workspace as pages.
3. **Extend with code (other Frappe apps).**
   - An app declares `vecto_ui_extensions = ["/assets/<app>/vecto.js"]` in its `hooks.py`. The SPA loads those ES
     modules at boot, after checking the app is installed.
   - They receive a small, versioned API (`vecto.register…`) to add pages, workspaces, tabs, sections, rail
     cards, preview blocks, list columns, row actions and chat tools. Each registration names a slot and a part ID,
     and the permission it needs.
   - Extensions use the shared Frappe UI components and Vecto design tokens (re-exported, not bundled again), so
     they look native. Their data comes from their own whitelisted methods; agent tools still go through
     `@vecto_tool` (ADR-0002, ADR-0007).
   - The API is semver'd: breaking changes need a major version and a deprecation period.

**Consequences.**
- From now on, new screens are built as lists of parts with stable IDs and named slots, not hard-coded markup.
  The cost is small per screen, and it avoids a rewrite later (DECISION_LOG 2026-12-15).
- The Load Form, preview and shell navigation need refactoring to parts before levels 1–3 can be built.
- Desk and the SPA can share navigation records, so an admin configures navigation once.
- The extension API is a public contract: documentation, examples and tests for it become part of every release.
- Layouts and extensions never bypass permissions: server checks stay the only gate (AGENTS §4).

**Alternatives considered.**
- *Vecto's own Workspace and Sidebar DocTypes.* Full control, but they duplicate Frappe's model and admins learn
  two. Rejected unless Frappe's records can't express a needed case (open question 1).
- *Frappe website pages or Desk pages for customisation.* Different look and components from the SPA, so the
  experience stops being uniform (DECISION_LOG portals decision).
- *Fork-and-edit the SPA per customer.* Easy at first, impossible to upgrade.

**Phasing (each step needs a brief).**
1. Screens as parts with stable IDs; layouts for the Load Form and preview (hide, reorder tabs and sections).
2. Custom fields in the SPA (form section, list columns, `get` / `update`).
3. Workspaces from Frappe Sidebar and Dock records in the SPA shell; a workspace editor; portals as workspaces.
4. Generic DocType list and form pages.
5. The extension API (`vecto_ui_extensions`), versioned and documented, with a sample app.

**Open questions.**
1. Can Frappe v16's Sidebar / Sidebar Item / Dock express everything a Vecto workspace needs (default page,
   role visibility, badges such as counts)? If not, extend them with custom fields or add a thin Vecto record.
2. Where does the workspace editor live: in the SPA (same look) or Desk's sidebar editor?
3. How are extension bundles built against Vecto's Vue and Frappe UI versions (import map, peer versions)?
4. Should extensions also run in the Vecto AI chat as cards (ConfirmCard pattern)?
