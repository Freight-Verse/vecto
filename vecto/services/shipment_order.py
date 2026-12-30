# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Shipment Orders (brief 0045): a customer's order with one pickup and several deliveries, split into loads.

Statuses are the business's own names over five fixed categories (ADR-0006): Received (before splitting: the order and
its stops change), Planned, In Progress, Delivered and Cancelled. Split turns the order into loads, exactly as its
preview showed; then the order follows its loads. The rules hold on every save, also from Desk, REST and the generic
tools."""

import hashlib
import json
from datetime import datetime
from urllib.parse import quote as encode

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt, get_datetime, get_system_timezone, getdate

from vecto.services.load_edit import _error
from vecto.services.preview import field_change, preview, realtime_mark, rollback_quietly
from vecto.services.status import category_of as load_category
from vecto.services.time_zones import location_zones

DOCTYPE = "Shipment Order"
STATUS = "Shipment Order Status"
CATEGORIES = ("Received", "Planned", "In Progress", "Delivered", "Cancelled")
OPEN = ("Received", "Planned", "In Progress")
SOURCES = ("Manual", "Email", "EDI 204", "Portal")
MODES = ("per_delivery", "fill_payload")
MONEY = 2
MOVED = ("In Transit", "Delivered", "Billing", "Closed")  # a load on its way or done
DONE = ("Delivered", "Billing", "Closed")

HEADER_FIELDS = (
	"shipper",
	"customer_po",
	"commodity",
	"equipment_type",
	"temperature",
	"currency",
	"weight_uom",
	"owner_user",
	"notes",
)
LATER_FIELDS = ("owner_user", "notes")  # what changes once the order is split
STOP_FIELDS = ("stop_type", "location", "window_start", "window_end", "weight", "pieces", "reference")
COUNTERS = ("loads_count", "loads_covered", "loads_delivered", "total_sell")
TOTALS = ("total_weight", "total_pieces", "deliveries", "pickup_location", "pickup_date")
FRAMEWORK = {"modified", "modified_by", "idx", "stops", "status"}
SORTS = {
	"shipment_number": "shipment_number",
	"status": "status",
	"pickup_date": "pickup_date",
	"total_weight": "total_weight",
	"deliveries": "deliveries",
	"creation": "creation",
}


class ShipmentOrderError(frappe.ValidationError):
	pass


# --- statuses -----------------------------------------------------------------------------------------------------
def category_of(status: str | None) -> str | None:
	return frappe.db.get_value(STATUS, status, "category") if status else None


def _locked_status(status: str | None):
	"""(category, is_active) as committed now, under a shared lock until this save ends (ShipmentOrderStatus.in_use)."""
	if not status:
		return None
	rows = frappe.db.sql(
		"select category, is_active from `tabShipment Order Status` where name = %s lock in share mode",
		(status,),
	)
	return rows[0] if rows else None


def default_status(category: str) -> str:
	"""The default active status of a category, else its first active one."""
	rows = frappe.get_all(
		STATUS,
		filters={"category": category, "is_active": 1},
		fields=["name"],
		order_by="is_default_for_category desc, sequence asc, name asc",
		limit=1,
	)
	if not rows:
		raise ShipmentOrderError(_("No active Shipment Order Status in category {0}.").format(_(category)))
	return rows[0].name


def statuses_in(categories) -> list[str]:
	return frappe.get_all(STATUS, filters={"category": ["in", list(categories)]}, pluck="name")


# --- weights ------------------------------------------------------------------------------------------------------
def convert(value, from_uom: str | None, to_uom: str | None) -> float | None:
	"""A weight in another unit: the same unit as is, pounds and kilograms both ways; None when it can't be."""
	if cstr(from_uom) == cstr(to_uom):
		return flt(value)
	from vecto.services.rating import pounds

	lb, per = pounds(value, from_uom), pounds(1, to_uom)
	if lb is None or not per:
		return None
	return lb / per


def check_equipment(doc) -> None:
	"""Equipment Type: a Max Payload is stored with its unit (AGENTS.md: weight is value + UOM)."""
	if flt(doc.get("max_payload")) < 0:
		frappe.throw(_("Max Payload is 0 or more."), frappe.ValidationError)
	if flt(doc.get("max_payload")) > 0 and not doc.get("payload_uom"):
		frappe.throw(_("Pick the Payload UOM for the Max Payload."), frappe.ValidationError)


def payload(equipment_type: str | None, uom: str | None) -> float | None:
	"""The equipment's Max Payload in the order's weight unit, or None when it has none or it can't be converted."""
	if not equipment_type:
		return None
	row = frappe.db.get_value("Equipment Type", equipment_type, ["max_payload", "payload_uom"], as_dict=True)
	if not row or flt(row.max_payload) <= 0 or not row.payload_uom:
		return None  # a payload without its unit can't be read in the order's unit
	return convert(row.max_payload, row.payload_uom, uom)


# --- validate (every save) ----------------------------------------------------------------------------------------
def validate_order(doc) -> None:
	"""Shipment Order validate: the rules hold for every save, also from Desk, REST and the generic tools."""
	before = None if doc.is_new() else doc.get_doc_before_save()
	doc.status = doc.status or default_status("Received")
	locked = _locked_status(doc.status)
	if not locked:
		frappe.throw(_("Shipment Order Status {0} not found.").format(doc.status), ShipmentOrderError)
	category, active = locked
	if (doc.is_new() or doc.has_value_changed("status")) and not active:
		frappe.throw(
			_("{0} is turned off in Settings → Shipment Order Statuses.").format(doc.status),
			ShipmentOrderError,
		)
	if doc.flags.vecto_category and category != doc.flags.vecto_category:
		frappe.throw(
			_("{0} was moved to category {1} in Settings just now. Try again.").format(doc.status, category),
			ShipmentOrderError,
		)
	# Came From is the channel's: orders made in Vecto, by a tool or in Desk are Manual; an intake channel sets
	# `flags.vecto_source` (brief 0045, decision 6). It never changes after.
	if doc.is_new():
		if not (doc.flags.vecto_source and doc.source in SOURCES):
			doc.source = "Manual"
	elif before is not None:
		doc.source = before.source
	if doc.is_new() and not doc.flags.vecto_shipment:
		reset_plain_insert(doc, category)
	if before and not doc.flags.vecto_shipment:
		check_plain_edit(doc, before, category)
	if not doc.currency:  # ShipmentOrder.insert sets it first, before Frappe fills the site's currency
		from vecto.services.rate_sheet import company_currency

		doc.currency = company_currency()
	if not doc.weight_uom:
		doc.weight_uom = frappe.db.get_single_value("TMS Settings", "default_weight_uom")
	if not doc.weight_uom and any(flt(s.weight) for s in doc.get("stops") or []):
		frappe.throw(_("Pick the weight unit: a weight is stored with its unit."), ShipmentOrderError)
	check_stops(doc)
	apply_totals(doc)


def check_stops(doc) -> None:
	"""One pickup, first, then one or more deliveries; windows end after they start; weights and pallets 0 or more."""
	stops = doc.get("stops") or []
	if not stops:
		return  # a new order may start without stops; Split needs them
	pickups = [s for s in stops if s.stop_type == "Pickup"]
	if len(pickups) != 1 or stops[0].stop_type != "Pickup":
		frappe.throw(_("A shipment order has one pickup, as its first stop."), ShipmentOrderError)
	for i, stop in enumerate(stops, start=1):
		stop.sequence = i
		stop.idx = i  # the order rows are stored and read back in, whatever idx a caller sent
		if stop.stop_type not in ("Pickup", "Delivery"):
			frappe.throw(_("Stop {0}: a stop is a Pickup or a Delivery.").format(i), ShipmentOrderError)
		if not stop.location:
			frappe.throw(_("Stop {0}: pick the facility.").format(i), ShipmentOrderError)
		if flt(stop.weight) < 0 or flt(stop.pieces) < 0 or flt(stop.pieces) != cint(stop.pieces):
			frappe.throw(
				_("Stop {0}: weight is 0 or more, and pallets a whole number 0 or more.").format(i),
				ShipmentOrderError,
			)
		if (
			stop.window_start
			and stop.window_end
			and get_datetime(stop.window_end) < get_datetime(stop.window_start)
		):
			frappe.throw(_("Stop {0}: the window ends after it starts.").format(i), ShipmentOrderError)
	deliveries = stops[1:]
	if not deliveries:
		frappe.throw(_("Add at least one delivery after the pickup."), ShipmentOrderError)
	pickup = stops[0]
	pickup.weight = sum(flt(s.weight) for s in deliveries)  # the pickup carries what is delivered
	pickup.pieces = sum(cint(s.pieces) for s in deliveries)


def local_date(stop):
	"""The calendar date of a stop's window in its facility's time zone (AGENTS.md: windows are the facility's)."""
	from vecto.services.time_zones import to_local

	at = stop and (stop.window_start or stop.window_end)  # a window may give only its end
	if not at:
		return None
	zone = location_zones([stop.location]).get(stop.location) or get_system_timezone()
	return getdate(to_local(at, zone))


def apply_totals(doc) -> None:
	stops = doc.get("stops") or []
	deliveries = [s for s in stops if s.stop_type == "Delivery"]
	doc.total_weight = sum(flt(s.weight) for s in deliveries)
	doc.total_pieces = sum(cint(s.pieces) for s in deliveries)
	doc.deliveries = len(deliveries)
	pickup = stops[0] if stops and stops[0].stop_type == "Pickup" else None
	doc.pickup_location = pickup.location if pickup else None
	doc.pickup_date = local_date(pickup)


def _stop_value(field: str, value):
	if field == "weight":
		return flt(value)  # 100 and 100.0 are the same weight
	if field == "pieces":
		return cint(value)
	if field in ("window_start", "window_end"):
		return cstr(get_datetime(value)) if value else ""
	return cstr(value)


def _stop_rows(rows) -> list:
	return [tuple(_stop_value(f, r.get(f)) for f in (*STOP_FIELDS, "load")) for r in rows or []]


def _differs(fieldtype: str, a, b) -> bool:
	if fieldtype in ("Int", "Float", "Currency", "Percent", "Check"):
		return flt(a) != flt(b)  # 0 and 0.0 and None are the same number
	return cstr(a) != cstr(b)


def check_plain_edit(doc, before, category: str | None) -> None:
	"""A saved order changed without Vecto's actions: before splitting its details and stops may change, after it
	only the owner and notes; the status only within its category. Loads, counts and splitting come from Vecto."""
	was = category_of(before.status)
	if was == "Received":
		allowed = set(HEADER_FIELDS) | FRAMEWORK
	elif was in OPEN:
		allowed = set(LATER_FIELDS) | FRAMEWORK
	else:
		allowed = set(FRAMEWORK)  # Delivered and Cancelled orders are done, as save refuses them
	refused = [
		f.fieldname
		for f in doc.meta.fields
		if f.fieldname not in allowed
		and f.fieldname not in TOTALS  # worked out again
		and f.fieldtype not in ("Section Break", "Column Break", "Tab Break", "Table")
		and _differs(f.fieldtype, doc.get(f.fieldname), before.get(f.fieldname))
	]
	if category != was:
		refused.append("status")
	new_rows, old_rows = _stop_rows(doc.get("stops")), _stop_rows(before.get("stops"))
	if was != "Received" and new_rows != old_rows:
		refused.append("stops")
	elif [r[-1] for r in new_rows if r[-1]] != [r[-1] for r in old_rows if r[-1]]:
		refused.append("stops")  # a stop's load is set by Split only
	if refused:
		labels = ", ".join(dict.fromkeys(_(doc.meta.get_label(f)) for f in refused))
		frappe.throw(
			_("{0} is {1}: {2} can't be changed here. Use the order's actions in Vecto.").format(
				doc.shipment_number, before.status, labels
			),
			ShipmentOrderError,
		)


def reset_plain_insert(doc, category: str | None) -> None:
	"""An order inserted without Vecto (Desk, REST, the generic tools) starts Received, with no loads."""
	if category != "Received":
		frappe.throw(_("A new shipment order starts Received; Split moves it on."), ShipmentOrderError)
	for field in COUNTERS:
		doc.set(field, 0)
	for stop in doc.get("stops") or []:
		stop.load = None


def check_load_link(load) -> None:
	"""Load Order validate: `shipment_order` is set by Split only, when the load is created, and never changes."""
	if load.is_new():
		if not load.flags.vecto_shipment:
			load.shipment_order = None
		return
	before = load.get_doc_before_save()
	if before is not None and cstr(load.shipment_order) != cstr(before.shipment_order):
		load.shipment_order = before.shipment_order


# --- following the loads ------------------------------------------------------------------------------------------
def on_load_update(load, method=None) -> None:
	"""Load Order on_update: its order's counts and status follow (brief 0045)."""
	if load.shipment_order and not load.flags.vecto_shipment:
		refresh(load.shipment_order)
		# This save's snapshot can predate another load of the order committing meanwhile (REPEATABLE READ): once this
		# commits, a job counts again from a fresh snapshot, so two loads delivered at once both count. The job only
		# recounts what is committed, so one left over from a preview that rolled back changes nothing.
		frappe.enqueue(
			"vecto.services.shipment_order.refresh_job",
			queue="short",
			order=load.shipment_order,
			enqueue_after_commit=True,  # one per committed change, never deduplicated: each sees its own commit
		)


def _billed_cancellations(names: list) -> set:
	"""The loads among `names` that reached Billing from a cancellation (a cancellation fee), not from a delivery.
	One query for all their status logs."""
	if not names:
		return set()
	from vecto.services.billing import status_before_billing
	from vecto.services.status import get_status

	logs: dict = {}
	for row in frappe.get_all(
		"Load Status Log",
		filters={"parenttype": "Load Order", "parent": ["in", names]},
		fields=["parent", "status", "timestamp", "idx"],
	):
		logs.setdefault(row.parent, []).append(row)
	out = set()
	for name, rows in logs.items():
		before = status_before_billing(rows, fallback=False)
		if before and (get_status(before) or {}).get("category") == "Cancelled":
			out.add(name)
	return out


def load_counts(order: str) -> dict:
	rows = frappe.get_all(
		"Load Order",
		filters={"shipment_order": order},
		fields=["name", "status", "assigned_carrier", "total_sell", "currency"],
	)
	currency = frappe.db.get_value(DOCTYPE, order, "currency")
	billed_cancellations = _billed_cancellations([r.name for r in rows if load_category(r.status) in DONE])
	# Cancelled loads aren't counted, nor a cancellation billed afterwards: it moved no freight.
	live = [r for r in rows if load_category(r.status) != "Cancelled" and r.name not in billed_cancellations]
	categories = [load_category(r.status) for r in live]
	return {
		"loads_count": len(live),
		"loads_covered": sum(1 for r in live if r.assigned_carrier),
		"loads_delivered": sum(1 for c in categories if c in DONE),
		# In the order's currency only: Vecto never converts, so a load moved to another currency isn't added.
		"total_sell": flt(sum(flt(r.total_sell) for r in live if r.currency == currency), MONEY),
		"moved": any(c in MOVED for c in categories),
	}


def follow_category(current: str | None, counts: dict) -> str | None:
	"""The category the loads put the order in; None keeps it (Received before splitting, Cancelled stays)."""
	if current in (None, "Received", "Cancelled") or not counts["loads_count"]:
		return None
	if counts["loads_delivered"] == counts["loads_count"]:
		return "Delivered"
	if counts["moved"]:
		return "In Progress"
	return "Planned"


def refresh_job(order: str) -> None:
	"""Count again after a load's change committed. The transaction starts here, so it reads after the order lock."""
	frappe.db.commit()  # nosemgrep: a fresh transaction, so the snapshot starts after the lock below
	refresh(order)


def refresh(order: str) -> None:
	"""Work out the order's counts and status from its loads. Runs as the save that changed a load, so it reads every
	load of the order; the order row is locked first."""
	row = frappe.db.get_value(DOCTYPE, order, ["name", "status", *COUNTERS], as_dict=True, for_update=True)
	if not row:
		return
	counts = load_counts(order)
	values = {k: counts[k] for k in COUNTERS if flt(counts[k]) != flt(row.get(k))}
	category = category_of(row.status)
	to = follow_category(category, counts)
	if to and to != category:
		try:
			target = default_status(to)
		except ShipmentOrderError:
			target = None  # no active status in that category: the order stays, the load's save goes on
		locked = _locked_status(target)  # an admin may be moving it to another category right now
		if target and locked and locked[0] == to and cint(locked[1]):
			values["status"] = target
	if values:
		# notify: open Shipments lists and the order's page hear of it (list_update, doc_update), as a save does.
		frappe.get_doc(DOCTYPE, order).db_set(values, notify=True)
	if "status" in values:
		frappe.get_doc(DOCTYPE, order).add_comment(
			"Info", _("Moved to {0} as its loads moved.").format(values["status"])
		)


# --- reads --------------------------------------------------------------------------------------------------------
def is_staff(user: str | None = None) -> bool:
	user = user or frappe.session.user
	return user == "Administrator" or frappe.get_cached_value("User", user, "user_type") == "System User"


def order_url(number: str | None) -> str | None:
	return f"/vecto/shipments/{encode(number, safe='')}" if number else None


def _titles(doctype: str, field: str, names) -> dict:
	names = [n for n in set(names) if n]
	if not names or not frappe.has_permission(doctype, "read"):
		return {}
	return dict(
		frappe.get_list(
			doctype,
			filters={"name": ["in", names]},
			fields=["name", field],
			as_list=True,
			limit_page_length=0,
		)
	)


def _places(names) -> dict:
	"""Facility name and "City, ST" for the ones this user may read."""
	names = [n for n in set(names) if n]
	if not names or not frappe.has_permission("TMS Location", "read"):
		return {}
	rows = frappe.get_list(
		"TMS Location",
		filters={"name": ["in", names]},
		fields=["name", "location_name", "city", "state"],
		limit_page_length=0,
	)
	return {
		r.name: {
			"title": r.location_name,
			"place": ", ".join(p for p in (r.city, cstr(r.state).upper()) if p),
		}
		for r in rows
	}


def _local_stop(s, places: dict, zones: dict) -> dict:
	"""A stop as screens and tools read it: windows in the facility's own time zone, with its abbreviation (AGENTS.md:
	appointment windows show in the facility's local time). Stored values stay in system time."""
	from vecto.services.time_zones import abbreviation, iso, to_local

	zone = zones.get(s.location) or get_system_timezone()
	start = to_local(s.window_start, zone) if s.window_start else None
	end = to_local(s.window_end, zone) if s.window_end else None
	return {
		"sequence": cint(s.sequence),
		"stop_type": s.stop_type,
		"location": s.location,
		"location_title": (places.get(s.location) or {}).get("title"),
		"location_place": (places.get(s.location) or {}).get("place"),
		"window_start": iso(start),
		"window_end": iso(end),
		"time_zone": zone,
		"time_zone_abbr": abbreviation(start or end, zone),
		"weight": flt(s.weight),
		"pieces": cint(s.pieces),
		"reference": s.reference,
	}


def _status_info(names) -> dict:
	names = [n for n in set(names) if n]
	if not names:
		return {}
	return {
		r.name: r
		for r in frappe.get_all(STATUS, filters={"name": ["in", names]}, fields=["name", "category", "color"])
	}


def resolve(ref: str) -> str | None:
	if not ref:
		return None
	if frappe.db.exists(DOCTYPE, ref):
		return ref
	return frappe.db.get_value(DOCTYPE, {"shipment_number": ref}, "name")


def search(
	*,
	query: str | None = None,
	status: str | None = None,
	category: str | None = None,
	shipper: str | None = None,
	view: str | None = None,
	sort: list | None = None,
	cursor: str | None = None,
	limit: int = 30,
) -> dict:
	"""Shipment orders this user may read: {items, total, next_cursor, has_more, can_create}. `view` "open" keeps
	orders not yet delivered or cancelled; the default order is the newest first."""
	if not is_staff() or not frappe.has_permission(DOCTYPE, "read"):
		raise frappe.PermissionError(_("Not permitted to read shipment orders"))
	filters = {}
	keep = None
	if category:
		if category not in CATEGORIES:
			raise frappe.ValidationError(_("Unknown shipment order status category {0}").format(category))
		keep = set(statuses_in([category]))
	if view == "open":
		keep = set(statuses_in(OPEN)) if keep is None else keep & set(statuses_in(OPEN))
	if status:
		keep = {status} if keep is None else keep & {status}
	if keep is not None:
		filters["status"] = ["in", sorted(keep) or [""]]
	if shipper:
		filters["shipper"] = shipper
	or_filters = None
	text = cstr(query).strip()
	if text:
		like = f"%{text}%"
		or_filters = {"shipment_number": ["like", like], "customer_po": ["like", like]}
		if frappe.has_permission("Shipper", "read"):
			found = frappe.get_list(
				"Shipper", filters={"shipper_name": ["like", like]}, pluck="name", limit_page_length=0
			)
			if found:
				or_filters["shipper"] = ["in", found]
	order = []
	for s in sort or []:
		field = SORTS.get(cstr((s or {}).get("field")))
		if not field:
			raise frappe.ValidationError(
				_("Can't sort shipment orders by {0}").format(cstr((s or {}).get("field")))
			)
		order.append(f"`tab{DOCTYPE}`.`{field}` {'asc' if cstr(s.get('dir')).lower() == 'asc' else 'desc'}")
	order.append(f"`tab{DOCTYPE}`.`creation` desc")
	total = cint(
		(
			frappe.get_list(
				DOCTYPE, filters=filters, or_filters=or_filters, fields=[{"COUNT": "name", "as": "total"}]
			)
			or [{}]
		)[0].get("total")
	)
	start = cint(cursor) if cursor else 0
	size = max(1, min(cint(limit) or 30, 50))
	rows = frappe.get_list(
		DOCTYPE,
		filters=filters,
		or_filters=or_filters,
		fields=[
			"name",
			"shipment_number",
			"status",
			"shipper",
			"customer_po",
			"source",
			"pickup_location",
			"pickup_date",
			"deliveries",
			"total_weight",
			"weight_uom",
			"loads_count",
			"loads_covered",
			"loads_delivered",
		],
		order_by=", ".join(order),
		limit_start=start,
		limit_page_length=size,
	)
	items = _items(rows)
	more = start + len(items) < total
	return {
		"items": items,
		"total": total,
		"next_cursor": str(start + len(items)) if more else None,
		"has_more": more,
		"can_create": bool(frappe.has_permission(DOCTYPE, "create")),
	}


def _items(rows) -> list[dict]:
	shippers = _titles("Shipper", "shipper_name", [r.shipper for r in rows])
	places = _places([r.pickup_location for r in rows])
	info = _status_info([r.status for r in rows])
	return [
		{
			"name": r.name,
			"shipment_number": r.shipment_number,
			"status": r.status,
			"status_category": (info.get(r.status) or {}).get("category"),
			"status_color": (info.get(r.status) or {}).get("color"),
			"shipper": r.shipper,
			"shipper_title": shippers.get(r.shipper),
			"customer_po": r.customer_po,
			"source": r.source,
			"pickup_location": r.pickup_location,
			"pickup_place": (places.get(r.pickup_location) or {}).get("place"),
			"pickup_date": cstr(r.pickup_date) if r.pickup_date else None,
			"deliveries": cint(r.deliveries),
			"total_weight": flt(r.total_weight),
			"weight_uom": r.weight_uom,
			"loads_count": cint(r.loads_count),
			"loads_covered": cint(r.loads_covered),
			"loads_delivered": cint(r.loads_delivered),
			"url": order_url(r.shipment_number),
		}
		for r in rows
	]


def get(ref: str) -> dict:
	"""One order: details, stops, loads, totals, progress, activity and actions."""
	name = resolve(ref)
	if not name:
		raise frappe.DoesNotExistError(_("Shipment Order {0} not found").format(ref))
	if not is_staff() or not frappe.has_permission(DOCTYPE, "read", name):
		raise frappe.PermissionError(_("Not permitted to read shipment order {0}").format(ref))
	return shape(frappe.get_doc(DOCTYPE, name))


def _loads(doc) -> list[dict]:
	if not doc.name or doc.is_new() or not frappe.has_permission("Load Order", "read"):
		return []
	rows = frappe.get_list(
		"Load Order",
		filters={"shipment_order": doc.name},
		fields=[
			"name",
			"load_number",
			"status",
			"assigned_carrier",
			"destination",
			"delivery_date",
			"weight",
			"weight_uom",
			"total_sell",
			"currency",
		],
		order_by="creation asc, name asc",
		limit_page_length=0,
	)
	from vecto.services.status import get_status

	carriers = _titles("Carrier", "carrier_name", [r.assigned_carrier for r in rows])
	places = _places([r.destination for r in rows])
	out = []
	for r in rows:
		info = get_status(r.status) or {}
		out.append(
			{
				"name": r.name,
				"load_number": r.load_number,
				"status": r.status,
				"status_category": info.get("category"),
				"status_color": info.get("color"),
				"carrier": r.assigned_carrier,
				"carrier_title": carriers.get(r.assigned_carrier),
				"destination_place": (places.get(r.destination) or {}).get("place"),
				"delivery_date": cstr(r.delivery_date) if r.delivery_date else None,
				"weight": flt(r.weight),
				"weight_uom": r.weight_uom,  # the load's own unit: it can be edited after the split
				"total_sell": flt(r.total_sell, MONEY),
				"currency": r.currency,
				"url": f"/vecto/loads/{encode(r.load_number, safe='')}" if r.load_number else None,
			}
		)
	return out


def activity(doc) -> list[dict]:
	"""What happened to the order, oldest first: created, then its Info comments (split, cancelled, moved)."""
	if not doc.name or doc.is_new():
		return []
	out = [
		{
			"on": cstr(doc.creation),
			"text": _("Shipment Order {0} created").format(doc.shipment_number),
		}
	]
	for c in frappe.get_all(
		"Comment",
		filters={
			"reference_doctype": DOCTYPE,
			"reference_name": doc.name,
			"comment_type": ["in", ["Info", "Comment"]],
		},
		fields=["creation", "content", "comment_type"],
		order_by="creation asc",
		limit=50,
	):
		out.append({"on": cstr(c.creation), "text": frappe.utils.strip_html(cstr(c.content))})
	return out


def progress(doc, category: str | None, loads: list[dict]) -> list[dict]:
	"""Board 78's steps: Received, Planned Into Loads, Covered (n of m), Delivered (n)."""
	count = cint(doc.loads_count)
	return [
		{"step": "received", "label": _("Received"), "on": cstr(doc.creation), "done": True},
		{
			"step": "planned",
			"label": _("Planned Into Loads"),
			"value": count or None,
			"done": bool(count),
		},
		{
			"step": "covered",
			"label": _("Covered"),
			"value": cint(doc.loads_covered),
			"of": count or None,
			"done": bool(count) and cint(doc.loads_covered) == count,
		},
		{
			"step": "delivered",
			"label": _("Delivered"),
			"value": cint(doc.loads_delivered),
			"of": count or None,
			"done": category == "Delivered",
		},
	]


def can_write(name: str | None = None) -> bool:
	return is_staff() and bool(frappe.has_permission(DOCTYPE, "write", name) if name else False)


def actions(doc, category: str | None) -> list[str]:
	if not can_write(doc.name):
		return []
	out = []
	if category == "Received":
		out.append("save")
		if frappe.has_permission("Load Order", "create"):
			out.append("split")
	elif category in OPEN:
		out.append("save")
	if category in OPEN and not cint(doc.loads_count):
		out.append("cancel")
	return out


def shape(doc) -> dict:
	info = _status_info([doc.status]).get(doc.status) or {}
	category = info.get("category")
	places = _places([s.location for s in doc.get("stops") or []])
	zones = location_zones([s.location for s in doc.get("stops") or []])
	loads = _loads(doc)
	numbers = {r["name"]: r["load_number"] for r in loads}
	limit = payload(doc.equipment_type, doc.weight_uom)
	out = {f: doc.get(f) for f in HEADER_FIELDS}
	out["source"] = doc.source
	out.update(
		{
			"name": doc.name,
			"shipment_number": doc.shipment_number,
			"status": doc.status,
			"status_category": category,
			"status_color": info.get("color"),
			"shipper_title": _titles("Shipper", "shipper_name", [doc.shipper]).get(doc.shipper),
			"commodity_title": doc.commodity,
			"stops": [
				{
					"name": s.name,
					"idx": s.idx,
					**_local_stop(s, places, zones),
					# Only a load the reader may open (the loads list is read with their permissions).
					"load": s.load if s.load in numbers else None,
					"load_number": numbers.get(s.load),
				}
				for s in doc.get("stops") or []
			],
			"loads": loads,
			"total_weight": flt(doc.total_weight),
			"total_pieces": cint(doc.total_pieces),
			"deliveries": cint(doc.deliveries),
			"pickup_date": cstr(doc.pickup_date) if doc.pickup_date else None,
			"loads_count": cint(doc.loads_count),
			"loads_covered": cint(doc.loads_covered),
			"loads_delivered": cint(doc.loads_delivered),
			"total_sell": flt(doc.total_sell, MONEY),
			"max_payload": limit,
			"payload_uom": doc.weight_uom if limit else None,
			"progress": progress(doc, category, loads),
			"activity": activity(doc),
			"modified": cstr(doc.modified),
			"can_edit": category == "Received" and can_write(doc.name),
			"actions": actions(doc, category) if doc.name and not doc.is_new() else [],
			"url": order_url(doc.shipment_number),
		}
	)
	return out


# --- writes -------------------------------------------------------------------------------------------------------
def _result(dry_run: bool) -> dict:
	return {
		"ok": False,
		"dry_run": bool(dry_run),
		"replayed": False,
		"preview": None,
		"errors": [],
		"warnings": [],
		"order": None,
	}


def _refuse(result: dict, code: str, message: str, hint: str | None = None, field: str | None = None) -> dict:
	result["errors"] = [_error(code, message, hint, field=field)]
	return result


def _open(ref: str, result: dict, modified: str | None):
	"""The order locked for a change, or None with the error in `result`."""
	name = resolve(ref)
	if not name:
		_refuse(result, "NOT_FOUND", _("Shipment Order {0} not found.").format(ref))
		return None
	if not can_write(name):
		_refuse(result, "NOT_PERMITTED", _("You can't change this shipment order."))
		return None
	doc = frappe.get_doc(DOCTYPE, name, for_update=True)
	if modified and get_datetime(modified) != get_datetime(doc.modified):
		_refuse(
			result,
			"RECORD_CHANGED",
			_("Someone changed {0} since you opened it.").format(doc.shipment_number),
			_("Reload the order and make your change again."),
		)
		return None
	return doc


def _check_values(values: dict, category: str | None) -> list[dict]:
	allowed = set(HEADER_FIELDS) | {"stops"} if category in (None, "Received") else set(LATER_FIELDS)
	errors = []
	for field in sorted(set(values) - allowed):
		if field in set(HEADER_FIELDS) | {"stops"}:
			errors.append(
				_error("NOT_EDITABLE", _("After splitting, only the owner and notes change."), field=field)
			)
		else:
			errors.append(_error("UNKNOWN_FIELD", _("Unknown field {0}.").format(field), field=field))
	stops = values.get("stops")
	if "stops" in values and not isinstance(stops, list | tuple):  # null too: send [] to clear the stops
		return [*errors, _error("INVALID", _("Stops are a list of rows."), field="stops")]
	for i, row in enumerate(stops or [], start=1):
		if not isinstance(row, dict):
			errors.append(
				_error("INVALID", _("Stop {0}: a row has a type and a facility.").format(i), field="stops")
			)
			continue
		if row.get("stop_type", "Delivery") not in ("Pickup", "Delivery"):
			errors.append(_error("INVALID", _("Stop {0}: a Pickup or a Delivery.").format(i), field="stops"))
		if not row.get("location"):
			errors.append(_error("REQUIRED", _("Stop {0}: pick the facility.").format(i), field="stops"))
		for key in ("weight", "pieces"):
			try:
				number = float(row.get(key) or 0)
				bad = number < 0 or number != number or number in (float("inf"),)
				bad = bad or (key == "pieces" and not number.is_integer())  # pallets are whole
			except TypeError, ValueError:
				bad = True
			if bad:
				errors.append(
					_error(
						"INVALID",
						_("Stop {0}: weight is 0 or more, and pallets a whole number 0 or more.").format(i),
						field="stops",
					)
				)
				break
		for key in ("window_start", "window_end"):
			if row.get(key):
				try:
					# The parser the facility-time conversion uses: a looser format would skip the conversion.
					datetime.fromisoformat(cstr(row[key]).replace("T", " "))
				except Exception:
					errors.append(
						_error(
							"INVALID",
							_("Stop {0}: a window is a date and time (YYYY-MM-DD HH:MM).").format(i),
							field="stops",
						)
					)
					break
	return errors


def save(
	name: str | None,
	values: dict,
	*,
	modified: str | None = None,
	dry_run: bool = True,
	source: str | None = None,
) -> dict:
	"""Create an order (`name` empty) or change one, preview first. Before splitting: HEADER_FIELDS and `stops` (every
	stop: stop_type, location, window_start, window_end, weight, pieces, reference). After: owner_user and notes.
	`source` is for a channel's own call (EDI 204), never from a tool: a new order then Came From it."""
	result = _result(dry_run)
	values = dict(values or {})
	if name:
		doc = _open(name, result, modified)
		if not doc:
			return result
		category = category_of(doc.status)
		if category not in OPEN:
			return _refuse(
				result,
				"NOT_EDITABLE",
				_("{0} is {1}: it no longer changes.").format(doc.shipment_number, doc.status),
			)
	else:
		if not is_staff() or not frappe.has_permission(DOCTYPE, "create"):
			return _refuse(result, "NOT_PERMITTED", _("You can't create shipment orders."))
		if not values.get("shipper"):
			return _refuse(result, "REQUIRED", _("Pick the customer."), field="shipper")
		doc = frappe.new_doc(DOCTYPE)
		if source in SOURCES:
			doc.source = source
			doc.flags.vecto_source = True
		# A new order is Received, whatever default a user or User Permission sets for the status link.
		doc.status = default_status("Received")
		if not values.get("currency"):
			from vecto.services.rate_sheet import company_currency

			# new_doc filled the site's default currency; the order is in the company's unless one is sent.
			doc.currency = company_currency()
		category = None
	errors = _check_values(values, category)
	if isinstance(values.get("stops"), tuple):
		values["stops"] = list(values["stops"])
	if not errors and isinstance(values.get("stops"), list):
		from vecto.services.load_edit import _stops_to_system

		# Windows are typed in each facility's time zone, as the order shows them; stored in system time.
		values["stops"], errors = _stops_to_system(doc, values["stops"])
	if errors:
		result["errors"] = errors
		return result
	tracked = (*HEADER_FIELDS, "total_weight", "deliveries")
	old = {f: doc.get(f) for f in tracked}
	old_stops = _stop_rows(doc.get("stops"))
	for field, value in values.items():
		if field == "stops":
			kept = {s.name: s.load for s in doc.get("stops") or []}
			doc.set("stops", [])
			for row in value or []:
				doc.append(
					"stops",
					{
						"stop_type": row.get("stop_type") or "Delivery",
						"location": row.get("location"),
						"window_start": row.get("window_start") or None,
						"window_end": row.get("window_end") or None,
						"weight": flt(row.get("weight")),
						"pieces": cint(row.get("pieces")),
						"reference": cstr(row.get("reference")).strip() or None,
						"load": kept.get(row.get("name")),
					},
				)
		else:
			doc.set(field, None if value == "" else value)
	doc.flags.vecto_shipment = True
	doc.flags.vecto_preview = bool(dry_run)
	mark = realtime_mark()
	frappe.db.savepoint("vecto_shipment_save")
	try:
		doc.insert() if doc.is_new() else doc.save()
	except frappe.PermissionError:
		rollback_quietly("vecto_shipment_save", mark)
		frappe.clear_last_message()
		return _refuse(result, "NOT_PERMITTED", _("This order links a record you can't use."))
	except (frappe.ValidationError, frappe.LinkValidationError) as e:
		rollback_quietly("vecto_shipment_save", mark)
		frappe.clear_last_message()
		return _refuse(result, "VALIDATION", cstr(e) or _("The order couldn't be saved."))
	changes = [
		field_change(DOCTYPE, doc.name if name else None, f, old[f], doc.get(f))
		for f in tracked
		if cstr(old[f] if old[f] is not None else "") != cstr(doc.get(f) if doc.get(f) is not None else "")
		and not (f == "total_weight" and flt(old[f]) == flt(doc.get(f)))
	]
	if _stop_rows(doc.get("stops")) != old_stops:
		changes.append(
			field_change(
				DOCTYPE, doc.name if name else None, "stops", len(old_stops), len(doc.get("stops") or [])
			)
		)
	if name and not changes:
		rollback_quietly("vecto_shipment_save", mark)
		return _refuse(result, "NO_CHANGE", _("Nothing to change."))
	result.update(ok=True, preview=preview(changes=changes), order=shape(doc))
	if dry_run:
		rollback_quietly("vecto_shipment_save", mark)
		if not name:
			result["order"]["name"] = result["order"]["shipment_number"] = result["order"]["url"] = None
	return result


# Split into loads (boards 77, 78) ----------------------------------------------------------------------------------
def plan(doc, mode: str) -> dict:
	"""The trucks for a split: {trucks: [{stops, weight, pieces, percent, over}], payload, payload_uom, warnings}.
	`per_delivery` gives each delivery its own truck; `fill_payload` adds deliveries in stop order until the next would
	go over the payload, never splitting one; a delivery heavier than the payload gets its own truck."""
	stops = doc.get("stops") or []
	deliveries = [s for s in stops if s.stop_type == "Delivery"]
	limit = payload(doc.equipment_type, doc.weight_uom)
	groups: list[list] = []
	if mode == "per_delivery":
		groups = [[d] for d in deliveries]
	else:
		current: list = []
		weight = 0.0
		for d in deliveries:
			w = flt(d.weight)
			if current and weight + w > limit + 1e-9:
				groups.append(current)
				current, weight = [], 0.0
			current.append(d)
			weight += w
		if current:
			groups.append(current)
	warnings = []
	trucks = []
	for i, group in enumerate(groups, start=1):
		weight = sum(flt(d.weight) for d in group)
		over = bool(limit) and weight > limit + 1e-9
		if over:
			warnings.append(
				_("Truck {0} carries {1} {2}, over the {3} {2} payload set for {4}.").format(
					i,
					frappe.format(weight, "Float"),
					doc.weight_uom or "",
					frappe.format(limit, "Float"),
					doc.equipment_type,
				)
			)
		trucks.append(
			{
				"truck": i,
				"stops": [stops[0], *group],
				"weight": weight,
				"pieces": sum(cint(d.pieces) for d in group),
				"percent": round(weight / limit * 100) if limit else None,
				"over": over,
			}
		)
	return {
		"trucks": trucks,
		"payload": limit,
		"payload_uom": doc.weight_uom if limit else None,
		"warnings": warnings,
	}


def _price(doc, truck: dict) -> dict:
	"""The customer price of one planned load from the rating service: {sell_rate, fsc_sell, total, sheet, reason}."""
	from vecto.services.rating import lane_end, rate_lane

	pickup, last = truck["stops"][0], truck["stops"][-1]
	empty = {"sell_rate": None, "fsc_sell": None, "total": None, "sheet": None, "reason": None}
	if not frappe.has_permission("Rate Sheet", "read"):
		return {**empty, "reason": _("You can't read rate sheets: the load is created without a price.")}
	try:
		rated = rate_lane(
			lane_end(location=pickup.location),
			lane_end(location=last.location),
			equipment_type=doc.equipment_type,
			mode="FTL",
			weight=truck["weight"],
			weight_uom=doc.weight_uom,
			shipper=doc.shipper,
			on_date=local_date(pickup),
			currency=doc.currency,
		)
	except frappe.PermissionError:
		frappe.clear_last_message()
		return {**empty, "reason": _("You can't read a facility on this lane: the load has no price.")}
	sell = rated["sell"]
	if not sell.get("matched"):
		return {**empty, "reason": sell.get("reason") or _("No rate matches this lane.")}
	sheet = sell.get("sheet") or {}
	return {
		"sell_rate": flt(sell["linehaul"], MONEY),
		"fsc_sell": flt(sell.get("fuel"), MONEY) if sell.get("fuel") is not None else None,
		"total": flt(sell["total"], MONEY),
		"sheet": sheet.get("rate_sheet_number"),
		"reason": None,
	}


def _load_doc(doc, truck: dict, price: dict):
	stops = truck["stops"]
	deliveries = stops[1:]
	pickup, last = stops[0], stops[-1]
	refs = [cstr(d.reference) for d in deliveries if d.reference]
	load = frappe.get_doc(
		{
			"doctype": "Load Order",
			"shipper": doc.shipper,
			"load_type": "FTL",
			"origin": pickup.location,
			"destination": last.location,
			"pickup_date": local_date(pickup),
			"delivery_date": local_date(last),
			"po_number": po_number(doc, refs),
			"equipment_type": doc.equipment_type,
			"commodity": doc.commodity,
			"weight": truck["weight"],
			"weight_uom": doc.weight_uom,
			"pieces": truck["pieces"],
			"currency": doc.currency,
			"sell_rate": price["sell_rate"],
			"fsc_sell": price["fsc_sell"],
			"shipment_order": doc.name,
			"stops": [
				{
					"sequence": i,
					"stop_type": s.stop_type,
					"location": s.location,
					"window_start": s.window_start,
					"window_end": s.window_end,
					"instructions": s.reference,
				}
				for i, s in enumerate(stops, start=1)
			],
		}
	)
	load.flags.vecto_shipment = True
	return load


PO_LENGTH = 140  # Load Order's PO Number is a Data field


def po_number(doc, refs: list) -> str | None:
	"""The load's PO Number: its deliveries' references, or the order's PO when they don't fit (each stop keeps its
	own reference in its instructions either way)."""
	joined = ", ".join(refs)
	if joined and len(joined) <= PO_LENGTH:
		return joined
	return doc.customer_po


def _token(*parts) -> str:
	return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:16]


def split(
	ref: str,
	*,
	mode: str,
	confirm: str | None = None,
	modified: str | None = None,
	dry_run: bool = True,
) -> dict:
	"""Split a Received order into loads, preview first: the dry run returns the plan and a `confirm` value; the commit
	needs it and creates exactly that plan, else PLAN_CHANGED. Codes: NOT_FOUND, NOT_PERMITTED, RECORD_CHANGED,
	NOT_RECEIVED, INVALID_MODE, NO_STOPS, NO_EQUIPMENT, NO_PAYLOAD, PLAN_CHANGED, VALIDATION."""
	result = _result(dry_run)
	result.update(plan=None, confirm=None)
	if mode not in MODES:
		return _refuse(result, "INVALID_MODE", _("Split per_delivery or fill_payload."), field="mode")
	doc = _open(ref, result, modified)
	if not doc:
		return result
	if not frappe.has_permission("Load Order", "create"):
		return _refuse(result, "NOT_PERMITTED", _("You can't create loads."))
	if category_of(doc.status) != "Received":
		return _refuse(
			result,
			"NOT_RECEIVED",
			_("{0} is {1}: only a Received order is split.").format(doc.shipment_number, doc.status),
		)
	stops = doc.get("stops") or []
	if not stops or not any(s.stop_type == "Delivery" for s in stops):
		return _refuse(result, "NO_STOPS", _("Add the pickup and at least one delivery first."))
	if not doc.equipment_type:
		return _refuse(
			result,
			"NO_EQUIPMENT",
			_("Pick the equipment: loads are planned and priced per equipment type."),
			field="equipment_type",
		)
	if mode == "fill_payload" and not payload(doc.equipment_type, doc.weight_uom):
		return _refuse(
			result,
			"NO_PAYLOAD",
			_("{0} has no Max Payload with a unit that converts to {1}.").format(
				doc.equipment_type, doc.weight_uom or _("the order's unit")
			),
			_(
				"Set Max Payload and Payload UOM on the Equipment Type in Desk, or split one truck per delivery."
			),
		)
	if mode == "fill_payload":
		unweighed = [cint(s.sequence) for s in stops[1:] if flt(s.weight) <= 0]
		if unweighed:
			return _refuse(
				result,
				"NO_WEIGHT",
				_("Stops {0} have no weight, so Fill Trucks can't tell how much they take.").format(
					", ".join(str(n) for n in unweighed)
				),
				_("Enter each delivery's weight, or split one truck per delivery."),
			)
	planned = plan(doc, mode)
	trucks = []
	for truck in planned["trucks"]:
		price = _price(doc, truck)
		trucks.append({**truck, "price": price})
	result["warnings"] = (
		list(planned["warnings"])
		+ [
			_("Truck {0} has no price: {1}").format(t["truck"], t["price"]["reason"])
			for t in trucks
			if t["price"]["reason"]
		]
		+ [
			_(
				"Truck {0}: its delivery references don't fit the load's PO Number, so it takes the order's PO; "
				"each stop keeps its own reference."
			).format(t["truck"])
			for t in trucks
			if len(", ".join(s.reference for s in t["stops"][1:] if s.reference)) > PO_LENGTH
		]
	)
	places = _places([s.location for s in stops])
	zones = location_zones([s.location for s in stops])
	shown = [
		{
			"truck": t["truck"],
			"stops": [
				{
					**_local_stop(s, places, zones),
					# The pickup loads this truck's deliveries, not the whole order.
					**({"weight": t["weight"], "pieces": t["pieces"]} if s.stop_type == "Pickup" else {}),
				}
				for s in t["stops"]
			],
			"weight": t["weight"],
			"pieces": t["pieces"],
			"percent": t["percent"],
			"over": t["over"],
			"sell_rate": t["price"]["sell_rate"],
			"fsc_sell": t["price"]["fsc_sell"],
			"total": t["price"]["total"],
			"sheet": t["price"]["sheet"],
			"price_reason": t["price"]["reason"],
		}
		for t in trucks
	]
	result["plan"] = {
		"mode": mode,
		"trucks": shown,
		"payload": planned["payload"],
		"payload_uom": planned["payload_uom"],
		"equipment_type": doc.equipment_type,
		"currency": doc.currency,
		"total_sell": flt(sum(flt(t["total"]) for t in shown), MONEY),
	}
	try:
		target = default_status("Planned")  # the site's own Planned status, as the commit sets it
	except ShipmentOrderError as e:
		return _refuse(result, "VALIDATION", cstr(e), _("Add an active Shipment Order Status in Planned."))
	# Everything the plan was worked out from that the screen shows: a changed payload is a changed plan.
	token = _token(
		cstr(doc.modified),
		mode,
		shown,
		planned["payload"],
		planned["payload_uom"],
		doc.equipment_type,
		target,
	)
	result["confirm"] = token
	if not dry_run and cstr(confirm) != token:
		return _refuse(
			result,
			"PLAN_CHANGED",
			_("The plan changed since the preview."),
			_("Preview the split again, then confirm with its confirm value."),
		)
	before_status = doc.status
	mark = realtime_mark()
	frappe.db.savepoint("vecto_shipment_split")
	try:
		made = []
		for t in trucks:
			load = _load_doc(doc, t, t["price"])
			if dry_run:  # validated, not inserted: a dry run doesn't use load numbers (ADR-0008)
				load.set("__islocal", 1)
				load.run_method("validate")
				continue
			load.insert()
			made.append(load)
			for stop in t["stops"][1:]:
				stop.load = load.name
		if not dry_run:
			doc.status = target
			doc.flags.vecto_category = "Planned"
			doc.flags.vecto_shipment = True
			counts = load_counts(doc.name)
			for k in COUNTERS:
				doc.set(k, counts[k])
			doc.save()
			doc.add_comment(
				"Info",
				# A count only: the numbers of loads a reader may not open stay out of the order's activity.
				_("Split into {0} loads.").format(len(made)),
			)
	except frappe.PermissionError:
		rollback_quietly("vecto_shipment_split", mark)
		frappe.clear_last_message()
		return _refuse(result, "NOT_PERMITTED", _("A load links a record you can't use."))
	except frappe.ValidationError as e:
		rollback_quietly("vecto_shipment_split", mark)
		frappe.clear_last_message()
		return _refuse(result, "VALIDATION", cstr(e) or _("The loads couldn't be created."))
	changes = [
		field_change(
			"Load Order",
			None if dry_run else made[i].name,
			"load_number",
			None,
			_("A new load for truck {0}").format(t["truck"]) if dry_run else made[i].load_number,
		)
		for i, t in enumerate(shown)
	]
	if dry_run:
		changes.append(field_change(DOCTYPE, doc.name, "status", before_status, target))
	else:
		changes.append(field_change(DOCTYPE, doc.name, "status", before_status, doc.status))
		result["loads"] = [
			{
				"name": m.name,
				"load_number": m.load_number,
				"url": f"/vecto/loads/{encode(m.load_number, safe='')}",
			}
			for m in made
		]
	result.update(ok=True, preview=preview(changes=changes), order=shape(doc))
	if dry_run:
		rollback_quietly("vecto_shipment_split", mark)
	return result


def cancel(ref: str, *, reason: str | None = None, modified: str | None = None, dry_run: bool = True) -> dict:
	"""Cancel an order that has no open loads (cancel its loads first). Codes: NOT_FOUND, NOT_PERMITTED,
	RECORD_CHANGED, NOT_OPEN, HAS_LOADS, VALIDATION."""
	result = _result(dry_run)
	doc = _open(ref, result, modified)
	if not doc:
		return result
	if category_of(doc.status) not in OPEN:
		return _refuse(
			result,
			"NOT_OPEN",
			_("{0} is {1}: it can't be cancelled.").format(doc.shipment_number, doc.status),
		)
	# The counters on the locked row are current; a split that committed while this waited set them. The loads
	# themselves are read from this transaction's snapshot, which can predate that split.
	if cint(doc.loads_count) or load_counts(doc.name)["loads_count"]:
		return _refuse(
			result,
			"HAS_LOADS",
			_("{0} has open loads.").format(doc.shipment_number),
			_("Cancel its loads first, then the order."),
		)
	before = doc.status
	doc.status = default_status("Cancelled")
	doc.flags.vecto_category = "Cancelled"
	doc.flags.vecto_shipment = True
	mark = realtime_mark()
	frappe.db.savepoint("vecto_shipment_cancel")
	try:
		doc.save()
		note = cstr(reason).strip()
		doc.add_comment("Info", _("Cancelled.") + (f" {note}" if note else ""))
	except frappe.ValidationError as e:
		rollback_quietly("vecto_shipment_cancel", mark)
		frappe.clear_last_message()
		return _refuse(result, "VALIDATION", cstr(e) or _("The order couldn't be cancelled."))
	result.update(
		ok=True,
		preview=preview(changes=[field_change(DOCTYPE, doc.name, "status", before, doc.status)]),
		order=shape(doc),
	)
	if dry_run:
		rollback_quietly("vecto_shipment_cancel", mark)
	return result
