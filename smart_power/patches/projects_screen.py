"""«المشروعات» (Eng. Mohamed, 28-12-2026): the stages from the survey to the handover, and who sees and
who adds their photos, for the roles the admin's table has already."""

import frappe

VALUE, STAGES, CODES = "SP List Value", "Site Stage", ("SURVEY", "SUPPLY", "HANDOVER")


def execute():
	from smart_power.sp_core.setup.seed import _clean, defaults
	from smart_power.sp_stations.station_tabs import ACCESS_TABLE, PHOTO_RIGHTS, SETTINGS

	for row in defaults()["list_values"]:
		key = {"list_name": row["list_name"], "code": row["code"]}
		if row["list_name"] == STAGES and row["code"] in CODES and not frappe.db.exists(VALUE, key):
			frappe.get_doc({"doctype": VALUE, "is_active": 1, **_clean(row)}).insert(ignore_permissions=True)
	seed = defaults()["station_tab_access"]
	for row in frappe.get_all(
		"SP Station Tab Access", {"parent": SETTINGS, "parentfield": ACCESS_TABLE}, ["name", "role"]
	):
		rights = {right: 1 for right in PHOTO_RIGHTS if row.role in seed[right]}
		if rights:
			frappe.db.set_value("SP Station Tab Access", row.name, rights)
	frappe.clear_document_cache(SETTINGS, SETTINGS)
