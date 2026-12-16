# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Spaces (ADR-0010 §2, §11; brief 0023): standard Spaces are JSON in an app, synced into Vecto Space records on
migrate and read-only on a site. `space_for_user` gives the SPA a Space with navigation filtered for the user and
every block's state, so missing or incompatible components show as placeholders instead of disappearing.
"""

import hashlib
import json

import frappe
from frappe import _

from vecto.services import ui_registry as registry
from vecto.services.schema_check import errors as schema_errors
from vecto.services.ui_registry import RegistryError


def validate_space(space: dict, source: str) -> list[str]:
	problems = [f"{source}{e}" for e in schema_errors(space, registry.schema("space"))]
	if problems:
		return problems
	pages = {p["id"] for p in space["pages"]}
	seen = set()
	for group in space["navigation"]:
		for item in group["items"]:
			if item["page"] not in pages:
				problems.append(f"{source}: navigation {item['id']} points to unknown page {item['page']!r}")
	for page in space["pages"]:
		for block in page["blocks"]:
			if block["instance"] in seen:
				problems.append(f"{source}: block instance {block['instance']} is used twice")
			seen.add(block["instance"])
	return problems


def sync_standard_spaces() -> list[str]:
	"""Upsert every app's standard Spaces (hook `vecto_ui_spaces`) by space ID when their JSON changed. A standard
	Space no app ships any more is kept and flagged, never deleted. Returns log lines; raises on invalid JSON."""
	log, shipped = [], set()
	for app in frappe.get_installed_apps():
		for source in frappe.get_hooks("vecto_ui_spaces", app_name=app) or []:
			space = registry.read_json(app, source)
			problems = validate_space(space, f"{app}: {source}")
			if problems:
				raise RegistryError(
					"INVALID_SPACE",
					_("A standard Space is invalid: {0}").format("; ".join(problems)),
					_("Fix the Space JSON named here; see docs/ui/REGISTRY.md."),
				)
			shipped.add(space["id"])
			text = json.dumps(space, sort_keys=True)
			digest = hashlib.sha256(text.encode()).hexdigest()
			name = frappe.db.get_value("Vecto Space", {"space_id": space["id"]})
			if name and frappe.db.get_value("Vecto Space", name, "definition_hash") == digest:
				continue
			doc = frappe.get_doc("Vecto Space", name) if name else frappe.new_doc("Vecto Space")
			doc.update(
				{
					"space_id": space["id"],
					"title": space["title"],
					"icon": space.get("icon"),
					"is_standard": 1,
					"app": app,
					"definition": text,
					"definition_hash": digest,
				}
			)
			doc.flags.syncing_standard = True
			doc.save(ignore_permissions=True)  # migrate runs as Administrator; standard Spaces are app data
			log.append(f"Vecto Space {space['id']} synced from {app}")
	for name, space_id in frappe.get_all(
		"Vecto Space", filters={"is_standard": 1}, fields=["name", "space_id"], as_list=True
	):
		if space_id not in shipped:
			frappe.db.set_value("Vecto Space", name, "is_standard", 0)
			log.append(f"Vecto Space {space_id} is no longer shipped by an app; kept as a custom Space")
	return log


def space_for_user(space_id: str, user: str | None = None) -> dict:
	"""The Space as the user may see it: navigation without items for other roles or pages they can't use, and
	pages whose blocks carry `state` (ok, no_access, needs_update, unavailable) and the component's title."""
	name = frappe.db.get_value("Vecto Space", {"space_id": space_id})
	if not name:
		raise RegistryError(
			"SPACE_NOT_FOUND",
			_("Space {0} not found").format(space_id),
			_("Run bench migrate to sync the standard Spaces."),
		)
	if not frappe.has_permission("Vecto Space", "read", name, user=user):
		raise frappe.PermissionError(_("Not permitted to read Space {0}").format(space_id))
	row = frappe.db.get_value("Vecto Space", name, ["definition", "is_standard", "modified"], as_dict=True)
	space = json.loads(row.definition)
	known = registry.components()
	roles = set(frappe.get_roles(user))

	pages = []
	for page in space["pages"]:
		blocks = [_block(b, known, user) for b in page["blocks"]]
		pages.append({**page, "blocks": blocks})
	usable = {
		p["id"] for p in pages if not p["blocks"] or any(b["state"] != "no_access" for b in p["blocks"])
	}
	navigation = []
	for group in space["navigation"]:
		items = [
			item
			for item in group["items"]
			if item["page"] in usable and (not item.get("roles") or roles & set(item["roles"]))
		]
		if items:
			navigation.append({"section": group.get("section"), "items": items})
	return {
		"id": space["id"],
		"title": space["title"],
		"icon": space.get("icon"),
		"is_standard": bool(row.is_standard),
		"modified": str(row.modified),
		"navigation": navigation,
		"pages": pages,
	}


def _block(block: dict, known: dict, user: str | None) -> dict:
	component = known.get(block["component"])
	if not component:
		state, title, app = "unavailable", None, block["component"].split(".")[0]
	elif not registry.satisfies(component["version"], block["version"]):
		state, title, app = "needs_update", component["title"], component["app"]
	elif not registry.allowed(component, user):
		state, title, app = "no_access", component["title"], component["app"]
	else:
		state, title, app = "ok", component["title"], component["app"]
	return {
		**block,
		"config": block.get("config") or {},
		"state": state,
		"title": title,
		"app": app,
		"component_version": component["version"] if component else None,
	}
