"""The pump design works the pump depth out from the water level (rule 2), so the PUMP quote
request no longer requires it: the seeded field turns optional, the admin's other fields stay."""

import frappe

from smart_power.sp_sales.quote_request import LIST_VALUE, SYSTEM_TYPE_LIST

FIELD = "pump_depth_m"


def execute():
	name = frappe.db.get_value(LIST_VALUE, {"list_name": SYSTEM_TYPE_LIST, "code": "PUMP"})
	if not name:
		return
	doc = frappe.get_doc(LIST_VALUE, name)
	rows = [r for r in doc.get("request_fields") or [] if r.fieldname == FIELD and r.reqd]
	if not rows:
		return
	for row in rows:
		row.reqd = 0
	doc.flags.ignore_permissions = True
	doc.save()
