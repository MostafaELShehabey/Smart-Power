// Copyright (c) 2026, Smart Power and contributors
// For license information, please see license.txt

// The staff's monthly payroll (Eng. Mohamed, 20-12-2026): a line for each employee on his center.
frappe.ui.form.on("SP Staff Payroll", {
	setup(frm) {
		frm.set_query("paid_from", () => ({
			filters: { company: frm.doc.company, sp_account_kind: "Official", is_group: 0, disabled: 0 },
		}));
	},
	onload(frm) {
		if (frm.is_new() && !frm.doc.company) frm.set_value("company", frappe.defaults.get_user_default("Company"));
	},
	refresh(frm) {
		if (frm.doc.docstatus !== 0) return;
		frm.add_custom_button(__("Get the Employees"), async () => {
			const rows = await frappe.xcall("smart_power.sp_finance.staff_payroll.employees", { company: frm.doc.company });
			const there = new Set((frm.doc.lines || []).map((r) => r.employee));
			rows.filter((r) => !there.has(r.employee)).forEach((r) => frm.add_child("lines", r));
			frm.refresh_field("lines");
		});
	},
});
