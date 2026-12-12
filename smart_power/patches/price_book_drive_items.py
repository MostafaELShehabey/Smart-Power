"""Smart Power Price List: every item of the Drive price list of 12-12-2026 (Eng. Mohamed): the
items the system had not are made, with their prices, and put in their tables where the sheet has
them; and the sheet's newest Smart Power price of each item, with its date, where it is newer."""


def execute():
	import frappe

	for doctype in ("sp_price_tab", "sp_price_table_item", "sp_price_table"):
		frappe.reload_doc("sp_stock", "doctype", doctype)
	from smart_power.sp_stock.price_book import TAB, add_sheet_rows, make_sheet_items, sheet_prices

	if not frappe.db.count(TAB):
		return  # no price list on this site yet: nothing to add to
	make_sheet_items()
	for tab in frappe.get_all(TAB, pluck="name"):
		add_sheet_rows(tab)
		sheet_prices(tab)
