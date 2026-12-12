"""Smart Power Price List: «قاعدة البيانات» as the sheet's six sections, each a table of its own
(panels, chassis, DC cables, fuses, DC breakers, MC4), an item the sheet repeats where it last
shows, and the sheet's newest Smart Power price of each item, with its date, where it is newer."""

DATABASE_TAB = "قاعدة البيانات"


def execute():
	import frappe

	for doctype in ("sp_price_tab", "sp_price_table_item", "sp_price_table"):
		frappe.reload_doc("sp_stock", "doctype", doctype)
	from smart_power.sp_stock.price_book import TABLE, reseed_tab, sheet_prices

	if not frappe.db.exists("SP Price Tab", DATABASE_TAB):
		return
	# only the first seed's one table is made again: a tab already split is left as it is
	if frappe.db.count(TABLE, {"tab": DATABASE_TAB}) == 1:
		reseed_tab(DATABASE_TAB)
	sheet_prices(DATABASE_TAB)
