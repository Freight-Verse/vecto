// Copyright (c) 2026, Freightverse and contributors
// For license information, please see license.txt

// Implements: Phase 1 — TMS Settings; Demo Data buttons (brief 0019)

frappe.ui.form.on("TMS Settings", {
	refresh(frm) {
		if (!frappe.user.has_role(["System Manager", "TMS Admin"])) return;
		const group = __("Demo Data");
		frm.add_custom_button(
			__("Load Demo Data"),
			() =>
				frappe.confirm(
					__(
						"Load a fictional US brokerage: customers, facilities, carriers and about 30 loads in USD. Clear Demo Data removes exactly these records later.",
					),
					() => run("vecto.api.demo.load"),
				),
			group,
		);
		frm.add_custom_button(
			__("Clear Demo Data"),
			() =>
				frappe.confirm(
					__("Remove every record Load Demo Data created? Records your own data links to are kept."),
					() => run("vecto.api.demo.clear"),
				),
			group,
		);
	},
});

function run(method) {
	frappe.call({ method, freeze: true, freeze_message: __("Working…") }).then(({ message: r }) => {
		if (!r.ok) {
			frappe.msgprint({ title: __("Demo Data"), indicator: "red", message: r.errors[0].message });
			return;
		}
		const lines = Object.entries(r.counts || r.deleted || {}).map(([doctype, n]) => `${n} ${__(doctype)}`);
		const kept = (r.kept || []).map((k) => `${__(k.doctype)} ${k.name}`);
		let message = lines.join("<br>") || __("Nothing to remove.");
		if (kept.length) message += `<br><br>${__("Kept, because other data links to them:")}<br>${kept.join("<br>")}`;
		frappe.msgprint({ title: __("Demo Data"), indicator: "green", message });
	});
}
