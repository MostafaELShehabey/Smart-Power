"""قاعدة بيانات سمارت باور: the main section «لستة أسعار الموردين» goes (Eng. Mohamed, 21-12-2026): it
was put there by mistake, the suppliers' lists are in their own section's «لستة أسعار الموردين». It is
deleted when empty; holding files or folders, it stays."""

import frappe

FOLDER = "لستة اسعار موردين"


def execute():
	from smart_power.sp_core.library import FILE, SECTION

	main = {"local_folder": FOLDER, "parent_section": ("is", "not set")}
	for name in frappe.get_all(SECTION, main, pluck="name"):
		inside = frappe.db.exists(SECTION, {"parent_section": name})
		holds = inside or frappe.db.exists(FILE, {"section": name})
		if holds:
			print("The main section «لستة أسعار الموردين» is kept: it holds files or folders.")
			continue
		frappe.delete_doc(SECTION, name, ignore_permissions=True)
