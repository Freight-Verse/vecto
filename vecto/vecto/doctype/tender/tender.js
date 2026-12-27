// Copyright (c) 2026, Freightverse and contributors
// For license information, please see license.txt

// Implements: Phase 2 — Tender

frappe.ui.form.on("Tender", {
	refresh(frm) {
		if (frm.doc.status !== "Pending" || frm.is_new()) {
			return;
		}
		frm.add_custom_button(__("Accept"), () => preview_and_answer(frm, "accept"), __("Actions"));
		frm.add_custom_button(
			__("Reject"),
			() =>
				frappe.prompt(
					[{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 }],
					(values) => preview_and_answer(frm, "reject", values.reason),
					__("Reject"),
					__("Preview")
				),
			__("Actions")
		);
	},
});

// Answers go through vecto.api.tender.respond: preview (dry run), confirm, then apply.
function preview_and_answer(frm, answer, reason) {
	if (frm.is_dirty()) {
		frappe.msgprint(__("Save the Tender before recording the answer."));
		return;
	}
	const args = { tender: frm.doc.name, answer, reason };
	// The offer this form shows (none yet: 0): a counter recorded before Confirm is refused, not accepted unseen.
	if (answer === "accept") args.expected_rate = frm.doc.offered_rate || 0;
	const show_errors = (res) =>
		frappe.msgprint({
			title: __("Answer not recorded"),
			indicator: "red",
			message: (res.errors || []).map((e) => frappe.utils.escape_html(e.message)).join("<br>"),
		});
	const number = frappe.utils.escape_html(frm.doc.tender_number || frm.doc.name);
	frappe.call({
		method: "vecto.api.tender.respond",
		args: { ...args, dry_run: 1 },
		callback(r) {
			if (!r.message?.ok) return show_errors(r.message || {});
			frappe.confirm(
				answer === "accept"
					? __("Accept {0}? Its carrier and rate go on the load.", [number])
					: __("Reject {0}?", [number]),
				() =>
					frappe.call({
						method: "vecto.api.tender.respond",
						args: { ...args, dry_run: 0, idempotency_key: frappe.utils.get_random(20) },
						freeze: true,
						callback(res) {
							if (!res.message?.ok) return show_errors(res.message || {});
							frm.reload_doc();
						},
					})
			);
		},
	});
}
