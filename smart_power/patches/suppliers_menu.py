"""The suppliers have their own menu, «ملف الموردين» (Eng. Mohamed, 26-12-2026): they leave the purchasing
group in the permissions matrix, so a role made there that opens them gets their menu. The new group is
added after migrate (seed_module_map)."""

import frappe

GROUP, MOVED = "Purchasing", "Supplier"


def execute():
	if not frappe.db.exists("SP Module Map", GROUP):
		return
	group = frappe.get_doc("SP Module Map", GROUP)
	kept = [row for row in group.doctypes if row.document_type != MOVED]
	if kept and len(kept) != len(group.doctypes):
		group.set("doctypes", kept)
		group.save(ignore_permissions=True)
