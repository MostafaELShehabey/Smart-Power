"""How a follow-up ended, in the words Eng. Mohamed named (27-12-2026): the customer was met, is making the
decision, asked for time, or is negotiating."""

import frappe

VALUE, RESULTS, CODES = "SP List Value", "Call Result", ("MET", "DECIDING", "ASKED_FOR_TIME", "NEGOTIATING")


def execute():
	from smart_power.sp_core.setup.seed import _clean, defaults

	for row in defaults()["list_values"]:
		key = {"list_name": row["list_name"], "code": row["code"]}
		if row["list_name"] == RESULTS and row["code"] in CODES and not frappe.db.exists(VALUE, key):
			frappe.get_doc({"doctype": VALUE, "is_active": 1, **_clean(row)}).insert(ignore_permissions=True)
