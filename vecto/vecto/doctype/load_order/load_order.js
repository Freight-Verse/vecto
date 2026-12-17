// Copyright (c) 2026, Freightverse and contributors
// For license information, please see license.txt

// Implements: Phase 2 — Load Order

frappe.ui.form.on("Load Order", {
	refresh(frm) {
		frm.set_query("assigned_driver", () => ({
			filters: frm.doc.assigned_carrier ? { carrier: frm.doc.assigned_carrier } : {},
		}));
		frm.set_query("assigned_vehicle", () => ({
			filters: frm.doc.assigned_carrier ? { carrier: frm.doc.assigned_carrier } : {},
		}));

		if (!frm.is_new()) {
			frm.add_custom_button(__("Change Status"), () => change_status(frm), __("Actions"));
		}

		// The server checks the status category (ADR-0009).
		if (!frm.is_new()) {
			frm.add_custom_button(
				__("Tender Load"),
				() => {
					frappe.prompt(
						[
							{
								fieldname: "carrier",
								fieldtype: "Link",
								options: "Carrier",
								label: __("Carrier"),
								reqd: 1,
							},
							{
								fieldname: "offered_rate",
								fieldtype: "Currency",
								label: __("Offered Rate"),
							},
						],
						(values) => preview_and_tender(frm, values),
						__("Tender Load"),
						__("Preview")
					);
				},
				__("Actions")
			);
		}
	},

	assigned_carrier(frm) {
		if (!frm.doc.assigned_carrier) {
			frm.set_value("assigned_driver", null);
			frm.set_value("assigned_vehicle", null);
			frm.refresh_field("assigned_driver");
			frm.refresh_field("assigned_vehicle");
		}
	},
});

// Status changes go through vecto.api.load.transition: preview (dry run), confirm, then apply.
function change_status(frm) {
	if (frm.is_dirty()) {
		frappe.msgprint(__("Save the Load Order before changing its status."));
		return;
	}
	frappe.call({
		method: "vecto.api.load.allowed_transitions",
		type: "GET",
		args: { load: frm.doc.name },
		callback(r) {
			const options = r.message || [];
			if (!options.length) {
				frappe.msgprint(__("No status changes are allowed from {0}.", [frm.doc.status]));
				return;
			}
			const by_status = Object.fromEntries(options.map((o) => [o.status, o]));
			const dialog = new frappe.ui.Dialog({
				title: __("Change Status"),
				fields: [
					{
						fieldname: "to_status",
						fieldtype: "Select",
						label: __("New Status"),
						options: options.map((o) => o.status),
						reqd: 1,
					},
					{
						fieldname: "reason",
						fieldtype: "Small Text",
						label: __("Reason"),
						depends_on: (doc) => by_status[doc.to_status]?.requires_reason,
						mandatory_depends_on: (doc) => by_status[doc.to_status]?.requires_reason,
					},
				],
				primary_action_label: __("Preview"),
				primary_action(values) {
					dialog.hide();
					preview_and_apply(frm, values);
				},
			});
			dialog.show();
		},
	});
}

function preview_and_apply(frm, values) {
	const args = { load: frm.doc.name, to_status: values.to_status, reason: values.reason };
	const show_errors = (res) =>
		frappe.msgprint({
			title: __("Status not changed"),
			indicator: "red",
			message: (res.errors || []).map((e) => frappe.utils.escape_html(e.message)).join("<br>"),
		});
	frappe.call({
		method: "vecto.api.load.transition",
		args: { ...args, dry_run: 1 },
		callback(r) {
			const preview = r.message || {};
			if (!preview.ok) return show_errors(preview);
			frappe.confirm(
				__("Move {0} from {1} ({2}) to {3} ({4})?", [
					frm.doc.load_number || frm.doc.name,
					preview.from_status,
					preview.from_category,
					preview.to_status,
					preview.to_category,
				]),
				() =>
					frappe.call({
						method: "vecto.api.load.transition",
						args: { ...args, dry_run: 0, idempotency_key: frappe.utils.get_random(20) },
						freeze: true,
						callback(res) {
							if (!res.message?.ok) return show_errors(res.message || {});
							frappe.show_alert({ message: __("Status changed"), indicator: "green" });
							frm.reload_doc();
						},
					})
			);
		},
	});
}

// Tenders go through vecto.api.tender.create: preview (dry run), confirm, then apply.
function preview_and_tender(frm, values) {
	const args = {
		load: frm.doc.name,
		carrier: values.carrier,
		offered_rate: values.offered_rate,
	};
	const show_errors = (res) =>
		frappe.msgprint({
			title: __("Load not tendered"),
			indicator: "red",
			message: (res.errors || []).map((e) => frappe.utils.escape_html(e.message)).join("<br>"),
		});
	frappe.call({
		method: "vecto.api.tender.create",
		args: { ...args, dry_run: 1 },
		callback(r) {
			const preview = r.message || {};
			if (!preview.ok) return show_errors(preview);
			const change = (preview.preview?.changes || []).find((c) => c.field === "carrier");
			frappe.confirm(
				__("Tender {0} to {1}?", [
					frappe.utils.escape_html(frm.doc.load_number || frm.doc.name),
					frappe.utils.escape_html(change?.to || values.carrier),
				]),
				() =>
					frappe.call({
						method: "vecto.api.tender.create",
						args: { ...args, dry_run: 0, idempotency_key: frappe.utils.get_random(20) },
						freeze: true,
						callback(res) {
							if (!res.message?.ok) return show_errors(res.message || {});
							frappe.set_route("Form", "Tender", res.message.tender);
						},
					})
			);
		},
	});
}
