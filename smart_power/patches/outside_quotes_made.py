"""A quote uploaded from outside the system is made already (Eng. Mohamed, 26-12-2026): those uploaded
before this wait for their sending too, not for someone to say they are done."""

import frappe


def execute():
	waiting = {"sp_outside_pdf": ("is", "set"), "docstatus": 0, "sp_ready_on": ("is", "not set")}
	for quote in frappe.get_all("Quotation", waiting, ["name", "creation"]):
		values = {"sp_ready_on": quote.creation}
		frappe.db.set_value("Quotation", quote.name, values, update_modified=False)
