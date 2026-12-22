"""قاعدة بيانات سمارت باور, «الملاحظات» (Eng. Mohamed, 22-12-2026): the main notes folder is his alone,
the database manager's too: no one else sees it, adds to it or deletes from it."""

import frappe

NOTES_FOLDER = "solar/notes"


def execute():
	from smart_power.sp_core.library import SECTION

	for name in frappe.get_all(SECTION, {"local_folder": NOTES_FOLDER}, pluck="name"):
		frappe.db.set_value(SECTION, name, {"admin_only": 1, "restricted": 1}, update_modified=False)
