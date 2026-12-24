"""The calculation tools have their own menu, «أدوات التصميم والتسعير» (Eng. Mohamed, 24-12-2026): their
document types leave the quotes' group in the permissions matrix, so a role made there that opens one
gets the tools' menu, not the quotes'. The new group is added after migrate (seed_module_map)."""

import frappe

MOVED = ("SP Calc Template", "SP Chassis Calc", "SP Chassis Factory", "SP Panel Datasheet")


def execute():
	if not frappe.db.exists("SP Module Map", "Quotes"):
		return
	group = frappe.get_doc("SP Module Map", "Quotes")
	kept = [row for row in group.doctypes if row.document_type not in MOVED]
	if kept and len(kept) != len(group.doctypes):
		group.set("doctypes", kept)
		group.save(ignore_permissions=True)
