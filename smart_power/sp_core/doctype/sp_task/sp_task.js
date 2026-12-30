// Copyright (c) 2026, Smart Power and contributors
// For license information, please see license.txt

// A task the admin gave (Eng. Mohamed, 30-12-2026) is finished, ticked or sent back on the tasks'
// screens: its form is to read. The rules are on the server (smart_power.sp_core.staff_tasks).
frappe.ui.form.on("SP Task", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.task_type !== "Staff Task") return;
		frm.disable_form();
		const admin = ["SP Admin", "System Manager"].some((role) => frappe.user.has_role(role));
		const mine = frm.doc.assigned_to === frappe.session.user;
		if (mine) frm.add_custom_button(__("My Tasks"), () => frappe.set_route("sp-task-inbox"));
		if (admin) frm.add_custom_button(__("Staff Tasks"), () => frappe.set_route("sp-staff-tasks"));
	},
});
