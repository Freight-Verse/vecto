# Copyright (c) 2026, Freightverse and contributors
# For license information, please see license.txt

"""Brief 0027: existing sites get the US Compliance Region, off until a TMS Admin enters the FMCSA key. Carriers keep
their values; allowed to operate starts as Not Checked."""

from vecto.install import create_default_compliance_regions


def execute():
	create_default_compliance_regions()
