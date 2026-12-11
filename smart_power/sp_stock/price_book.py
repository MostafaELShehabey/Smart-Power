"""Smart Power Price List (لستة اسعار سمارت باور): the Drive sheet's tabs and tables on the system.

- SP Price Tab: one per tab of the sheet (خردوات، بطاريات …), in the order the admin gives.
- SP Price Table: one per table of a tab. It keeps the supplier, Smart Power's discount on the
  supplier's list and the date of that discount, the small rule numbers the sheet writes under
  its column titles, notes, and its items in their order.
- The tables of a tab keep the order the admin gives them (the agencies first: FERAT, SHAKTI,
  Sudarshan, TUREN, Felisty then Dyness), never a date order. Moving a table up or down, adding
  a tab or a table, or moving a table to another tab is the pricing manager's or the admin's.
- The prices are the items' four prices of prices.py (List Price, P1, BTB, BTC): a price changed
  here is the price the quotes use. Users without cost access never receive the List Price, P1,
  the supplier or the supplier's discount (SP-35).

The first tabs and tables come from the Drive sheet (price_book_seed.json, once).
"""

import os
import re

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, today

from smart_power.permissions import can_see_cost
from smart_power.sp_stock import price_list_api

TAB, TABLE, ROW = "SP Price Tab", "SP Price Table", "SP Price Table Item"
SEED_FILE = os.path.join(os.path.dirname(__file__), "price_book_seed.json")
ITEM_FIELDS = [
	"name",
	"item_name",
	"sp_name_ar",
	"sp_model",
	"item_group",
	"brand",
	"stock_uom",
	"sp_main_supplier",
	"sp_price_age_category",
]
# what only cost roles see of a table: the supplier, its discount and the buying-side rules
TABLE_COST_FIELDS = ("supplier", "supplier_text", "discount_pct", "discount_date", "rule_p1", "rule_list")
TABLE_FIELDS = ["name", "title", "tab", "sort_order", "pinned", "brand", "notes", "rule_btc", "rule_btb"]
UP, DOWN = "up", "down"


# --- order ------------------------------------------------------------------------------------


def next_order(doctype: str, filters: dict | None = None) -> int:
	"""One after the last: a new tab or table goes to the end."""
	last = frappe.get_all(
		doctype, filters=filters or {}, fields=["sort_order"], order_by="sort_order desc", limit=1
	)
	return cint(last[0].sort_order) + 1 if last else 1


def validate_table(doc) -> None:
	# a new table, or one moved to another tab, goes to the end of its tab
	if not doc.sort_order or (not doc.is_new() and doc.has_value_changed("tab")):
		doc.sort_order = next_order(TABLE, {"tab": doc.tab, "name": ("!=", doc.name or "")})
	seen = set()
	for row in doc.items:
		key = (row.item_code, row.supplier or "")
		if key in seen:
			frappe.throw(_("Row {0}: {1} is already in this table.").format(row.idx, row.item_code))
		seen.add(key)


def _move(doctype: str, name: str, direction: str, filters: dict | None = None) -> None:
	"""Swap a tab or a table with its neighbour; the orders are renumbered 1, 2, 3 … first."""
	frappe.has_permission(doctype, "write", throw=True)
	names = frappe.get_all(
		doctype, filters=filters or {}, order_by="sort_order asc, creation asc", pluck="name"
	)
	if name not in names:
		frappe.throw(_("{0} is not in this list.").format(name))
	i = names.index(name)
	j = i - 1 if direction == UP else i + 1
	if 0 <= j < len(names):
		names[i], names[j] = names[j], names[i]
	for order, each in enumerate(names, start=1):
		if cint(frappe.db.get_value(doctype, each, "sort_order")) != order:
			frappe.db.set_value(doctype, each, "sort_order", order)


@frappe.whitelist(methods=["POST"])
def move_table(table: str, direction: str) -> None:
	"""Move a table up or down inside its tab."""
	_move(TABLE, table, direction, {"tab": frappe.db.get_value(TABLE, table, "tab")})


@frappe.whitelist(methods=["POST"])
def move_tab(tab: str, direction: str) -> None:
	_move(TAB, tab, direction)


# --- reading ----------------------------------------------------------------------------------


def ordered(tables: list, rest_by_date) -> list:
	"""The tables as the tab shows them. In a tab ordered by date (the batteries rule) the tables
	kept on top come first in their order, then the others by their newest discount date, newest
	first; equal dates keep their order and a table with no date goes last."""
	if not cint(rest_by_date):
		return tables
	on_top = [t for t in tables if t.pinned]
	dated = [t for t in tables if not t.pinned and t.discount_date]
	dated.sort(key=lambda t: getdate(t.discount_date), reverse=True)
	return on_top + dated + [t for t in tables if not t.pinned and not t.discount_date]


@frappe.whitelist()
def get_tabs() -> dict:
	"""The tabs in their order, with how many tables each has."""
	frappe.has_permission(TABLE, "read", throw=True)
	tables = frappe.get_all(TABLE, fields=["tab"])
	counts: dict = {}
	for t in tables:
		counts[t.tab] = counts.get(t.tab, 0) + 1
	tabs = frappe.get_all(TAB, fields=["name", "description"], order_by="sort_order asc, creation asc")
	return {
		"tabs": [{**t, "tables": counts.get(t.name, 0)} for t in tabs],
		"can_edit": bool(frappe.has_permission(TABLE, "write")),
		"can_edit_prices": bool(frappe.has_permission("Item Price", "write")),
		"sees_cost": can_see_cost(),
	}


@frappe.whitelist()
def get_tab(tab: str) -> dict:
	"""One tab as the sheet shows it: its tables in their order, each with its rows and prices."""
	frappe.has_permission(TABLE, "read", throw=True)
	sees_cost = can_see_cost()
	tables = frappe.get_all(
		TABLE,
		filters={"tab": tab},
		fields=[*TABLE_FIELDS, *TABLE_COST_FIELDS],
		order_by="sort_order asc, creation asc",
	)
	tables = ordered(tables, frappe.db.get_value(TAB, tab, "order_rest_by_date"))
	rows = frappe.get_all(
		ROW,
		filters={"parenttype": TABLE, "parent": ("in", [t.name for t in tables] or [""])},
		fields=["parent", "item_code", "supplier", "note", "idx"],
		order_by="idx asc",
	)
	codes = list({r.item_code for r in rows})
	items = frappe.get_all("Item", filters={"name": ("in", codes or [""])}, fields=ITEM_FIELDS)
	items = {i.name: i for i in items}
	on_date = getdate(today())
	prices = price_list_api._price_rows(codes, on_date)
	by_table: dict = {}
	for r in rows:
		by_table.setdefault(r.parent, []).append(r)
	out = []
	for t in tables:
		lines = []
		for r in by_table.get(t.name, []):
			item = items.get(r.item_code)
			if not item:
				continue
			supplier = r.supplier or t.supplier
			line = price_list_api.build_row(item, prices, on_date, sees_cost, supplier=supplier)
			line.update(model=item.sp_model, note=r.note)
			lines.append(line)
		if not sees_cost:
			t = {k: v for k, v in t.items() if k not in TABLE_COST_FIELDS}
		out.append({**t, "rows": lines})
	return {"tab": tab, "tables": out, "sees_cost": sees_cost}


# --- the first tabs and tables, from the Drive sheet -----------------------------------------


def _supplier(text: str | None) -> str | None:
	"""The Supplier the sheet names, e.g. «El Marwa - خصم 10%» → El Marwa; None when unknown."""
	if not text:
		return None
	for name in (text.strip(), re.split(r"\s+-\s+|-(?=\S)", text)[0].strip()):
		for field in ("name", "supplier_name"):
			found = frappe.db.get_value("Supplier", {field: name}, "name")
			if found:
				return found
	return None


def seed_price_book() -> int:
	"""The Drive sheet's tabs and tables, once: a list that has tabs already is left alone.
	Returns how many tables were made."""
	if frappe.db.count(TAB):
		return 0
	data = frappe.get_file_json(SEED_FILE)
	made = 0
	for tab_order, tab in enumerate(data["tabs"], start=1):
		frappe.get_doc(
			{
				"doctype": TAB,
				"tab_name": tab["name"],
				"sort_order": tab_order,
				"order_rest_by_date": cint(tab.get("order_rest_by_date")),
			}
		).insert(ignore_permissions=True)
		for table_order, spec in enumerate(tab["tables"], start=1):
			supplier = _supplier(spec.get("supplier"))
			items, seen = [], set()
			for code, row_supplier, note in spec["items"]:
				if not frappe.db.exists("Item", code):
					continue
				differs = row_supplier and row_supplier != spec.get("supplier")
				own = _supplier(row_supplier) if differs else None
				key = (code, own or "")
				if key in seen:
					continue
				seen.add(key)
				items.append({"item_code": code, "supplier": own, "note": note or None})
			rule = spec.get("rule") or {}
			doc = frappe.get_doc(
				{
					"doctype": TABLE,
					"title": spec["title"],
					"tab": tab["name"],
					"sort_order": table_order,
					"pinned": cint(spec.get("pinned")),
					"supplier": supplier,
					"supplier_text": spec.get("supplier"),
					"discount_pct": flt(spec.get("discount_pct")),
					"discount_date": spec.get("discount_date"),
					"rule_btc": rule.get("btc"),
					"rule_btb": rule.get("btb"),
					"rule_p1": rule.get("p1"),
					"rule_list": rule.get("list"),
					"notes": spec.get("notes"),
					"items": items,
				}
			)
			doc.insert(ignore_permissions=True)
			made += 1
	return made
