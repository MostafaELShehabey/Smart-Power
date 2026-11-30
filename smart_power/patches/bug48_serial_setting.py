"""BUG-48: a site with serial-tracked items has ERPNext's serial switch on."""

import frappe


def execute():
	from smart_power.sp_stock.serials import enable_serial_numbers

	if frappe.db.exists("Item", {"has_serial_no": 1}):
		enable_serial_numbers()
