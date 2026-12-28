"""A quote is valid for a week, and only a main item's new price ends it (Eng. Mohamed, 27-12-2026). The
quotes marked for their days alone are open again."""

import frappe
from frappe.utils import cint

SETTINGS, QUOTATION = "Smart Power Settings", "Quotation"
WEEK, BEFORE = 7, 3  # sp-allow-number: the days of a quote, now and before


def execute():
	if cint(frappe.db.get_single_value(SETTINGS, "validity_days")) in (0, BEFORE):
		frappe.db.set_single_value(SETTINGS, "validity_days", WEEK)
	if 0 < cint(frappe.db.get_single_value(SETTINGS, "max_validity_days")) < WEEK:
		frappe.db.set_single_value(SETTINGS, "max_validity_days", WEEK)
	_open_again()


def _open_again() -> None:
	from smart_power.sp_quotes.repricing import main_changes, note_of
	from smart_power.sp_sales.quotation import refresh_status

	flagged = {"docstatus": 1, "sp_needs_repricing": 1, "sp_case": ("is", "set")}
	for name in frappe.get_all(QUOTATION, flagged, pluck="name"):
		frappe.db.savepoint("sp_quote_week")
		try:
			lines = main_changes(frappe.get_doc(QUOTATION, name))
		except Exception:
			frappe.db.rollback(save_point="sp_quote_week")
			frappe.log_error(title=f"Could not check the prices of quote {name}")
			continue
		values = {
			"sp_needs_repricing": int(bool(lines)),
			"sp_repricing_note": note_of(lines) if lines else None,
		}
		frappe.db.set_value(QUOTATION, name, values, update_modified=False)
		refresh_status(name)
	for name in frappe.get_all(QUOTATION, {"docstatus": 1, "sp_status": "Expired"}, pluck="name"):
		refresh_status(name)
