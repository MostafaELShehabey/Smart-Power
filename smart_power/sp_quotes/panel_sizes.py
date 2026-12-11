"""Panel sizes from the catalogues (Eng. Mohamed, 10-12-2026).

A catalogue covers one brand and a range of watts (e.g. JA JAM66D45, 630-655 W, 2.382 x 1.134 m).
A panel item takes its length and width from the catalogue of its brand that covers its watts,
so whoever picks the panel never types its size:

    size_for(brand, watt)       {length_m, width_m, datasheet} of the covering catalogue, or None
    fill_item(doc)              Item validate: an empty panel size is taken from its catalogue
    fill_items(datasheet)       a saved catalogue fills its brand's panels that have no size yet
    panel_size(item)            the chassis calc's panel: the item's size, else its catalogue's
    panel_query(...)            the panel picker: panel items only (the "ألواح شمسية" group)

The newest catalogue wins where two cover the same watts. A size typed on the item is kept.
"""

import os

import frappe
from frappe import _
from frappe.utils import cint, flt

DATASHEET, ITEM = "SP Panel Datasheet", "Item"
PANELS = "ألواح شمسية"  # the panels' item group (defaults.json item_groups)
SIZE = ("sp_panel_length_m", "sp_panel_width_m")


def validate_datasheet(doc) -> None:
	if cint(doc.watt_from) <= 0 or cint(doc.watt_to) < cint(doc.watt_from):
		frappe.throw(_("The watts run from the smaller to the larger, e.g. 630 to 655."))
	if flt(doc.length_m) <= 0 or flt(doc.width_m) <= 0:
		frappe.throw(_("Give the panel's length and width in metres, e.g. 2.382 and 1.134."))


def size_for(brand: str | None, watt: float | None) -> dict | None:
	if not brand or not flt(watt):
		return None
	rows = frappe.get_all(
		DATASHEET,
		filters={"brand": brand, "watt_from": ("<=", flt(watt)), "watt_to": (">=", flt(watt))},
		fields=["name", "length_m", "width_m"],
		order_by="modified desc",
		limit=1,
	)
	if not rows:
		return None
	return {"length_m": flt(rows[0].length_m), "width_m": flt(rows[0].width_m), "datasheet": rows[0].name}


def _is_panel(doc) -> bool:
	group = doc.get("item_group")
	return group == PANELS or frappe.db.get_value("Item Group", group, "parent_item_group") == PANELS


def fill_item(doc, method=None) -> None:
	"""Item validate: a panel without its size takes its catalogue's."""
	if not _is_panel(doc) or all(flt(doc.get(f)) for f in SIZE):
		return
	size = size_for(doc.get("brand"), doc.get("sp_watt"))
	if size:
		doc.sp_panel_length_m = flt(doc.get("sp_panel_length_m")) or size["length_m"]
		doc.sp_panel_width_m = flt(doc.get("sp_panel_width_m")) or size["width_m"]


def fill_items(datasheet) -> None:
	"""A saved catalogue gives its size to its brand's panels in its watts that have none."""
	items = frappe.get_all(
		ITEM,
		filters={
			"brand": datasheet.brand,
			"sp_watt": ("between", [cint(datasheet.watt_from), cint(datasheet.watt_to)]),
		},
		fields=["name", "item_group", *SIZE],
	)
	for item in items:
		if not _is_panel(item) or all(flt(item.get(f)) for f in SIZE):
			continue
		frappe.db.set_value(
			ITEM,
			item.name,
			{
				"sp_panel_length_m": flt(item.sp_panel_length_m) or flt(datasheet.length_m),
				"sp_panel_width_m": flt(item.sp_panel_width_m) or flt(datasheet.width_m),
			},
		)


@frappe.whitelist()
def panel_size(item: str) -> dict:
	"""The panel's watt, length and width: the item's own, else its catalogue's."""
	frappe.has_permission(ITEM, "read", throw=True)
	row = frappe.db.get_value(ITEM, item, ["brand", "sp_watt", *SIZE], as_dict=True)
	if not row:
		return {}
	out = {
		"watt": flt(row.sp_watt),
		"length_m": flt(row.sp_panel_length_m),
		"width_m": flt(row.sp_panel_width_m),
	}
	if not (out["length_m"] and out["width_m"]):
		size = size_for(row.brand, row.sp_watt) or {}
		out["length_m"] = out["length_m"] or flt(size.get("length_m"))
		out["width_m"] = out["width_m"] or flt(size.get("width_m"))
	return out


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def panel_query(
	doctype: str, txt: str, searchfield: str, start: int, page_len: int, filters: dict | None
) -> list:
	"""Panel items only, enabled, by watts then name (the chassis calc's panel picker)."""
	groups = [PANELS, *frappe.get_all("Item Group", {"parent_item_group": PANELS}, pluck="name")]
	return frappe.get_all(
		ITEM,
		filters={"item_group": ("in", groups), "disabled": 0},
		or_filters={"name": ("like", f"%{txt}%"), "item_name": ("like", f"%{txt}%")},
		fields=["name", "item_name"],
		order_by="sp_watt asc, name asc",
		start=start,
		page_length=page_len,
		as_list=True,
	)


SEED_FILE = os.path.join(os.path.dirname(__file__), "panel_datasheets.json")


def _brand(name: str) -> str:
	"""The live Brand of that name, case ignored; made if the company has none yet."""
	for brand in frappe.get_all("Brand", pluck="name"):
		if brand.strip().upper() == name.strip().upper():
			return brand
	frappe.get_doc({"doctype": "Brand", "brand": name}).insert(ignore_permissions=True)
	return name


def seed_datasheets() -> list[str]:
	"""The catalogues read from the company's PANEL folder, once each; saving one fills its panels."""
	made = []
	for row in frappe.get_file_json(SEED_FILE)["datasheets"]:
		brand = _brand(row["brand"])
		key = {"brand": brand, "series": row["series"], "watt_from": row["watt_from"]}
		if frappe.db.exists(DATASHEET, key):
			continue
		doc = frappe.get_doc({"doctype": DATASHEET, **row, "brand": brand})
		doc.insert(ignore_permissions=True)
		made.append(doc.name)
	return made
