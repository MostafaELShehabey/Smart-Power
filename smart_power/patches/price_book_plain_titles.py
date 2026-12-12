"""Smart Power Price List: a table's title is its name only (Eng. Mohamed, 12-12-2026): the dates
the sheet wrote in some («لستة اسعار مواسير Sudarshan بتاريخ 4-4-2026») go, as each price shows
its own date."""


def execute():
	import frappe

	from smart_power.sp_stock.price_book import TABLE, print_title

	for table in frappe.get_all(TABLE, fields=["name", "title"]):
		plain = print_title(table.title)
		if plain != table.title:
			frappe.db.set_value(TABLE, table.name, "title", plain, update_modified=False)
