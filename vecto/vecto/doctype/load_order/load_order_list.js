// Copyright (c) 2026, Freightverse and contributors
// For license information, please see license.txt

// The list badge shows the Load Status in its configured colour, not Draft/Submitted.
frappe.listview_settings["Load Order"] = {
	add_fields: ["status", "docstatus"],
	has_indicator_for_draft: 1,

	onload() {
		frappe.db
			.get_list("Load Status", { fields: ["name", "color"], limit: 0 })
			.then((rows) => {
				this.status_colors = Object.fromEntries(rows.map((r) => [r.name, (r.color || "gray").toLowerCase()]));
				cur_list && cur_list.refresh();
			});
	},

	get_indicator(doc) {
		if (doc.docstatus === 2) return [__("Cancelled"), "red", "docstatus,=,2"];
		const colors = frappe.listview_settings["Load Order"].status_colors || {};
		return [__(doc.status), colors[doc.status] || "gray", "status,=," + doc.status];
	},
};
