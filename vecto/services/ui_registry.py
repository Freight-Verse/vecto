# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""The component registry (ADR-0010 §1, brief 0023).

Every installed app lists its manifest files in `hooks.py` as `vecto_ui_manifests`; Vecto registers its own
components the same way. Manifests are validated against `schema/manifest.schema.json`; duplicate IDs are refused.
The result is cached per deploy and cleared on migrate.
"""

import json
import os
import re

import frappe
from frappe import _

from vecto.exceptions import VectoError
from vecto.services.schema_check import errors as schema_errors

CACHE_KEY = "vecto_ui_registry"
SCHEMA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "ui", "schema")


class RegistryError(VectoError):
	"""A manifest or Space doesn't follow the contract."""


def schema(name: str) -> dict:
	with open(os.path.join(SCHEMA_DIR, f"{name}.schema.json")) as f:
		return json.load(f)


def read_json(app: str, path: str) -> dict:
	"""A JSON file listed in an app's hook, relative to the app's package folder."""
	full = frappe.get_app_path(app, *path.split("/"))
	with open(full) as f:
		return json.load(f)


def validate_manifest(manifest: dict, app: str, source: str) -> list[str]:
	"""Problems with one manifest, each naming the app and file; [] when it's valid."""
	where = f"{app}: {source}"
	problems = [f"{where}{e}" for e in schema_errors(manifest, schema("manifest"))]
	if problems:
		return problems
	if manifest["app"] != app:
		problems.append(f"{where}: declares app {manifest['app']!r} but is listed by {app!r}")
	for c in manifest["components"]:
		if c["id"].split(".")[0] != app:
			problems.append(f"{where}: {c['id']} must start with {app}.")
	return problems


def load() -> dict:
	"""{components: {id: {...component, app}}} from every installed app; raises RegistryError on any problem."""
	components, problems = {}, []
	for app in frappe.get_installed_apps():
		for source in frappe.get_hooks("vecto_ui_manifests", app_name=app) or []:
			try:
				manifest = read_json(app, source)
			except (OSError, ValueError) as e:
				problems.append(f"{app}: {source}: can't be read ({e})")
				continue
			found = validate_manifest(manifest, app, source)
			if found:
				problems += found
				continue
			for c in manifest["components"]:
				if c["id"] in components:
					first = components[c["id"]]["app"]
					problems.append(f"{c['id']} is registered twice: by {first} and by {app}")
					continue
				components[c["id"]] = {**c, "app": app, "sdk": manifest["sdk"]}
	if problems:
		raise RegistryError(
			"INVALID_MANIFEST",
			_("The UI registry has problems: {0}").format("; ".join(problems)),
			_("Fix the manifests named here; see docs/ui/REGISTRY.md."),
		)
	return {"components": components}


def components() -> dict:
	"""Registered components by ID, cached per deploy."""
	return frappe.cache.get_value(CACHE_KEY, generator=lambda: load())["components"]


def clear_cache() -> None:
	frappe.cache.delete_value(CACHE_KEY)


def refresh_modes(component: dict | None) -> list[str]:
	"""The refresh modes a component supports, as a list (brief 0031); the older single string still counts."""
	value = (component or {}).get("refresh")
	if isinstance(value, list):
		return value
	return [] if value in (None, "none") else [value]


def allowed(component: dict, user: str | None = None) -> bool:
	"""The component's capability hints hold for the user. A hint only hides; the server checks every request."""
	return all(
		frappe.has_permission(c["doctype"], c.get("ptype", "read"), user=user)
		for c in component.get("capabilities") or []
	)


# --- version ranges: ^1.2, ~1.2, >=1.2, 1.2.3 ---------------------------------------------------------------
_RANGE = re.compile(r"^(\^|~|>=)?(\d+)\.(\d+)(?:\.(\d+))?$")


def satisfies(version: str, wanted: str) -> bool:
	"""Whether semver `version` meets `wanted`: caret (same major), tilde (same minor), >= or exact."""
	match = _RANGE.match(wanted or "")
	if not match:
		return False
	op, major, minor, patch = (
		match.group(1),
		int(match.group(2)),
		int(match.group(3)),
		int(match.group(4) or 0),
	)
	have = tuple(int(p) for p in version.split("."))
	floor = (major, minor, patch)
	if op == "^":
		return have[0] == major and have >= floor
	if op == "~":
		return have[:2] == (major, minor) and have >= floor
	if op == ">=":
		return have >= floor
	return have == floor
