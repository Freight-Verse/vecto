# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""A dry run saves inside a savepoint and rolls back; it must not tell open lists that a record changed. Rolling back
to a savepoint keeps what Frappe queued for after the commit, so each write drops it (`preview.rollback_quietly`)."""

import frappe
from frappe.tests.utils import FrappeTestCase

from vecto.services import charges, settings
from vecto.services.load_edit import update_load
from vecto.services.load_lifecycle import transition
from vecto.services.preview import realtime_mark, rollback_quietly
from vecto.tests.test_billing import charge_code, ensure_company
from vecto.tests.test_load_lifecycle import make_load, status_in


def queued() -> list:
	return list(getattr(frappe.local, "_realtime_log", None) or [])


class TestQuietPreview(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		from vecto.install import setup_billing

		setup_billing()
		frappe.db.set_single_value("TMS Settings", "default_company", ensure_company())
		# Its own code, so the site's charge codes (none on a fresh site) can't change the result.
		charge_code("_Test Quiet Flat", charge_type="Flat", billable_to="Both", needs_receipt=0, is_active=1)

	def assertQuiet(self, run):
		before = queued()
		result = run()
		self.assertTrue(result["ok"], result["errors"])
		self.assertTrue(result["dry_run"])
		self.assertEqual(queued(), before)  # nothing queued for after the commit

	def test_the_helper_drops_only_what_came_after_the_mark(self):
		load = make_load(po_number="_TQP-0")
		frappe.publish_realtime("vecto_test_kept", {"n": 1}, after_commit=True)
		kept = queued()
		mark = realtime_mark()
		frappe.db.savepoint("tqp")
		frappe.get_doc("Load Order", load.name).add_comment("Comment", "rolled back")
		frappe.publish_realtime("vecto_test_dropped", {"n": 2}, after_commit=True)
		rollback_quietly("tqp", mark)
		self.assertEqual(queued(), kept)

	def test_a_load_edit_preview_is_quiet(self):
		load = make_load(po_number="_TQP-1")
		self.assertQuiet(lambda: update_load(load.name, {"po_number": "_TQP-1b"}, dry_run=True))

	def test_a_status_change_preview_is_quiet(self):
		load = make_load(po_number="_TQP-2")
		self.assertQuiet(lambda: transition(load.name, status_in("Planning"), dry_run=True))

	def test_a_charge_preview_is_quiet(self):
		load = make_load(po_number="_TQP-3", sell_rate=1000, currency="USD")
		self.assertQuiet(lambda: charges.add(load.name, "_Test Quiet Flat", rate=40, billable_to="Customer"))

	def test_a_settings_preview_is_quiet(self):
		new = 45 if frappe.db.get_single_value("TMS Settings", "refresh_interval") != 45 else 50
		self.assertQuiet(lambda: settings.update({"refresh_interval": new}))
