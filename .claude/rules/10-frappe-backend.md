---
paths:
  - "vecto/**/*.py"
  - "vecto/**/doctype/**/*.json"
---
# Frappe/ERPNext backend conventions for Python and DocType JSON

- Business logic goes in vecto/services/. Controllers (validate, on_submit…) call services.
- Use frappe.qb or parameterised frappe.db.sql. Never format SQL strings.
- Check permissions in services (frappe.has_permission / frappe.get_list). No ignore_permissions
  without a comment citing an ADR.
- Avoid N+1: fetch child/linked data in one query; use frappe.get_all with fields.
- Money via flt(value, precision) and Currency fields; store weight/dims with UOM.
- Load status changes ONLY via vecto/services/load_lifecycle.py.
- Never compare against status names; use the status category (ADR-0006). Same for modes, event types, reasons.
- Long work (> 2 s, external calls) → frappe.enqueue on the right queue; make jobs idempotent.
- Add a patch in vecto/patches/ + patches.txt for schema/data changes on existing sites.
- Raise frappe.ValidationError / frappe.PermissionError with clear, translatable messages (_()).
- Tests: FrappeTestCase, create data via helpers, cover permission denial and failure paths.

## Repeated review findings (AGENTS.md §8)
- Partial writes: never replace a whole child table or Single with only the part a screen or tool edits; keep the
  rows it doesn't show (for example locks set in Desk). Leave unchanged values out of an update.
- Singles save whole: a field never stored loads as 0. Fill in its default before validating and saving, so the
  check, the preview and the save use the value the screen shows.
- Reads check permission too: every read service calls frappe.has_permission (Website Users have no Desk User role),
  and `can_edit: false` doesn't hide data. A blocking rule must not depend on what the user is allowed to see.
- Edge data: ties in ordering, midnight and overnight times, opening equal to closing, missing first values,
  rounding before classifying, mixed currencies, list caps, spans that cross the selected day, a load whose totals
  are entered by hand (`rate_override`) with no lines.
- Upgrades: a new setting or a rename gets a patch, including saved filters and old records that use the old value.
- Every door: a rule the service applies (validation, approval, permission, a side effect such as updating an
  invoice) also holds when the record is saved directly through Desk, REST or the generic MCP tools. Put it in the
  DocType's validate or on_update through a service function, and test it with a plain `doc.save()`.
- Service-owned fields: `read_only` in the DocType JSON doesn't stop Desk, REST or the generic tools writing a
  field. A link or value only the service sets (an invoice link, a charge link, a number) is refused or kept as saved
  on a plain save, and a link a caller can send is checked to belong to the same record.
- Plain-save allow-list: a DocType that Vecto's actions change (statuses, decisions, amounts, links) lists the fields a
  plain save may change per status category, and refuses any other change by name; its service saves set a flag
  that skips the list. Freight Bill (`freight_bill.check_plain_edit`) is the pattern. Guarding field by field misses
  the next field.
- Redact secrets before writing audit logs; take locks atomically; resolve batch references in one query.
- A check made under a row lock reads with `for_update` (`frappe.get_doc(..., for_update=True)`, `frappe.db.get_value(...,
  for_update=True)`, `frappe.qb … .for_update()`): MariaDB's REPEATABLE READ keeps the transaction's first snapshot, so a
  plain read after the lock can miss what another request committed while this one waited. Lock only rows read by
  primary key: a locked search on a non-unique field takes gap locks, and requests for unrelated records then deadlock.
  Take shared locks in one order (a batch locks all its rows first, sorted). "Only one X per Y" is a unique key in the
  database (`install.MAIN_KEY`), not a read-then-insert check.
- A dry run that saves inside a savepoint takes `mark = realtime_mark()` before the savepoint and rolls back with
  `rollback_quietly(name, mark)` (`services/preview.py`), not `frappe.db.rollback(save_point=…)`: a savepoint
  rollback keeps the live updates Frappe queued for after the commit.
