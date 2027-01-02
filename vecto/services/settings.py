# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Reading TMS Settings, and changing it from the Settings screen (brief 0037)."""

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt, get_datetime
from frappe.utils.messages import clear_last_message

from vecto.services import numbering
from vecto.services.load_edit import _check_value, _error
from vecto.services.preview import field_change, preview, realtime_mark, rollback_quietly
from vecto.services.record_edit import _same


def int_setting(field: str, default: int) -> int:
	"""A TMS Settings number where 0 is a valid choice; `default` when it was never saved.

	frappe.db.get_single_value returns 0 for an unset Int, so it can't tell the two apart: look at what is stored.
	"""
	value = frappe.db.get_singles_dict("TMS Settings").get(field)
	return default if value in (None, "") else cint(value)


DEFAULT_MAP_STYLE = "https://tiles.openfreemap.org/styles/liberty"  # OpenFreeMap: OpenStreetMap data, no key


def map_style() -> dict:
	"""The map the SPA draws (brief 0035): {style_url, provider}. TMS Settings may name another MapLibre style; its
	`{key}` is replaced by the Map API Key. The key reaches the browser, as every map provider's browser key does."""
	url = (frappe.db.get_single_value("TMS Settings", "map_style_url") or "").strip()
	if not url:
		return {"style_url": DEFAULT_MAP_STYLE, "provider": "openfreemap"}
	if "{key}" in url:
		key = frappe.get_cached_doc("TMS Settings").get_password("map_api_key", raise_exception=False) or ""
		url = url.replace("{key}", key)
	return {"style_url": url, "provider": "custom"}


# --- the Settings screen (brief 0037) ------------------------------------------------------------------------------
# Which TMS Settings fields the screen and the tools may change, by section. Anything else stays a Desk setting.
SECTIONS = {
	"company": (
		"default_company",
		"default_currency",
		"default_freight_income_account",
		"default_carrier_cost_account",
		"linehaul_item",
		"fsc_item",
		"accessorial_item",
		"fsc_update_frequency",
	),
	"billing": ("invoice_submit", "bill_tolerance_amount", "bill_tolerance_percent"),
	"automation": ("auto_invoice_on_delivery", "idempotency_retention_hours"),
	"margin": ("margin_low_below", "margin_good_from", "quote_valid_days"),
	"operations": (
		"credit_warning_percent",
		"attention_pickup_hours",
		"attention_uninvoiced_days",
		"check_call_every_hours",
		"pod_due_hours",
		"refresh_interval",
		"default_weight_uom",
	),
	"maps": ("map_style_url",),
	"reports": (
		"on_time_grace_minutes",
		"scorecard_excellent_from",
		"scorecard_good_from",
		"scorecard_watch_from",
	),
	"claims": ("claim_file_within_months", "claim_acknowledge_within_days", "claim_decide_within_days"),
	"ai": (
		"intake_model",
		"intake_reads_documents",
		"chat_model",
		"chat_sends_data",
		"chat_max_tool_calls",
		"chat_max_tokens",
		"chat_daily_tokens",
		"ai_job_runs_per_day",
		"chat_on_failure",
		"chat_let_choose",
	),
	"edi": ("edi_isa_qualifier", "edi_isa_id", "edi_gs_id", "edi_scac"),
}
FIELDS = tuple(f for fields in SECTIONS.values() for f in fields)
KEYS = ("vecto_api_key", "dat_api_key", "truckstop_api_key", "map_api_key")  # write-only
# Numbers: (lowest, highest).
RANGES = {
	"idempotency_retention_hours": (1, 720),
	"attention_pickup_hours": (0, 720),
	"attention_uninvoiced_days": (0, 365),
	"check_call_every_hours": (1, 24),
	"pod_due_hours": (1, 720),
	"refresh_interval": (5, 3600),
	"credit_warning_percent": (0, 100),
	"margin_low_below": (0, 100),
	"margin_good_from": (0, 100),
	"quote_valid_days": (1, 365),
	"bill_tolerance_amount": (0, 1_000_000),
	"bill_tolerance_percent": (0, 100),
	"on_time_grace_minutes": (0, 1440),
	"scorecard_excellent_from": (0, 100),
	"scorecard_good_from": (0, 100),
	"scorecard_watch_from": (0, 100),
	"claim_file_within_months": (1, 120),
	"claim_acknowledge_within_days": (1, 365),
	"claim_decide_within_days": (1, 730),
	"chat_max_tool_calls": (1, 50),
	"chat_max_tokens": (500, 64000),
	"chat_daily_tokens": (1000, 100_000_000),
	"ai_job_runs_per_day": (1, 10_000),
}
MAX_DIGITS = 10
ADMIN_ROLES = {"TMS Admin", "System Manager"}


def can_manage(user: str | None = None) -> bool:
	"""Who changes Settings from the SPA and the tools (brief 0037 decision 1)."""
	user = user or frappe.session.user
	return user == "Administrator" or bool(ADMIN_ROLES & set(frappe.get_roles(user)))


def overview() -> dict:
	"""The Vecto Settings and Number Formats sections: {modified, can_edit, values, titles, keys: {field: set},
	number_formats: [{document_type, prefix, digits, suffix, format, next}]}."""
	if not frappe.has_permission("TMS Settings", "read"):
		raise frappe.PermissionError(_("Not permitted to read TMS Settings"))
	doc = frappe.get_doc("TMS Settings")
	# A field never saved shows its default, as the code reading it uses (int_setting, margin.limits).
	stored = frappe.db.get_singles_dict("TMS Settings")
	values = {
		f: doc.get(f) if stored.get(f) not in (None, "") else _default(doc.meta.get_field(f)) for f in FIELDS
	}
	return {
		"modified": cstr(doc.modified),
		"can_edit": can_manage() and bool(frappe.has_permission("TMS Settings", "write")),
		"values": values,
		"titles": _link_titles(doc),
		"keys": {f: bool(doc.get(f)) for f in KEYS},
		"number_formats": number_formats(),
		"ai_models": ai_models() if can_manage() else None,
		# Whether the saved Intake Model is on, apart from whether this user may pick it: the list leaves out both.
		"intake_model_ready": _intake_model_ready(values.get("intake_model")),
		# Why reading is on but Intake still reads nothing (a provider or endpoint changed since), else None.
		"intake_paused": _intake_paused(doc),
		# Where chats would go if chat were turned on now, for the admin to agree to (brief 0049, decision 3).
		"chat_destinations": _chat_destinations() if can_manage() else None,
	}


def _chat_destinations() -> list[dict]:
	from vecto.services import chat

	return chat.destinations()


def _intake_paused(doc) -> str | None:
	from vecto.services import ai_extract

	if not cint(doc.intake_reads_documents):
		return None
	state = ai_extract.reading_state(
		{
			"intake_model": doc.intake_model,
			"intake_reads_documents": doc.intake_reads_documents,
			"intake_consent": doc.intake_consent,
		}
	)
	return None if state["ready"] else state["reason"]


def _intake_model_ready(model: str | None) -> bool:
	from vecto.integrations.llm import model_ready

	return model_ready(model)


def ai_models() -> list[dict]:
	"""The Flow Models an Intake Model may be: on, not for embeddings, their provider on, and ones the admin may use
	under Flow's own rules (its Flow User role and each model's roles): {name, model_id, provider, endpoint,
	destination}, where documents would go (see llm.describe). `overview` sends the list only to those who may change
	settings (None to others)."""
	from vecto.integrations.llm import describe, model_ready

	if not frappe.has_permission("Flow Model", "read"):
		return []  # no Flow User role: Flow lets them use no model
	rows = frappe.get_list(
		"Flow Model",
		filters={"enabled": 1, "embedding": 0},
		fields=["name", "model_id"],
		order_by="name asc",
	)
	out = []
	for row in rows:
		where = describe(row.name) if model_ready(row.name) else None  # its provider on too, as a save checks
		if where:
			out.append({**row, **where})
	return out


def _default(df):
	if df.default in (None, ""):
		return None
	return (
		cint(df.default)
		if df.fieldtype in ("Int", "Check")
		else flt(df.default)
		if df.fieldtype == "Percent"
		else df.default
	)


def number_formats() -> list[dict]:
	"""Each numbered document's format and the number its next record gets."""
	out = []
	for doctype in numbering.DEFAULT_FORMATS:
		fmt = numbering.number_format(doctype)
		out.append(
			{
				"document_type": doctype,
				**fmt,
				"format": f"{fmt['prefix']}{'#' * fmt['digits']}{fmt['suffix']}",
				"next": numbering.render(fmt, numbering.peek(doctype)),
			}
		)
	return out


def update(changes: dict, *, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Change TMS Settings from the Settings screen, preview first. API keys are write-only: a value sets or replaces
	one, an empty value clears it, and the preview says only Set, Replaced or Cleared.

	Returns {ok, dry_run, replayed, modified, settings (overview after a commit), preview, errors}."""
	result = {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"modified": None,
		"settings": None,
		"preview": None,
		"errors": [],
	}
	if not (can_manage() and frappe.has_permission("TMS Settings", "write")):
		result["errors"] = [
			_error(
				"NOT_PERMITTED",
				_("You can't change Vecto Settings."),
				_("Ask a TMS Admin or System Manager."),
			)
		]
		return result
	doc = frappe.get_doc("TMS Settings")
	result["modified"] = cstr(doc.modified)
	if modified and get_datetime(modified) != get_datetime(doc.modified):
		result["errors"] = [
			_error(
				"SETTINGS_CHANGED",
				_("Someone changed the settings since you opened them."),
				_("Reload Settings and make your change again."),
			)
		]
		return result
	changes = dict(changes or {})
	# Where documents would go, as the screen showed it (llm.describe): turning reading on agrees to exactly that.
	shown_destination = changes.pop("intake_destination", None)
	# Where chats would go, as the screen showed it (chat.destinations): turning chat on agrees to exactly those.
	shown_chat = changes.pop("chat_destinations", None)
	_fill_defaults(doc)
	errors = _check(doc, changes)
	if errors:
		result["errors"] = errors
		return result
	if (
		"intake_model" in changes
		and (changes["intake_model"] or None) != (doc.intake_model or None)
		and cint(doc.intake_reads_documents)
	):
		# Another model may send documents somewhere else: reading stops until it's turned on again for it
		# (ai_extract.validate_settings does the same on every save; here the preview shows it).
		changes = {**changes, "intake_reads_documents": 0}
	notifications = []
	if cint(changes.get("intake_reads_documents")) and not cint(doc.intake_reads_documents):
		from vecto.integrations.llm import describe

		model_after = changes["intake_model"] if "intake_model" in changes else doc.intake_model
		where = describe(model_after)
		if not where or shown_destination != where["destination"]:
			result["errors"] = [
				_error(
					"DESTINATION_CHANGED",
					_("Where the Intake Model sends documents isn't what you were shown."),
					_(
						"Reload Settings, check the provider and endpoint, and turn reading on again. Tools send "
						"intake_destination from the model's entry in ai_models."
					),
					field="intake_reads_documents",
				)
			]
			return result
		notifications.append(
			_("Email text and attachments will be sent to {0} ({1}).").format(
				where["provider"], where["endpoint"] or _("its own endpoint")
			)
		)
	if cint(changes.get("chat_sends_data")) and not cint(doc.chat_sends_data):
		from vecto.services import chat

		now = chat.destinations()
		if not isinstance(shown_chat, list) or sorted(map(str, shown_chat)) != sorted(
			d["destination"] for d in now
		):
			result["errors"] = [
				_error(
					"DESTINATION_CHANGED",
					_("Where chats would go isn't what you were shown."),
					_(
						"Reload Settings and turn chat on again. Tools send chat_destinations from chat_destinations."
					),
					field="chat_sends_data",
				)
			]
			return result
		for d in now:
			notifications.append(
				_("Chats with {0} will be sent to {1} ({2}).").format(
					", ".join(d["models"]), d["provider"], d["endpoint"] or _("its own endpoint")
				)
			)
	diff = _apply(doc, changes)
	if not diff:
		result["errors"] = [_error("NO_CHANGE", _("Nothing to change."))]
		return result
	result["preview"] = preview(changes=diff, notifications=notifications)
	mark = realtime_mark()
	frappe.db.savepoint("settings_update")
	if shown_chat is not None:
		doc.flags.chat_destinations = [str(d) for d in shown_chat]
	if shown_destination:
		doc.flags.intake_destination = (
			shown_destination  # validate_settings records it only if it still holds
		)
	try:
		doc.save()  # write permission and the role rule were checked above
	except frappe.ValidationError as e:
		rollback_quietly("settings_update", mark)
		clear_last_message()
		result["errors"] = [_error("VALIDATION", cstr(e))]
		return result
	if dry_run:
		rollback_quietly("settings_update", mark)
		result["ok"] = True
		return result
	frappe.clear_document_cache("TMS Settings", "TMS Settings")
	result.update(ok=True, modified=cstr(doc.modified), settings=overview())
	return result


def _check(doc, changes: dict) -> list[dict]:
	meta = frappe.get_meta("TMS Settings")
	errors = []
	for field, value in changes.items():
		if field not in FIELDS and field not in KEYS and field != "number_formats":
			errors.append(
				_error("FIELD_NOT_EDITABLE", _("{0} can't be changed here.").format(field), field=field)
			)
		elif field in RANGES:
			low, high = RANGES[field]
			try:
				ok = low <= float(value) <= high
			except TypeError, ValueError:
				ok = False
			if not ok:
				errors.append(
					_error(
						"INVALID_VALUE",
						_("{0} must be from {1} to {2}.").format(_(meta.get_label(field)), low, high),
						field=field,
					)
				)
		elif field in FIELDS:
			errors += _check_value(meta, field, value, field)
		elif field in KEYS and value is not None and not isinstance(value, str):
			errors.append(_error("INVALID_VALUE", _("A key is text."), field=field))
	if "number_formats" in changes:
		errors += _check_formats(changes["number_formats"])
	low = changes.get("margin_low_below", doc.margin_low_below)
	good = changes.get("margin_good_from", doc.margin_good_from)
	if not errors and low is not None and good is not None and flt(low) > flt(good):
		errors.append(
			_error(
				"INVALID_MARGIN_BANDS",
				_("Low Margin Below can't be higher than Good Margin From."),
				field="margin_low_below",
			)
		)
	if not errors:
		errors += _check_grades(changes, doc)
	model_after = changes["intake_model"] if "intake_model" in changes else doc.intake_model
	if not errors and cint(changes.get("intake_reads_documents")) and not model_after:
		errors.append(
			_error(
				"INVALID_VALUE",
				_("Pick an Intake Model before turning on Intake Reads Documents."),
				field="intake_reads_documents",
			)
		)
	if not errors and changes.get("intake_model"):
		from vecto.integrations.llm import model_ready

		if not model_ready(changes["intake_model"]) or not frappe.has_permission(
			"Flow Model", "read", changes["intake_model"]
		):
			errors.append(
				_error(
					"INVALID_VALUE",
					_("Pick a Flow Model that is on, isn't an embedding model, and that you may use."),
					field="intake_model",
				)
			)
	turning_on = cint(changes.get("intake_reads_documents")) and not cint(doc.intake_reads_documents)
	if not errors and turning_on and not frappe.has_permission("Flow Model", "read", model_after):
		# The saved model, unchanged: turning reading on uses it, so Flow's roles decide here too.
		errors.append(
			_error(
				"INVALID_VALUE",
				_("You may not use the Flow Model {0}.").format(model_after),
				_("A System Manager gives you its role in Settings → Models, or you pick another model."),
				field="intake_reads_documents",
			)
		)
	return errors


def _check_grades(changes: dict, doc) -> list[dict]:
	"""Excellent ≥ Good ≥ Watch, each read as saved (or its default) unless changed."""
	from vecto.services.reports import grade_limits

	saved = dict(
		zip(
			("scorecard_excellent_from", "scorecard_good_from", "scorecard_watch_from"),
			grade_limits(),
			strict=True,
		)
	)
	value = {f: flt(changes[f]) if changes.get(f) not in (None, "") else saved[f] for f in saved}
	if (
		value["scorecard_excellent_from"] < value["scorecard_good_from"]
		or value["scorecard_good_from"] < value["scorecard_watch_from"]
	):
		return [
			_error(
				"INVALID_GRADE_BANDS",
				_("Scorecard limits go Excellent ≥ Good ≥ Watch."),
				field="scorecard_good_from",
			)
		]
	return []


def _check_formats(rows) -> list[dict]:
	if not isinstance(rows, list):
		return [_error("INVALID_ROWS", _("number_formats must be a list."), field="number_formats")]
	errors, seen = [], set()
	for i, row in enumerate(rows, start=1):
		path = f"number_formats.{i}"
		doctype = (row or {}).get("document_type")
		if doctype not in numbering.DEFAULT_FORMATS or doctype in seen:
			errors.append(
				_error(
					"INVALID_VALUE",
					_("Row {0}: pick one of {1}, once each.").format(i, ", ".join(numbering.DEFAULT_FORMATS)),
					field=path,
				)
			)
			continue
		seen.add(doctype)
		if not 1 <= cint(row.get("digits")) <= MAX_DIGITS:
			errors.append(
				_error(
					"INVALID_VALUE",
					_("Row {0}: digits must be from 1 to {1}.").format(i, MAX_DIGITS),
					field=path,
				)
			)
		if not cstr(row.get("prefix")).strip() and not cstr(row.get("suffix")).strip():
			errors.append(
				_error(
					"INVALID_VALUE",
					_(
						"Row {0}: give a prefix or a suffix, so numbers of different documents can't look alike."
					).format(i),
					field=path,
				)
			)
	return errors


def _fill_defaults(doc) -> None:
	"""Set each setting never stored to its default, the value overview() shows. A missing number loads as 0, so
	without this a check would compare against 0 and a save (it writes the whole Single) would store the 0."""
	stored = frappe.db.get_singles_dict("TMS Settings")
	for field in FIELDS:
		if stored.get(field) in (None, ""):
			default = _default(doc.meta.get_field(field))
			if default is not None:
				doc.set(field, default)


def store_defaults() -> list[str]:
	"""Install and migrate: store the default of each setting never saved, so a save from Desk (which writes the
	whole Single, a missing number as 0) keeps the value the reports and rules use. A saved value, 0 included, is
	never changed. Returns the fields stored."""
	stored = frappe.db.get_singles_dict("TMS Settings")
	meta = frappe.get_meta("TMS Settings")
	done = []
	for field in FIELDS:
		df = meta.get_field(field)
		if df and stored.get(field) in (None, "") and df.default not in (None, ""):
			frappe.db.set_single_value("TMS Settings", field, _default(df))
			done.append(field)
	return done


def _apply(doc, changes: dict) -> list[dict]:
	diff = []
	for field in FIELDS:
		now = doc.get(field)
		if field in changes and not _same(doc.meta, field, now, changes[field]):
			diff.append(field_change("TMS Settings", "TMS Settings", field, now, changes[field]))
			doc.set(field, changes[field])
	for field in KEYS:
		if field not in changes:
			continue
		had, value = bool(doc.get(field)), cstr(changes[field]).strip()
		if not value and not had:
			continue
		after = _("Replaced") if had and value else _("Set") if value else _("Cleared")
		diff.append(
			field_change("TMS Settings", "TMS Settings", field, _("Set") if had else _("Not Set"), after)
		)
		doc.set(field, value)
	if "number_formats" in changes:
		before = {d: numbering.number_format(d) for d in numbering.DEFAULT_FORMATS}
		rows = {r["document_type"]: r for r in doc.number_formats}
		for new in changes["number_formats"]:
			fmt = {
				"prefix": cstr(new.get("prefix")).strip(),
				"digits": cint(new.get("digits")),
				"suffix": cstr(new.get("suffix")).strip(),
			}
			old = before[new["document_type"]]
			if fmt == old:
				continue
			diff.append(
				field_change(
					"TMS Number Format",
					new["document_type"],
					"format",
					f"{old['prefix']}{'#' * old['digits']}{old['suffix']}",
					f"{fmt['prefix']}{'#' * fmt['digits']}{fmt['suffix']}",
				)
			)
			row = rows.get(new["document_type"]) or doc.append(
				"number_formats", {"document_type": new["document_type"]}
			)
			row.update(fmt)
	return diff


def _link_titles(doc) -> dict:
	"""Readable names for the linked values the screen shows (an Account's name, an Item's name)."""
	out = {}
	for field in FIELDS:
		df = doc.meta.get_field(field)
		value = doc.get(field)
		if df.fieldtype == "Link" and value and df.options in ("Account", "Item"):
			title = frappe.db.get_value(
				df.options, value, "account_name" if df.options == "Account" else "item_name"
			)
			out[field] = title or value
	return out
