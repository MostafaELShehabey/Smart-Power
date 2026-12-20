// Copyright (c) 2026, Smart Power and contributors
// For license information, please see license.txt

// The staff's monthly payroll (Eng. Mohamed, 20-12-2026): a line for each employee on his center.
frappe.ui.form.on("SP Staff Payroll", {
	setup(frm) {
		// the official accounts and the user's own cash and custody, as the server accepts
		frm.set_query("paid_from", () => ({
			query: "smart_power.sp_finance.queries.account_picker",
			filters: { company: frm.doc.company },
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

// the employee's monthly salary on his line when he is picked; a zero typed after it stays zero
frappe.ui.form.on("SP Staff Payroll Line", {
	async employee(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.employee) return;
		const salary = await frappe.xcall("smart_power.sp_finance.staff_payroll.monthly_salary", {
			employee: row.employee,
		});
		frappe.model.set_value(cdt, cdn, "basic_salary", salary);
	},
});
