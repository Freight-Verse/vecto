# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Run a write once per (user, scope, key) and replay its result on retries (ADR-0003, API_STANDARDS 5)."""

import hashlib
import json
from collections.abc import Callable

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, now_datetime

from vecto.services.preview import realtime_mark, rollback_quietly
from vecto.services.status import error

MAX_KEY_LENGTH = 140
DEFAULT_RETENTION_HOURS = 24


def run_once(
	scope: str, key: str, payload: dict, fn: Callable[[], dict], stored: Callable[[dict], dict] | None = None
) -> dict:
	"""Run `fn` once per (current user, scope, key).

	- First call: run fn; if it succeeds, store its response in the same transaction and return it.
	- Same key and payload: return the stored response with `replayed: True`; fn isn't called.
	- Same key, different payload: an IDEMPOTENCY_CONFLICT error; fn isn't called.
	- fn raising, or returning `ok: False`: nothing is stored, so a corrected retry with the key works.
	- `stored`: what of the response to keep for replays (a tool's private fields withheld), since TMS Admins and
	  System Managers read these records; the first call still returns the whole response.
	"""
	key = (key or "").strip()
	if not key or len(key) > MAX_KEY_LENGTH:
		return _failure(
			"IDEMPOTENCY_KEY_INVALID",
			_("The idempotency key must be 1 to {0} characters").format(MAX_KEY_LENGTH),
		)

	digest = payload_hash(payload)
	prior = _find(scope, key)
	if prior:
		return _replay(prior, digest)

	mark = realtime_mark()
	frappe.db.savepoint("vecto_idempotency")
	result = fn()
	if not succeeded(result):
		return result
	try:
		doc = frappe.get_doc(
			{
				"doctype": "Vecto Idempotency Key",
				"user": frappe.session.user,
				"scope": scope,
				"idempotency_key": key,
				"payload_hash": digest,
				"response": json.dumps(stored(result) if stored else result, default=str),
				"expires_at": add_to_date(now_datetime(), hours=retention_hours()),
			}
		)
		doc.flags.via_idempotency_service = True
		# ignore_permissions: no role may create these by hand; the service writes them (ADR-0003).
		doc.insert(ignore_permissions=True)
	except frappe.UniqueValidationError:
		# A concurrent call with the same key committed first: undo this call's writes and replay theirs.
		rollback_quietly("vecto_idempotency", mark)
		return _replay(_find(scope, key), digest)
	return result


def payload_hash(payload: dict) -> str:
	canonical = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
	return hashlib.sha256(canonical.encode()).hexdigest()


def succeeded(result) -> bool:
	return isinstance(result, dict) and result.get("ok", True) is not False and not result.get("errors")


def retention_hours() -> int:
	# An unset Int reads as 0; treat 0 as "not configured" rather than "expire immediately".
	value = cint(frappe.db.get_single_value("TMS Settings", "idempotency_retention_hours"))
	return value if value > 0 else DEFAULT_RETENTION_HOURS


def delete_expired() -> int:
	"""Daily job: drop keys past their retention. These aren't audit rows; Vecto Tool Call keeps the audit."""
	names = frappe.get_all(
		"Vecto Idempotency Key", filters={"expires_at": ["<", now_datetime()]}, pluck="name"
	)
	if names:
		frappe.db.delete("Vecto Idempotency Key", {"name": ["in", names]})
	return len(names)


def _find(scope: str, key: str):
	return frappe.db.get_value(
		"Vecto Idempotency Key",
		{"user": frappe.session.user, "scope": scope, "idempotency_key": key},
		["name", "payload_hash", "response"],
		as_dict=True,
	)


def _replay(prior, digest: str) -> dict:
	if prior.payload_hash != digest:
		return _failure(
			"IDEMPOTENCY_CONFLICT",
			_("This idempotency key was already used with different arguments"),
			_("Use a new idempotency key for a different change."),
		)
	response = json.loads(prior.response) if isinstance(prior.response, str) else dict(prior.response)
	response["replayed"] = True
	return response


def _failure(code: str, message: str, hint: str | None = None) -> dict:
	return {"ok": False, "errors": [error(code, message, hint)]}
