"""Panel sizes: the catalogues of the company's PANEL folder, so a picked panel brings its size."""


def execute():
	import frappe

	frappe.reload_doc("sp_quotes", "doctype", "sp_panel_datasheet")
	from smart_power.sp_quotes.panel_sizes import seed_datasheets

	seed_datasheets()
