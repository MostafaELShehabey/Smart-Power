"""Smart Power Price List: the Drive sheet's tabs and tables (لستة اسعار سمارت باور), once."""


def execute():
	import frappe

	for doctype in ("sp_price_tab", "sp_price_table_item", "sp_price_table"):
		frappe.reload_doc("sp_stock", "doctype", doctype)
	from smart_power.sp_stock.price_book import seed_price_book

	seed_price_book()
