"""قاعدة بيانات سمارت باور, «عروض الأسعار» (Eng. Mohamed, 22-12-2026): each customer's folder knows its
case, and each file whether it is cost, sale or media, so who sees which file goes by the case."""

import frappe

ROOT_FOLDER = "solar/عروض أسعار"


def execute():
	from smart_power.sp_core.library import FILE, SECTION, audience_of

	for row in frappe.get_all(FILE, fields=["name", "kind", "file", "title", "audience"]):
		audience = audience_of(row)
		if row.audience != audience:
			frappe.db.set_value(FILE, row.name, "audience", audience, update_modified=False)
	under = ROOT_FOLDER + "/%"
	for row in frappe.get_all(
		SECTION, {"local_folder": ("like", under)}, ["name", "section_name", "case"]
	):
		case = row.section_name.rsplit(" - ", 1)[-1].strip()
		if not row.case and " - " in row.section_name and frappe.db.exists("SP Case", case):
			frappe.db.set_value(SECTION, row.name, "case", case, update_modified=False)
