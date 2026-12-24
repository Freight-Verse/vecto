---
name: vecto-backend-tool
description: "Add or change a Vecto backend capability end to end (the service function in vecto/services/, its @vecto_tool methods in vecto/api/, the tests and the tool catalog row). Use for any new read or write a screen, the chat or an MCP client will call, and for DocType work that a service depends on."
---

# Adding a Vecto capability (service → tool → tests → catalog)

Read `AGENTS.md`, `.claude/rules/10-frappe-backend.md`, `20-mcp-tools.md`, `40-testing.md`, ADR-0002 and
ADR-0007 first. This skill gives the order of work and the patterns the repo already uses. The rules win if this
file and a rule disagree.

## 1. Before code
- The brief names the capability. DocType names and fields come from `docs/PHASE_SPEC.md` (Name Mapping).
- Check `docs/FEATURE_REGISTRY.md` and `vecto/services/` for something to extend before adding a module.
- New DocType? Pick its Frappe module by AGENTS.md §3a (a "Vecto …" module, one business area). Give it
  `track_changes`, UUIDv7 names, configurable numbers if people quote it (ADR-0008), and permissions per role.
- Configurable vocabulary (statuses, types, reasons) lives in a DocType; rules use the fixed category (ADR-0006).

## 2. The service (`vecto/services/<area>.py`): all the rules live here
A **read** returns plain dicts with record numbers and titles, never only UUIDs. It checks
`frappe.has_permission(doctype, "read")` (or reads through `frappe.get_list`), so Website Users and roles
without access are refused. `can_edit: false` alone hides nothing.

A **write** has this shape (see `load_status.reorder`, `settings.update`, `layout.save_admin_layout`):

```python
def do_thing(name: str, values: dict, *, modified: str | None = None, dry_run: bool = True) -> dict:
	result = {"ok": False, "dry_run": bool(dry_run), "replayed": False, "preview": None, "errors": []}
	if not frappe.has_permission("X", "write", name):          # or the area's can_manage()
		result["errors"] = [_error("NOT_PERMITTED", _("…"), _("Ask a TMS Admin."))]
		return result
	doc = frappe.get_doc("X", name)
	if modified and get_datetime(modified) != get_datetime(doc.modified):
		result["errors"] = [_error("RECORD_CHANGED", _("Someone changed this since you opened it."), _("Reload…"))]
		return result
	errors = _check(doc, values)                                # field-level: _error(code, message, hint, field=)
	if errors:
		result["errors"] = errors
		return result
	diff = _apply(doc, values)                                  # field_change(doctype, name, field, from, to)
	if not diff:
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change."))]
		return result
	result["preview"] = preview(changes=diff, notifications=[…])
	mark = realtime_mark()
	frappe.db.savepoint("x_do_thing")
	try:
		doc.save()                                              # the real save runs in the dry run too…
	except frappe.ValidationError as e:
		rollback_quietly("x_do_thing", mark)
		frappe.clear_last_message()
		result["errors"] = [_error("VALIDATION", str(e))]
		return result
	if dry_run:
		rollback_quietly("x_do_thing", mark)                    # …so the preview shows what validation would refuse
	result["ok"] = True
	return result
```

- `_error` comes from `vecto.services.load_edit`; `preview`, `field_change`, `realtime_mark` and `rollback_quietly`
  from `vecto.services.preview`. A savepoint rollback keeps the live updates queued for after the commit;
  `rollback_quietly` drops them, so a dry run doesn't tell open lists that a record changed.
  Error dicts are `{code, message, hint, field}`; codes are UPPER_SNAKE and listed in the tool docstring.
- Raise `VectoError(code, message, hint)` for bad arguments (unknown page, scope, record); the registry turns it
  into an error result for writes and a ValidationError for reads.
- Load status changes go only through `services/load_lifecycle.py`.
- Long or external work goes through `frappe.enqueue`, idempotent; outbound clients live in `vecto/integrations/`.

### Frappe v16 points that came back in reviews
- **Singles save whole.** A field of a Single (TMS Settings) never stored loads as 0. Fill in its default before
  validating and saving (`settings._fill_defaults`), or a save of another field writes the 0.
- **Child tables are replaced.** `doc.set("rows", […])` drops every row not listed. Keep the rows the caller
  doesn't edit (for example locks set in Desk).
- **Create sends every value.** A new doc starts from DocType defaults; a value equal to some other baseline
  (Active off) must still be set.
- **Updates leave unchanged values out**, so the preview lists only real changes.
- **Edge data:** ties, midnight and overnight, an opening time equal to the closing time, a missing first value,
  rounding before classifying, mixed currencies (`flt(x, precision)`, explicit currency), list caps.
- **Query Builder or parameterised SQL only**, no N+1: fetch children and links in one `frappe.get_all` with fields.
- **Schema or data change on existing sites:** a patch in `vecto/patches/` and `patches.txt` (from v0.1.0 on),
  including saved filters and old records that use a renamed value.

## 3. The tool (`vecto/api/<noun>.py`): thin
```python
@frappe.whitelist(methods=["POST"])                  # GET for reads; written out (MCP discovery reads the source)
@vecto_tool(read_only=False, idempotent=True)        # read_only=True for reads; destructive=True if it deletes
def do_thing(
	name: str,
	values: dict | str,
	modified: str | None = None,
	dry_run: bool | str = True,
	idempotency_key: str | None = None,
) -> dict:
	"""WRITE: one line of what it does and who may.

	When to call it and when not; call with dry_run=true first and show the preview; after the user confirms, call
	again with dry_run=false and an idempotency_key.

	Args:
		name: …
		values: …
		dry_run: Preview only; nothing is written. Defaults to true.
		idempotency_key: Required when dry_run is false. A unique string per intended change.

	Returns:
		{ok, dry_run, replayed, preview: {changes, notifications}, errors}. Codes: NOT_PERMITTED, …
	"""
	if isinstance(values, str):
		values = frappe.parse_json(values)
	return service.do_thing(name, values, modified=modified, dry_run=sbool(dry_run))
```
- The name is `vecto.api.<noun>.<verb>`; the chat sees `vecto_<noun>_<verb>`. The docstring is all an external
  agent reads: what it does, when to use it, what the output means, every error code.
- The registry handles the rest: it requires an `idempotency_key` for commits and replays a repeated key, audits
  each call in Vecto Tool Call with secrets redacted, and maps `VectoError`. Don't repeat any of that in the tool.
- Lists: `limit` (at most 50) and a `cursor`; outputs carry ids, key fields and a URL.

## 4. Tests
- **Service tests** in `vecto/tests/test_<area>.py` (`FrappeTestCase`, data from helpers such as `make_load`,
  `user_with(role)`): the happy path, a dry run that writes nothing, a commit, permission denied (including a
  Website User for reads), each error code, and the edge cases from §2 that apply.
- **Contract test** in `vecto/tests/test_mcp_contract.py`: call through `self.call(method, **args)` (the MCP
  `call_method` path), check the result keys, a dry run, and the error shape `{code, message, hint, field}`.
- `vecto.mcp.test_registry` checks every tool's whitelist line, docstring prefix and write signature.
- A fix found in review gets a test that fails without the fix: check it by reverting the fix once.

## 5. Docs and checks
- A catalog row in `docs/MCP_AND_CHAT.md` for every new or changed tool: method, chat name, R/W, what it does
  with its error codes and dry run, and the service function.
- Definition of done (AGENTS.md §8): FEATURE_REGISTRY, CHANGELOG (user-visible), DECISION_LOG for choices,
  OPEN_QUESTIONS, HANDOVER when focus changes.
- From the bench root with the env active: `bench --site localhost.v16 migrate` after DocType changes, then
  `bench --site localhost.v16 run-tests --app vecto --module vecto.tests.<module>` (and `vecto.mcp.test_registry`).
  From the app: `ruff check vecto && ruff format vecto`.
- Before pushing, go through the "Common misses" in `docs/REVIEW_CHECKLIST.md`.
