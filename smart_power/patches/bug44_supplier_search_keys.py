"""BUG-44: the search key of the suppliers saved before it."""

import frappe


def execute():
	from smart_power.sp_core.search_key import key_of
	from smart_power.sp_core.setup.fields import ensure_fixture_fields

	ensure_fixture_fields("Supplier", ("sp_search_key",))
	for s in frappe.get_all("Supplier", fields=["name", "supplier_name", "sp_aliases"]):
		frappe.db.set_value(
			"Supplier",
			s.name,
			"sp_search_key",
			key_of(s.name, s.supplier_name, *(s.sp_aliases or "").split(",")),
			update_modified=False,
		)
