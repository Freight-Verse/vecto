# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

# Implements: Phase 1 — TMS Location; brief 0035 (Facilities)

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_system_timezone

from vecto.services import facility, time_zones
from vecto.services.numbering import new_id


class InvalidTimeZone(frappe.ValidationError):
	code = "INVALID_TIME_ZONE"


class TMSLocation(Document):
	def autoname(self):
		self.name = new_id()

	def validate(self):
		# Every facility has a time zone, so its appointment windows read in local time (brief 0018).
		self.time_zone = self.time_zone or get_system_timezone()
		if not time_zones.is_valid(self.time_zone):
			frappe.throw(
				_("{0} isn't a time zone. Use an IANA name, like America/Chicago.").format(self.time_zone),
				InvalidTimeZone,
			)
		facility.validate_location(self)  # hours rows and coordinates (brief 0035)
