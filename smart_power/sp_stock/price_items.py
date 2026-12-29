"""An item added to the price list, or deleted, on the list itself (Eng. Mohamed, 28-12-2026).

Eng. Amira adds whole items and deletes them, not only their prices: adding writes the item, its
place in the table and its prices in one step; deleting takes it out of every table and off the
system. An item that quotes, orders or stock hold cannot leave the system: it is disabled, so the
old papers keep it and nothing new picks it.
"""

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt

from smart_power.permissions import can_see_cost
from smart_power.sp_stock import price_list_api, prices
from smart_power.sp_stock.item_codes import model_part
from smart_power.sp_stock.price_book import ROW, TABLE
from smart_power.sp_stock.price_sync import CODE_LENGTH, _make_item

DELETED, DISABLED = "Deleted", "Disabled"


def rights() -> dict:
	return {
		"can_make_item": bool(frappe.has_permission("Item", "create")),
		"can_delete_item": bool(frappe.has_permission("Item", "delete")),
	}


@frappe.whitelist(methods=["POST"])
def add_item(table: str, values: dict | str) -> str:
	"""Put an item at the end of a table with its prices: one the system has (item_code), or a new
	one by its name, group and unit. Returns the item's code."""
	doc = frappe.get_doc(TABLE, table)
	doc.check_permission("write")
	values = frappe._dict(frappe.parse_json(values) or {})
	given = {k: flt(values.get(k)) for k in prices.PRICE_KEYS if flt(values.get(k)) > 0}
	if any(k in prices.COST_SIDE for k in given) and not can_see_cost():
		frappe.throw(_("You cannot change cost prices."), frappe.PermissionError)
	supplier = values.supplier or doc.supplier
	name = "" if values.item_code else cstr(values.item_name).strip()
	if values.item_code:
		code = frappe.get_doc("Item", values.item_code).name
	else:
		code = _new_item(name, values, supplier)
	row_supplier = supplier if supplier != doc.supplier else None
	note = cstr(values.note).strip() or None
	doc.append(
		"items", {"item_code": code, "supplier": row_supplier, "description": name or None, "note": note}
	)
	doc.save()
	if given:
		price_list_api.update_prices(
			code, given, _("Added to the price list"), supplier=supplier, price_date=values.price_date
		)
	return code


def _new_item(name: str, values: dict, supplier: str | None) -> str:
	frappe.has_permission("Item", "create", throw=True)
	if not name or not values.item_group or not values.uom:
		frappe.throw(_("Write the new item's name, group and unit."))
	same = frappe.db.get_value("Item", {"sp_name_ar": name}, ["name", "disabled"], as_dict=True)
	if same and cint(same.disabled):  # deleted from the list before, kept for its old quotes
		item = frappe.get_doc("Item", same.name)
		item.disabled = 0
		item.save()
		return item.name
	if same:
		frappe.throw(_("{0} is on the system already, with the code {1}: choose it.").format(name, same.name))
	code = _free_code(values.item_group, values.brand, cstr(values.model).strip())
	line = frappe._dict(
		name=name,
		group=values.item_group,
		uom=values.uom,
		brand=values.brand,
		model=cstr(values.model).strip() or None,
	)
	_make_item(code, line, [{"supplier": supplier}])
	return code


def _free_code(group: str, brand: str | None, model: str) -> str:
	"""The group's prefix, the brand's code and the model, as the other items' codes; numbered when taken."""
	prefix = frappe.db.get_value("Item Group", group, "sp_code_prefix") or "ITM"
	maker = (brand and frappe.db.get_value("Brand", brand, "sp_code")) or model_part(brand or "")
	parts = [p for p in (prefix.strip().upper(), maker.strip().upper(), model_part(model)) if p]
	base = code = "-".join(parts)[:CODE_LENGTH].strip("-.")
	n = 1
	while frappe.db.exists("Item", code):
		n += 1
		code = f"{base}-{n}"
	return code


@frappe.whitelist(methods=["POST"])
def delete_item(item_code: str) -> str:
	"""Delete an item with its prices, out of every table. Returns Deleted, or Disabled for an item
	that quotes, orders or stock hold."""
	item = frappe.get_doc("Item", item_code)
	item.check_permission("delete")
	tables = frappe.get_all(ROW, {"parenttype": TABLE, "item_code": item_code}, pluck="parent", distinct=True)
	for table in tables:
		doc = frappe.get_doc(TABLE, table)
		doc.check_permission("write")
		doc.items = [r for r in doc.items if r.item_code != item_code]
		doc.save()
	frappe.db.savepoint("sp_delete_item")
	try:
		frappe.delete_doc("Item", item_code)
		return DELETED
	except frappe.LinkExistsError:
		frappe.db.rollback(save_point="sp_delete_item")
		frappe.clear_messages()
	item.reload()
	item.disabled = 1
	item.save()
	return DISABLED
