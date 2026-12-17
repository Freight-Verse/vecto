// Copyright (c) 2026, Freightverse and contributors
// For license information, please see license.txt

// Implements: Phase 1 — TMS Location

frappe.ui.form.on("TMS Location", {
	setup(frm) {
		// The same IANA list Frappe's System Settings uses.
		frm.set_df_property("time_zone", "options", frappe.all_timezones || []);
	},
});
