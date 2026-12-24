# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Demo data (brief 0019): load a fictional US brokerage, and clear exactly what was loaded.

Every created record is logged in Vecto Demo Record. Loads, tenders and dispatch go through the app's own services,
so the demo never shows a state the app itself couldn't reach. Dates are relative to `today`.
"""

from datetime import date, timedelta

import frappe
from frappe import _
from frappe.utils import add_to_date, flt, get_datetime, getdate, now_datetime, nowdate

from vecto.services import billing, dispatch, tendering
from vecto.services.load_edit import (
	assign_dispatch,
	create_load,
	mark_pod_received,
	record_stop_time,
	update_load,
)
from vecto.services.load_lifecycle import move_to_category
from vecto.services.numbering import new_id
from vecto.services.preview import realtime_mark, rollback_quietly
from vecto.services.time_zones import location_zones, to_local

ADMIN_ROLES = ("System Manager", "TMS Admin")
CURRENCY = "USD"
# A fictional US company for the demo invoices (brief 0020); Clear keeps it (ERPNext companies hold ledgers).
DEMO_COMPANY = "Vecto Demo Freight LLC"

# Fictional data. Phone numbers are in the reserved 555-0100 to 0199 range; no MC/DOT numbers, so none can match a real carrier.
# Name, city, state, code, credit limit (0 = none), payment terms: limits chosen so the Customers list shows every
# credit status (brief 0021).
CUSTOMERS = [
	("Northwind Grocers", "Chicago", "IL", "NWG", 25000, "Net 30"),
	("Lakeshore Paper Co", "Columbus", "OH", "LKP", 9500, "Net 45"),
	("Redrock Building Supply", "Phoenix", "AZ", "RBS", 9000, "Net 30"),
	("Bluewater Beverages", "Atlanta", "GA", "BLU", 30000, "Net 30"),
	("Summit Home Goods", "Denver", "CO", "SHG", 13000, "Net 45"),
	("Prairie Pet Foods", "Dallas", "TX", "PPF", 0, "Due on Receipt"),
]
PAYMENT_TERMS = {"Net 30": 30, "Net 45": 45, "Due on Receipt": 0}
FACILITIES = [  # name, type, city, state, ZIP, time zone, latitude, longitude
	("Northwind DC Chicago", "Warehouse", "Chicago", "IL", "60608", "America/Chicago", 41.8456, -87.6588),
	("Joliet Crossdock", "Terminal", "Joliet", "IL", "60436", "America/Chicago", 41.4981, -88.1426),
	(
		"Dallas Distribution Center",
		"Warehouse",
		"Dallas",
		"TX",
		"75212",
		"America/Chicago",
		32.7871,
		-96.8826,
	),
	("Atlanta Bottling Plant", "Customer", "Atlanta", "GA", "30318", "America/New_York", 33.7867, -84.4363),
	("Port Newark Terminal", "Port", "Newark", "NJ", "07114", "America/New_York", 40.6895, -74.1501),
	("Columbus Paper Mill", "Customer", "Columbus", "OH", "43207", "America/New_York", 39.8952, -82.9690),
	("Denver Retail DC", "Warehouse", "Denver", "CO", "80216", "America/Denver", 39.7845, -104.9566),
	("Phoenix Yard", "Terminal", "Phoenix", "AZ", "85043", "America/Phoenix", 33.4258, -112.1824),
	(
		"Los Angeles Cold Storage",
		"Warehouse",
		"Los Angeles",
		"CA",
		"90058",
		"America/Los_Angeles",
		34.0006,
		-118.2287,
	),
	("Ontario Fulfillment", "Warehouse", "Ontario", "CA", "91761", "America/Los_Angeles", 34.0409, -117.5786),
]
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
DOCK_NOTES = "Check in at the guard shack with the load number. No overnight parking. Safety vest required."
EQUIPMENT = ["Dry Van", "Reefer", "Flatbed"]
COMMODITIES = ["Packaged Foods", "Paper Products", "Building Materials", "Beverages", "Frozen Foods"]
CARRIERS = [
	("Heartland Express Lines", "Active", ["Dry Van", "Reefer"]),
	("Great Plains Trucking", "Active", ["Flatbed", "Dry Van"]),
	("Coastline Carriers", "Active", ["Reefer", "Dry Van"]),
	("Mesa Freight", "Inactive", ["Dry Van"]),
	("Shortcut Logistics", "Do Not Use", ["Dry Van"]),
]
# Compliance per carrier (brief 0022), so every state shows: days until the cargo insurance expires (None: the carrier
# has no compliance entered). Heartland and Great Plains are compliant, Coastline's cargo insurance is expiring (Warning),
# Mesa is Inactive (review) and Shortcut is Do Not Use (blocked).
CARRIER_CARGO_DAYS = [300, 240, 20, 180, None]
# Registry checks (brief 0027), so the FMCSA panel has history without a key: Heartland passes, Shortcut is out of
# service. Out of service is Blocked (DECISION_LOG 2026-12-19), so it goes on the carrier that is never tendered.
# USDOT numbers from 99000101 are outside the range FMCSA has issued.
CARRIER_CHECKS = {0: "pass", 4: "out_of_service"}
CARRIER_HOMES = [("Omaha", "NE"), ("Wichita", "KS"), ("Savannah", "GA"), ("Tucson", "AZ"), ("Reno", "NV")]
DRIVERS = [("Maria Lopez", 0, "Dry Van"), ("James Carter", 1, "Flatbed"), ("Aisha Brown", 2, "Reefer")]

# Where a load ends up, by pickup day relative to today: older loads are further along.
STAGES = [
	(-14, "Closed"),
	(-10, "Billing"),
	(-6, "Delivered"),
	(-2, "In Transit"),
	(0, "Dispatched"),
	(2, "Covered"),
	(5, "Tendering"),
	(8, "Planning"),
	(12, "Draft"),
]
# Loads that stop short of their stage, so Home's Needs Attention shows every rule (brief 0025): one covered but never
# dispatched, one picking up today without a carrier, and one covered by Mesa Freight, whose compliance needs review.
BEHIND = {12: "Covered", 14: "Planning"}
IN_REVIEW = 17
PATH = ["Dispatched", "In Transit", "Delivered", "Billing", "Closed"]
DAILY = 30  # one load a day, two weeks back to two weeks ahead
# Today's Dispatch Board (brief 0036): more pickups today, one an hour, in every state it shows: (hour, stage, origin
# facility index). The first two need a carrier, so the truck posts below have loads to match.
TODAY_BOARD = [
	(6, "Planning", 4),
	(7, "Dispatched", 0),
	(9, "Planning", 0),
	(11, "Tendering", 2),
	(13, "Covered", 5),
	(15, "Dispatched", 7),
]
LOADS = DAILY + len(TODAY_BOARD)
# Truck posts, entered as a carrier called them in: (carrier index, facility index for the empty city, hours from
# 05:00 today until free, equipment). One fits a load's origin city, one is near (same state), one is Blocked.
POSTS = [(0, 4, 0, "Dry Van"), (1, 1, 2, "Flatbed"), (2, 3, 1, "Reefer"), (4, 4, 0, "Dry Van")]
# The company's own fleet: drivers with no carrier, their trucks, and a planned trip for the first open load.
OWN_DRIVERS = [("Diego Ramirez", "Dry Van"), ("Hannah Kim", "Reefer")]


class DemoError(frappe.ValidationError):
	pass


def load_demo(*, today: date | str | None = None) -> dict:
	"""Load the demo set. Refuses with SETUP_INCOMPLETE before the setup wizard has run (the demo company needs the
	records it creates) and with DEMO_EXISTS when a set is loaded. Returns {ok, batch, counts, errors}."""
	frappe.only_for(ADMIN_ROLES)
	# ERPNext needs this Warehouse Type to create a company; the wizard adds it. Test sites have it without the wizard.
	if not frappe.is_setup_complete() and not frappe.db.exists("Warehouse Type", "Transit"):
		return _fail("SETUP_INCOMPLETE", _("Finish the setup wizard first: open /app and sign in."))
	if frappe.db.count("Vecto Demo Record"):
		return _fail("DEMO_EXISTS", _("Demo data is already loaded. Clear it first."))
	today = getdate(today) if today else getdate()
	run = _Run()
	try:
		# ERPNext's company setup commits part of its work, so it runs before the savepoint the rest relies on.
		run.company()
	except Exception as e:
		frappe.clear_last_message()
		return _fail("DEMO_FAILED", _("The demo company couldn't be set up. {0}").format(e))
	mark = realtime_mark()
	frappe.db.savepoint("vecto_demo")
	try:
		run.masters()
		run.loads(today)
	except Exception as e:
		rollback_quietly("vecto_demo", mark)
		frappe.clear_last_message()
		return _fail("DEMO_FAILED", _("Demo data couldn't be loaded; nothing was kept. {0}").format(e))
	return {"ok": True, "batch": run.batch, "counts": run.counts, "errors": []}


def clear_demo() -> dict:
	"""Delete the logged demo records, newest first. A record that other data still links to is kept and reported.
	Returns {ok, deleted: {doctype: n}, kept: [{doctype, name, reason}]}."""
	frappe.only_for(ADMIN_ROLES)
	deleted, kept = {}, []
	pending = frappe.get_all(
		"Vecto Demo Record",
		fields=["name", "reference_doctype", "reference_name"],
		order_by="creation desc",
	)
	# Newest first, in passes: a record another demo record still links to (an ERPNext Customer linked from its
	# Shipper) goes in a later pass. What is still refused when a pass deletes nothing is kept and reported.
	while pending:
		refused = []
		for row in pending:
			reason = _delete_logged(row)
			if reason == "DELETED":
				deleted[row.reference_doctype] = deleted.get(row.reference_doctype, 0) + 1
			elif reason:
				refused.append((row, reason))
		if len(refused) == len(pending):
			kept += [
				{"doctype": r.reference_doctype, "name": r.reference_name, "reason": why}
				for r, why in refused
			]
			break
		pending = [r for r, _why in refused]
	if frappe.db.exists("Company", DEMO_COMPANY):
		kept.append({"doctype": "Company", "name": DEMO_COMPANY, "reason": "COMPANY"})
	return {"ok": True, "deleted": deleted, "kept": kept}


def _delete_logged(row) -> str | None:
	"""Delete one logged record and its log row. Returns DELETED, None (already gone), LINKED or NO_PERMISSION."""
	mark = realtime_mark()
	frappe.db.savepoint("vecto_demo_clear")
	# The log row links to the record (Dynamic Link), so it goes first; a refused delete restores both.
	frappe.delete_doc("Vecto Demo Record", row.name)
	if not frappe.db.exists(row.reference_doctype, row.reference_name):
		return None
	if row.reference_doctype == "Compliance Snapshot":
		# Snapshots refuse deletion (insert-only audit); demo ones are made up and go with their demo carrier.
		frappe.db.delete("Compliance Snapshot", {"name": row.reference_name})
		return "DELETED"
	try:
		frappe.delete_doc(row.reference_doctype, row.reference_name)
	except (frappe.LinkExistsError, frappe.PermissionError) as e:
		rollback_quietly("vecto_demo_clear", mark)
		frappe.clear_last_message()
		return "LINKED" if isinstance(e, frappe.LinkExistsError) else "NO_PERMISSION"
	return "DELETED"


def _fail(code: str, message: str) -> dict:
	return {
		"ok": False,
		"batch": None,
		"counts": {},
		"errors": [{"code": code, "message": message, "hint": None}],
	}


class _Run:
	def __init__(self):
		self.batch = new_id()
		self.counts: dict = {}
		self.customers, self.facilities, self.carriers, self.crews = [], [], [], {}
		self.equipment, self.commodities = {}, []

	def log(self, doctype: str, name: str) -> str:
		frappe.get_doc(
			{
				"doctype": "Vecto Demo Record",
				"reference_doctype": doctype,
				"reference_name": name,
				"batch": self.batch,
			}
		).insert()
		self.counts[doctype] = self.counts.get(doctype, 0) + 1
		return name

	def insert(self, values: dict) -> str:
		doc = frappe.get_doc(values).insert()
		return self.log(doc.doctype, doc.name)

	def reuse_or_insert(self, doctype: str, name: str, values: dict) -> str:
		"""Masters named by their title (Equipment Type, Commodity): reuse an existing one, never log it."""
		return name if frappe.db.exists(doctype, name) else self.insert({"doctype": doctype, **values})

	# --- masters ------------------------------------------------------------------------------------------
	def payment_terms(self) -> set:
		"""ERPNext Payment Terms Templates for the demo customers, when the user may create them. They are shared
		finance configuration, like the demo company, so they are not logged: clearing the demo keeps them, and a
		customer that real data still uses doesn't hold them back."""
		made = set()
		for name, days in PAYMENT_TERMS.items():
			if not frappe.db.exists("Payment Terms Template", name):
				if not (
					frappe.has_permission("Payment Term", "create")
					and frappe.has_permission("Payment Terms Template", "create")
				):
					continue
				due = {"due_date_based_on": "Day(s) after invoice date", "credit_days": days}
				if not frappe.db.exists("Payment Term", name):
					frappe.get_doc(
						{"doctype": "Payment Term", "payment_term_name": name, "invoice_portion": 100, **due}
					).insert()
				frappe.get_doc(
					{
						"doctype": "Payment Terms Template",
						"template_name": name,
						"terms": [{"payment_term": name, "invoice_portion": 100, **due}],
					}
				).insert()
			made.add(name)
		return made

	def company(self):
		"""The demo company in USD, when the user may create it; TMS Settings uses it when it names none. Invoices
		are made only when the company bills in USD and the user may create them."""
		if not frappe.db.exists("Company", DEMO_COMPANY) and frappe.has_permission("Company", "create"):
			frappe.get_doc(
				{
					"doctype": "Company",
					"company_name": DEMO_COMPANY,
					"abbr": "VDF",
					"default_currency": CURRENCY,
					"country": "United States",
					"create_chart_of_accounts_based_on": "Standard Template",
					"chart_of_accounts": "Standard",
				}
			).insert()
		if frappe.db.exists("Company", DEMO_COMPANY):
			from vecto.install import setup_billing

			setup_billing()  # line Items, when install ran before ERPNext's setup made UOMs
			billing.complete_company_defaults(DEMO_COMPANY)
			if not frappe.db.get_single_value("TMS Settings", "default_company"):
				frappe.db.set_single_value("TMS Settings", "default_company", DEMO_COMPANY)
				frappe.clear_document_cache("TMS Settings", "TMS Settings")
		company = frappe.db.get_single_value("TMS Settings", "default_company")
		self.can_bill = bool(
			company
			and frappe.db.get_value("Company", company, "default_currency") == CURRENCY
			and frappe.has_permission("Sales Invoice", "create")
			and frappe.has_permission("Purchase Invoice", "create")
			and not billing._setup_errors()
		)

	def masters(self):
		for name in EQUIPMENT:
			self.equipment[name] = self.reuse_or_insert(
				"Equipment Type", name, {"equipment_name": name, "is_active": 1}
			)
		self.commodities = [
			self.reuse_or_insert("Commodity", name, {"commodity_name": name}) for name in COMMODITIES
		]
		terms = self.payment_terms()
		for i, (name, city, state, code, limit, term) in enumerate(CUSTOMERS):
			self.customers.append(
				self.insert(
					{
						"doctype": "Shipper",
						"shipper_name": name,
						"customer_code": code,
						"phone": f"+1 312 555 01{i:02d}",
						"email": f"shipping@{name.lower().replace(' ', '')}.example.com",
						"billing_city": city,
						"billing_state": state,
						"credit_limit": limit,
						"payment_terms": term if term in terms else None,
					}
				)
			)
		for i, (name, kind, city, state, zip_code, zone, lat, lng) in enumerate(FACILITIES):
			hours = [
				{
					"day": day,
					"receiving_from": "06:00:00",
					"receiving_to": "16:00:00" if day == "Friday" else "18:00:00",
					"shipping_from": "06:00:00",
					"shipping_to": "18:00:00" if day == "Friday" else "20:00:00",
				}
				for day in WEEKDAYS
			]
			if i % 3 == 0:  # some docks also take a Saturday morning
				hours.append({"day": "Saturday", "receiving_from": "08:00:00", "receiving_to": "12:00:00"})
			self.facilities.append(
				self.insert(
					{
						"doctype": "TMS Location",
						"location_name": name,
						"location_type": kind,
						"city": city,
						"state": state,
						"zip_code": zip_code,
						"time_zone": zone,
						"latitude": lat,
						"longitude": lng,
						"delivery_appointments": "Required",
						"pickup_appointments": "Required" if i % 2 else "First Come, First Served",
						"booking_method": f"Email dock@{name.lower().replace(' ', '')}.example.com",
						"booking_notice_hours": 24,
						"free_time_minutes": 120,
						"late_after_minutes": 30,
						"dock_notes": DOCK_NOTES,
						"hours": hours,
						"contacts": [
							{
								"contact_name": "Dock Office",
								"role": "Receiving",
								"phone": f"+1 312 555 01{10 + i:02d}",
							}
						],
					}
				)
			)
		for i, (name, status, equipment) in enumerate(CARRIERS):
			self.carriers.append(
				self.insert(
					{
						"doctype": "Carrier",
						"carrier_name": name,
						"status": status,
						"phone": f"+1 312 555 01{30 + i:02d}",
						"dot_number": str(99000101 + i),
						"mc_number": f"MC-{9900101 + i}",
						"city": CARRIER_HOMES[i][0],
						"state": CARRIER_HOMES[i][1],
						"contact_name": f"{name.split()[0]} Dispatch",
						"email": f"dispatch@{name.lower().replace(' ', '')}.example.com",
						"equipment_types": [
							{"equipment_type": self.equipment[e], "units": 4 + 3 * i} for e in equipment
						],
					}
				)
			)
			self.compliance(self.carriers[-1], name, CARRIER_CARGO_DAYS[i])
			if i in CARRIER_CHECKS:
				self.registry_checks(self.carriers[-1], name, CARRIER_CHECKS[i])
		for i, (name, carrier_index, kind) in enumerate(DRIVERS):
			carrier = self.carriers[carrier_index]
			driver = self.insert(
				{
					"doctype": "TMS Driver",
					"driver_name": name,
					"status": "Active",
					"carrier": carrier,
					"phone": f"+1 312 555 01{40 + i:02d}",
					"cdl_class": "A",
				}
			)
			vehicle = self.insert(
				{
					"doctype": "TMS Vehicle",
					"plate_number": f"DMO-{4100 + i}",
					"status": "Active",
					"carrier": carrier,
					"vehicle_type": kind,
				}
			)
			self.crews[carrier] = (driver, vehicle)

	def compliance(self, carrier: str, title: str, cargo_days: int | None):
		"""Manual compliance and documents on file. The files are short text placeholders attached to the carrier, so
		they go when the carrier is cleared."""
		if cargo_days is None:
			return
		today = getdate(nowdate())
		doc = frappe.get_doc("Carrier", carrier)
		doc.update(
			{
				"authority_status": "Active",
				"safety_rating": "Satisfactory",
				"auto_liability_amount": 1000000,
				"auto_liability_expiry": today + timedelta(days=cargo_days + 120),
				"cargo_insurance_amount": 100000,
				"cargo_insurance_expiry": today + timedelta(days=cargo_days),
			}
		)
		for t in frappe.get_all(
			"Carrier Document Type", filters={"is_active": 1}, fields=["name", "is_required", "has_expiry"]
		):
			if not (t.is_required or t.has_expiry):
				continue
			file = frappe.get_doc(
				{
					"doctype": "File",
					"file_name": f"{title} {t.name}.txt",
					"content": f"Demo placeholder: {t.name} for {title}. Fictional data.".encode(),
					"is_private": 1,
					"attached_to_doctype": "Carrier",
					"attached_to_name": carrier,
				}
			).insert()
			doc.append(
				"documents",
				{
					"document_type": t.name,
					"file": file.file_url,
					"expiry_date": today + timedelta(days=cargo_days) if t.has_expiry else None,
				},
			)
		doc.save()

	def registry_checks(self, carrier: str, title: str, outcome: str):
		"""Two past registry checks, as the check service would record them, without calling FMCSA."""
		from vecto.services import compliance_check

		if not frappe.db.exists("Compliance Region", "US"):
			return
		now = now_datetime()
		passed = {
			"authority_status": "Active",
			"safety_rating": "Satisfactory",
			"allowed": True,
			"oos": False,
		}
		latest = (
			passed
			if outcome == "pass"
			else {
				"authority_status": "Inactive",
				"safety_rating": "Satisfactory",
				"allowed": False,
				"oos": True,
			}
		)
		for days, values in ((-30, passed), (0, latest)):
			name = compliance_check.record_check(
				carrier,
				"US",
				legal_name=f"{title} LLC",
				checked_at=add_to_date(now, days=days, hours=-2),
				**values,
			)
			self.log("Compliance Snapshot", name)

	# --- loads ----------------------------------------------------------------------------------------------
	def loads(self, today: date):
		self.today = today
		load_types = [
			t for t in (frappe.get_meta("Load Order").get_field("load_type").options or "").split("\n") if t
		]
		active = [
			c for c, (_n, status, _e) in zip(self.carriers, CARRIERS, strict=True) if status == "Active"
		]
		on_trip = []
		for i in range(DAILY):
			offset = -14 + i  # one load per day, two weeks back to two weeks ahead
			stage = next(s for day, s in reversed(STAGES) if offset >= day)
			stage = "Cancelled" if i in (9, 23) else stage
			stage = BEHIND.get(i, stage)
			carrier = active[i % len(active)]
			if i == IN_REVIEW:
				carrier = next(
					c for c, (_n, s, _e) in zip(self.carriers, CARRIERS, strict=True) if s == "Inactive"
				)
			sell = flt(1200 + (i * 137) % 2400, 0)
			pickup = today + timedelta(days=offset)
			name = self.load(i, pickup, sell, load_types)
			self.advance(name, i, stage, carrier, sell, active)
			if stage in ("In Transit", "Dispatched"):
				on_trip.append((name, carrier))
		self.trips(on_trip, today)
		self.today_board(today, load_types, active)

	def today_board(self, today: date, load_types: list, active: list):
		"""Today's Dispatch Board (brief 0036): pickups by the hour in every state, truck posts and the own fleet."""
		open_loads = []
		for n, (hour, stage, origin) in enumerate(TODAY_BOARD):
			i = DAILY + n
			sell = flt(1500 + (i * 211) % 2200, 0)
			name = self.load(i, today, sell, load_types, hour=hour, origin=origin)
			self.advance(name, i, stage, active[n % len(active)], sell, active)
			if stage == "Planning":
				open_loads.append(name)
		start = get_datetime(f"{today} 05:00:00")
		for carrier_index, place, hours, equipment in POSTS:
			facility = frappe.db.get_value(
				"TMS Location", self.facilities[place], ["city", "state"], as_dict=True
			)
			created = dispatch.create_capacity(
				{
					"carrier": self.carriers[carrier_index],
					"equipment_type": self.equipment[equipment] if equipment else None,
					"empty_city": facility.city,
					"empty_state": facility.state,
					"free_from": str(add_to_date(start, hours=hours)),
					"notes": "Called in by dispatch",
				},
				dry_run=False,
			)
			_check(created)
			self.log("Carrier Capacity", created["capacity"])
		for n, (driver_name, kind) in enumerate(OWN_DRIVERS):
			driver = self.insert(
				{
					"doctype": "TMS Driver",
					"driver_name": driver_name,
					"status": "Active",
					"phone": f"+1 312 555 02{10 + n:02d}",
					"cdl_class": "A",
				}
			)
			vehicle = self.insert(
				{
					"doctype": "TMS Vehicle",
					"plate_number": f"VEC-{210 + n}",
					"status": "Active",
					"vehicle_type": kind,
				}
			)
			if n == 0 and open_loads:
				planned = dispatch.plan_trip(open_loads[-1], driver, vehicle, dry_run=False)
				_check(planned)
				self.log("Trip", planned["trip"])

	def load(
		self, i: int, pickup: date, sell: float, load_types: list, hour: int = 8, origin: int | None = None
	) -> str:
		origin = self.facilities[(i if origin is None else origin) % len(self.facilities)]
		destination = self.facilities[(i * 3 + 4) % len(self.facilities)]
		if destination == origin:
			destination = self.facilities[(i + 1) % len(self.facilities)]
		days = 1 + i % 2
		created = create_load(
			{
				"shipper": self.customers[i % len(self.customers)],
				"load_type": load_types[0] if i % 5 else (load_types[-1] if load_types else None),
				"origin": origin,
				"destination": destination,
				"pickup_date": str(pickup),
				"delivery_date": str(pickup + timedelta(days=days)),
				"commodity": self.commodities[i % len(self.commodities)],
				"weight": 18000 + (i * 1733) % 24000,
				"po_number": f"PO-{20400 + i}",
				"sell_rate": sell,
				"currency": CURRENCY,
			},
			dry_run=False,
		)
		_check(created)
		name = self.log("Load Order", created["load"])
		doc = frappe.get_doc("Load Order", name)
		pickup_stop, delivery_stop = sorted(doc.stops, key=lambda s: s.sequence)
		confirmed, requested = _appointment("Confirmed"), _appointment("Requested")
		future = pickup > self.today
		stops = [
			{
				"name": pickup_stop.name,
				"stop_type": pickup_stop.stop_type,
				"location": pickup_stop.location,
				"window_start": f"{pickup} {hour:02d}:00:00",
				"window_end": f"{pickup} {hour + 2:02d}:00:00",
				"contact_name": "Shipping Desk",
				"appointment_status": requested if future and i % 2 else confirmed,
			},
			{
				"name": delivery_stop.name,
				"stop_type": delivery_stop.stop_type,
				"location": delivery_stop.location,
				"window_start": f"{pickup + timedelta(days=days)} 13:00:00",
				"window_end": f"{pickup + timedelta(days=days)} 16:00:00",
				"contact_name": "Receiving",
				"appointment_status": requested if future else confirmed,
			},
		]
		equipment = EQUIPMENT[i % len(EQUIPMENT)]
		_check(
			update_load(name, {"stops": stops, "equipment_type": self.equipment[equipment]}, dry_run=False)
		)
		# A few charges, set the way Desk does before billing; skipped on a site that removed the Detention code.
		if i % 7 == 3 and frappe.db.exists("Accessorial", "Detention"):
			doc = frappe.get_doc("Load Order", name)
			doc.append(
				"accessorials",
				{
					"accessorial": "Detention",
					"description": "2 hours at receiver",
					"quantity": 2,
					"rate": 75,
					"billable_to": "Customer",
				},
			)
			doc.save()
		return name

	def advance(self, name: str, i: int, stage: str, carrier: str, sell: float, active: list):
		if stage == "Draft":
			return
		if stage == "Cancelled":
			_check(move_to_category(name, "Planning"))
			_check(move_to_category(name, "Cancelled", reason="Customer cancelled the order"))
			return
		if stage == "Planning":
			_check(move_to_category(name, "Planning"))
			return
		offer = flt(sell * 0.82, 0)
		if i % 4 == 1 and carrier in active:  # an earlier offer the carrier turned down
			other = active[(active.index(carrier) + 1) % len(active)]
			rejected = self.tender(name, other, flt(offer * 0.95, 0))
			_check(tendering.respond(rejected, "reject", "No truck available", dry_run=False))
		tender = self.tender(name, carrier, offer)
		if stage == "Tendering":
			return
		_check(tendering.respond(tender, "accept", dry_run=False))
		if stage == "Covered":
			return
		driver, vehicle = self.crews[carrier]
		_check(
			assign_dispatch(
				name, driver=driver, vehicle=vehicle, trailer_number=f"TR-{5200 + i}", dry_run=False
			)
		)
		for category in PATH[: PATH.index(stage) + 1]:
			if category == "Billing" and self.can_bill:
				self.bill(name, i)  # the customer invoice moves the load to Billing
			else:
				_check(move_to_category(name, category))
			if category in ("In Transit", "Delivered"):
				self.stop_times(name, i, "Pickup" if category == "In Transit" else "Delivery")
			if category == "Delivered" and i % 3:  # some delivered loads still wait for their POD
				_check(mark_pod_received(name, dry_run=False))

	def stop_times(self, name: str, i: int, stop_type: str):
		"""Arrival and departure at the stop, from its window, so facilities show wait times (brief 0035)."""
		doc = frappe.get_doc("Load Order", name)
		stop = next((s for s in doc.stops if s.stop_type == stop_type and s.window_start), None)
		if not stop:
			return
		zone = location_zones([stop.location])[stop.location]
		arrival = add_to_date(to_local(stop.window_start, zone), minutes=(i * 17) % 50 - 10)
		departure = add_to_date(arrival, minutes=45 + (i * 37) % 150)
		if departure > to_local(now_datetime(), zone):
			return
		_check(
			record_stop_time(
				name, stop=stop.name, actual=str(arrival), departure=str(departure), dry_run=False
			)
		)

	def bill(self, name: str, i: int):
		if not frappe.db.get_value("Load Order", name, "pod_received"):
			_check(mark_pod_received(name, dry_run=False))  # a customer invoice needs the POD (brief 0040)
		sales = _check(billing.sales_invoice(name, dry_run=False))
		purchase = _check(
			billing.purchase_invoice(name, bill_no=f"CB-{7100 + i}", bill_date=None, dry_run=False)
		)
		for result in (sales, purchase):
			if result.get("party_created"):
				self.log(result["party_created"]["doctype"], result["party_created"]["name"])
		self.log("Sales Invoice", sales["invoice"])
		self.log("Purchase Invoice", purchase["invoice"])

	def tender(self, load: str, carrier: str, offer: float) -> str:
		created = tendering.create_tender(
			load,
			carrier,
			offer,
			expiry_hours=24,
			dry_run=False,
			override_reason="Approved by phone",  # kept only for a carrier in review (Mesa Freight)
		)
		_check(created)
		return self.log("Tender", created["tender"])

	def trips(self, loads: list, today: date):
		by_carrier: dict = {}
		for name, carrier in loads:
			by_carrier.setdefault(carrier, []).append(name)
		for carrier, names in list(by_carrier.items())[:2]:
			driver, vehicle = self.crews[carrier]
			self.insert(
				{
					"doctype": "Trip",
					"status": "In Progress",
					"trip_date": str(today),
					"driver": driver,
					"vehicle": vehicle,
					"loads": [{"sequence": n, "load_order": load} for n, load in enumerate(names, start=1)],
				}
			)


def _appointment(category: str) -> str | None:
	"""The configured Appointment Status for a category (names are configurable, ADR-0006)."""
	rows = frappe.get_all(
		"Appointment Status",
		filters={"category": category, "is_active": 1},
		order_by="is_default_for_category desc, sequence asc",
		pluck="name",
		limit=1,
	)
	return rows[0] if rows else None


def _check(result: dict) -> dict:
	if not result.get("ok"):
		first = (result.get("errors") or [{}])[0]
		raise DemoError(f"{first.get('code')}: {first.get('message')}")
	return result
