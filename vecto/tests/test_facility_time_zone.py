# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Facility time zones (brief 0018 part b, #144): stop windows in local time, stored in system time."""

from datetime import datetime
from zoneinfo import ZoneInfo

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import get_datetime, get_system_timezone

from vecto.api import load as load_api
from vecto.services.load_edit import update_load
from vecto.tests.test_load_lifecycle import ensure, make_load

CHICAGO = "America/Chicago"


def stored(local: str, zone: str) -> datetime:
	"""What a local time in `zone` is in system time, computed independently of the service."""
	system = ZoneInfo(get_system_timezone())
	return get_datetime(local).replace(tzinfo=ZoneInfo(zone)).astimezone(system).replace(tzinfo=None)


class TestFacilityTimeZone(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.dock = ensure(
			"TMS Location",
			"_Test Chicago Dock",
			{"location_name": "_Test Chicago Dock", "location_type": "Warehouse", "time_zone": CHICAGO},
		).name

	def setUp(self):
		frappe.set_user("Administrator")
		self.load = make_load(po_number="_TTZ-1")
		stop = self.load.stops[0]
		self.stop = {"name": stop.name, "stop_type": "Pickup", "location": self.dock}

	def save_window(self, start, end):
		result = update_load(
			self.load.name,
			{"stops": [{**self.stop, "window_start": start, "window_end": end}]},
			dry_run=False,
		)
		self.assertTrue(result["ok"], result["errors"])

	def test_local_in_system_stored_and_local_out(self):
		self.save_window("2026-12-14 08:00:00", "2026-12-14 10:00:00")
		row = frappe.get_doc("Load Order", self.load.name).stops[0]
		self.assertEqual(get_datetime(row.window_start), stored("2026-12-14 08:00:00", CHICAGO))
		out = load_api.get(self.load.name)["stops"][0]
		self.assertEqual(
			(out["window_start"], out["window_end"]), ("2026-12-14 08:00:00", "2026-12-14 10:00:00")
		)
		self.assertEqual((out["time_zone"], out["time_zone_abbr"]), (CHICAGO, "CST"))

	def test_stop_without_a_window_still_has_an_abbreviation(self):
		out = load_api.get(self.load.name)["stops"][0]
		self.assertTrue(out["time_zone_abbr"])
		self.assertNotIn("/", out["time_zone_abbr"])

	def test_daylight_saving_abbreviation(self):
		self.save_window("2026-07-14 08:00:00", "2026-07-14 09:00:00")
		out = load_api.get(self.load.name)["stops"][0]
		self.assertEqual((out["window_start"], out["time_zone_abbr"]), ("2026-07-14 08:00:00", "CDT"))

	def test_preview_shows_local_times(self):
		result = update_load(
			self.load.name,
			{
				"stops": [
					{**self.stop, "window_start": "2026-12-14 08:00:00", "window_end": "2026-12-14 10:00:00"}
				]
			},
		)
		windows = {
			c["field"]: c["to"] for c in result["preview"]["changes"] if c["field"].startswith("window_")
		}
		self.assertEqual(windows["window_start"], "2026-12-14 08:00:00")

	def test_stop_events_label_in_local_time(self):
		self.save_window("2026-12-14 08:00:00", "2026-12-14 10:00:00")
		events = load_api.stop_events(start="2026-12-13", end="2026-12-15", query="_TTZ-1")["events"]
		event = next(e for e in events if e["load"] == self.load.name)
		self.assertEqual(get_datetime(event["start"]), stored("2026-12-14 08:00:00", CHICAGO))
		self.assertEqual((event["local_start"], event["time_zone_abbr"]), ("2026-12-14 08:00:00", "CST"))

	def test_location_time_zone_defaults_and_is_checked(self):
		plain = frappe.get_doc(
			{"doctype": "TMS Location", "location_name": "_Test TZ Plain", "location_type": "Warehouse"}
		).insert(ignore_permissions=True)
		self.assertEqual(plain.time_zone, get_system_timezone())
		plain.time_zone = "Mars/Olympus"
		self.assertRaises(frappe.ValidationError, plain.save)
