"""The Smart Power Library (مكتبة سمارت باور): its sections, as the company's data folder has them
(Eng. Mohamed, 12-12-2026)."""


def execute():
	import frappe

	for name in ("sp_library_section_role", "sp_library_section", "sp_library_file"):
		frappe.reload_doc("sp_core", "doctype", name)
	from smart_power.sp_core.library import seed_sections

	seed_sections()
