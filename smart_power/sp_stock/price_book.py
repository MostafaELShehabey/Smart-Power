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

import base64
import hashlib
import os
import re

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, today

from smart_power.permissions import can_see_cost
from smart_power.sp_core.printing import embed_image
from smart_power.sp_stock import price_list_api, prices

TAB, TABLE, ROW = "SP Price Tab", "SP Price Table", "SP Price Table Item"
SEED_FILE = os.path.join(os.path.dirname(__file__), "price_book_seed.json")
# the header and footer of the company's paper, on every page of a printed list
PAPER_HEADER = "/assets/smart_power/images/sp_paper_header.png"
PAPER_FOOTER = "/assets/smart_power/images/sp_paper_footer.png"
FOOTER_PIXELS = "0 0 2828 268"  # sp-allow-number: footer.png's size, for the SVG that holds it
PRINT_TEMPLATE = "smart_power/templates/print/price_book.html"
MODEL_COLUMN = "__model__"  # the print's model column, in the names of the columns left out
# a printed list's dates: «12-12-2026», as the company writes them
DATE_FORMAT = "dd-mm-yyyy"
# a table the sheet titles with its date («لستة اسعار مواسير Sudarshan بتاريخ 4-4-2026»): printed
# without it, the print's own date being the one date on the paper (Eng. Mohamed, 12-12-2026)
TITLE_DATE = re.compile(r"\s*(?:بتاريخ|تاريخ)?\s*\d{1,2}\s*[-/.]\s*\d{1,2}\s*[-/.]\s*\d{2,4}\s*$")
# a title that already says «لستة أسعار»
LIST_WORDS = re.compile(r"^\s*(?:لستة|ليستة|قائمة)\s+[أا]سعار")
# the other columns a printed list may carry, in their order before the prices: the unit before
# the price, and the price the last column on the left (Eng. Mohamed, 20-12-2026)
PRINT_EXTRAS = ("unit", "date", "supplier", "notes")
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
TABLE_COST_FIELDS = (
	"supplier",
	"supplier_text",
	"discount_pct",
	"discount_date",
	"rule_p1",
	"rule_list",
	"calc_p1",
	"round_to",
)
TABLE_FIELDS = [
	"name",
	"title",
	"tab",
	"sort_order",
	"pinned",
	"brand",
	"notes",
	"rule_btc",
	"rule_btb",
	"calc_btc",
	"calc_btb",
	"spec_columns",
]
UP, DOWN = "up", "down"
# price key → the table's discount on the list price, its "worked out from it" tick, the row's price
DISCOUNTS = {
	prices.BTC: ("rule_btc", "calc_btc", "btc"),
	prices.BTB: ("rule_btb", "calc_btb", "btb"),
	prices.COST: ("rule_p1", "calc_p1", "cost"),
}


# --- order ------------------------------------------------------------------------------------


def next_order(doctype: str, filters: dict | None = None) -> int:
	"""One after the last: a new tab or table goes to the end."""
	last = frappe.get_all(
		doctype, filters=filters or {}, fields=["sort_order"], order_by="sort_order desc", limit=1
	)
	return cint(last[0].sort_order) + 1 if last else 1


def validate_table(doc) -> None:
	# a table's title is its name only: each price carries its own date (Eng. Mohamed, 12-12-2026)
	doc.title = print_title(doc.title)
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
	from smart_power.sp_core.library import is_admin
	from smart_power.sp_stock.price_items import rights

	frappe.has_permission(TABLE, "read", throw=True)
	tables = frappe.get_all(TABLE, fields=["tab"])
	counts: dict = {}
	for t in tables:
		counts[t.tab] = counts.get(t.tab, 0) + 1
	tabs = frappe.get_all(TAB, fields=["name", "description"], order_by="sort_order asc, creation asc")
	return {
		"tabs": [{**t, "tables": counts.get(t.name, 0)} for t in tabs],
		"can_edit": bool(frappe.has_permission(TABLE, "write")),
		"can_delete": bool(frappe.has_permission(TABLE, "delete")),
		"can_add_tab": bool(frappe.has_permission(TAB, "create")),
		"can_delete_tab": bool(frappe.has_permission(TAB, "delete")),
		"can_edit_prices": bool(frappe.has_permission("Item Price", "write")),
		# «تحديث من الدرايف»: the sheet has the cost prices (price_sync.py)
		"can_sync": can_see_cost() and bool(frappe.has_permission("Item Price", "write")),
		"sees_cost": can_see_cost(),
		"can_copy": is_admin(),  # the whole list in a workbook for the laptop (price_copy.py)
		**rights(),
	}


# --- adding and deleting a tab, on the price list itself (Eng. Mohamed, 21-12-2026) -----------------


@frappe.whitelist(methods=["POST"])
def add_tab(name: str) -> str:
	"""A new tab, after the others, for who makes tables; returns its name."""
	frappe.has_permission(TAB, "create", throw=True)
	name = (name or "").strip()
	if not name:
		frappe.throw(_("Write the tab's name."))
	if frappe.db.exists(TAB, name):
		frappe.throw(_("There is a tab named {0} already.").format(frappe.bold(name)))
	return frappe.get_doc({"doctype": TAB, "tab_name": name}).insert().name


@frappe.whitelist(methods=["POST"])
def delete_tab(tab: str) -> int:
	"""A tab deleted with its tables, by who deletes tabs (the admin); the items and their prices stay
	in the system. Returns how many tables went with it."""
	frappe.has_permission(TAB, "delete", throw=True)
	tables = frappe.get_all(TABLE, {"tab": tab}, pluck="name")
	for table in tables:
		frappe.delete_doc(TABLE, table)
	frappe.delete_doc(TAB, tab)
	return len(tables)


@frappe.whitelist()
def set_note(row: str, note: str | None = None) -> str:
	"""One item's note in its table, written on the price list itself (Eng. Mohamed, 12-12-2026).
	Returns the note as kept."""
	table = frappe.db.get_value(ROW, {"name": row, "parenttype": TABLE}, "parent")
	if not table:
		frappe.throw(_("This item is no longer in the table. Refresh the list."))
	doc = frappe.get_doc(TABLE, table)
	doc.check_permission("write")
	line = next(r for r in doc.items if r.name == row)
	line.note = (note or "").strip() or None
	doc.save()
	return line.note or ""


# --- deleting a row, a column or a table (Eng. Mohamed, 20-12-2026) ---------------------------


@frappe.whitelist(methods=["POST"])
def delete_row(row: str) -> None:
	"""Take one item out of its table, on the price list itself. The item and its prices stay: only
	its line in this table goes."""
	table = frappe.db.get_value(ROW, {"name": row, "parenttype": TABLE}, "parent")
	if not table:
		frappe.throw(_("This item is no longer in the table. Refresh the list."))
	doc = frappe.get_doc(TABLE, table)
	doc.check_permission("write")
	doc.items = [r for r in doc.items if r.name != row]
	doc.save()


@frappe.whitelist(methods=["POST"])
def delete_column(table: str, column: str) -> None:
	"""Take one of a table's own columns (a spec column: the pressure, a head of the flow table …)
	out of its titles and out of every row. The item, model, unit, price, date, supplier and notes
	columns are the list's own: they are left out of a print, not deleted."""
	doc = frappe.get_doc(TABLE, table)
	doc.check_permission("write")
	head = spec_lines(doc.spec_columns)
	n = max((len(line) for line in head), default=0)
	head = [_width(line, n) for line in head]
	group = next((g for g in spec_groups(head) if g["name"] == column), None)
	if not group:
		frappe.throw(_("The table has no column {0}.").format(column))
	gone = set(group["columns"])

	def without(cells: list) -> str | None:
		left = [c for i, c in enumerate(_width(cells, n)) if i not in gone]
		return " | ".join(left) if any(left) else None

	kept = [without(line) for line in head]
	doc.spec_columns = "\n".join(line for line in kept if line) or None
	for r in doc.items:
		lines = spec_lines(r.specs)
		r.specs = without(lines[0]) if lines else None
	doc.save()


@frappe.whitelist(methods=["POST"])
def delete_table(table: str) -> None:
	"""Delete a whole table of the price list. Its items and their prices stay in the system (and in
	the other tables that hold them): only this table goes. Only those who may delete tables."""
	frappe.delete_doc(TABLE, table)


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
		fields=["name", "parent", "item_code", "supplier", "note", "description", "specs", "idx"],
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
			line.update(
				model=item.sp_model, note=r.note, description=r.description, specs=r.specs, row_name=r.name
			)
			lines.append(line)
		if not sees_cost:
			t = {k: v for k, v in t.items() if k not in TABLE_COST_FIELDS}
		names = [g["name"] for g in spec_groups(spec_lines(t.get("spec_columns")))]
		out.append({**t, "rows": lines, "spec_names": names})
	return {"tab": tab, "tables": out, "sees_cost": sees_cost}


# --- printing -------------------------------------------------------------------------------


def spec_lines(text: str | None) -> list[list[str]]:
	"""«a | b | c» lines → cells; empty lines are left out."""
	lines = [[cell.strip() for cell in line.split("|")] for line in (text or "").splitlines()]
	return [line for line in lines if any(line)]


def _width(cells: list, n: int) -> list:
	return (cells + [""] * n)[:n]


def _row_specs(text: str | None, n: int) -> list:
	lines = spec_lines(text)
	return _width(lines[0] if lines else [], n)


def _is_number(text: str) -> bool:
	try:
		float(text)
	except (TypeError, ValueError):
		return False
	return True


def spec_groups(head: list[list[str]]) -> list[dict]:
	"""A table's spec columns as the print offers them, each with its name and its columns: the
	name is the column's first title, else the one under it; untitled columns with numbers under
	them go with the title before them (the flow readings: FLOW 0, 12, 15, 18, 21)."""
	groups: list[dict] = []
	for i in range(max((len(line) for line in head), default=0)):
		cells = [line[i] if i < len(line) else "" for line in head]
		if not cells[0] and groups and any(_is_number(c) for c in cells[1:]):
			groups[-1]["columns"].append(i)
			continue
		groups.append({"name": cells[0] or next((c for c in cells[1:] if c), ""), "columns": [i]})
	return groups


def _keep(cells: list, columns: list[int]) -> list:
	return [cells[i] for i in columns]


def _decimals(values) -> int:
	"""The decimals a table's prices print with: none when every price is in whole pounds, else
	the decimals the prices are kept with (the panels' price per watt, 8.40), so a table never
	prints 8.40 as 8 and its column reads alike (8.00 beside 8.20)."""
	precision = frappe.get_precision("Item Price", "price_list_rate")
	if any(v is not None and flt(v, precision) != int(flt(v, precision)) for v in values):
		return precision
	return 0


def _money(value, decimals: int = 0) -> str:
	return "–" if value is None else frappe.utils.fmt_money(value, precision=decimals)  # noqa: RUF001


def footer_picture(png: str) -> str:
	"""The footer as a picture in the page's bottom margin, under the page number. As the margin's
	background it was left out whenever «Background graphics» was off in the print dialog, so a list
	saved as PDF came without it (Eng. Mohamed, 12-12-2026). The PNG goes in an SVG as wide as the
	page, which keeps it sharp."""
	if not png.startswith("data:image/"):
		return png
	svg = (
		'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"'
		f' width="210mm" viewBox="{FOOTER_PIXELS}">'
		f'<image width="100%" height="100%" xlink:href="{png}"/></svg>'
	)
	return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def print_title(title: str | None) -> str:
	"""A table's title as printed: without the date the sheet put in it."""
	return TITLE_DATE.sub("", title or "").strip() or (title or "")


@frappe.whitelist()
def print_tables(
	tab: str,
	price: str,
	tables: str | None = None,
	rows: str | None = None,
	hide: str | None = None,
	extra: str | None = None,
	quote: str | int | None = None,
) -> str:
	"""The printable page (see _printed)."""
	return _printed(tab, price, tables, rows, hide, extra, quote)[1]


def _printed(
	tab: str,
	price: str,
	tables: str | None = None,
	rows: str | None = None,
	hide: str | None = None,
	extra: str | None = None,
	quote: str | int | None = None,
) -> tuple[str, str]:
	"""A printable page of a tab's tables with the price columns picked, the items worded as the
	price list words them, and the tables' spec columns (the pumps' flow table).

	price: one price key, or a JSON list of them (printed in the sheet's order: customer,
	companies, Smart Power, list). tables: the table names to print (all when empty). rows:
	{table: [item codes]} to print only some rows of a table. hide: the column names left out (a
	spec column's name, or MODEL_COLUMN). extra: the other columns to print (PRINT_EXTRAS).
	quote: 1 prints the page as a supply-only quote («عرض سعر توريد فقط») instead of the list."""
	labels = {
		prices.BTC: _("Customer Price"),
		prices.BTB: _("Companies Price"),
		prices.COST: _("Smart Power Price"),
		prices.LIST: _("List Price"),
	}
	value = {prices.BTC: "btc", prices.BTB: "btb", prices.COST: "cost", prices.LIST: "list_price"}
	picked = frappe.parse_json(price) if price and price.startswith("[") else [price]
	keys = [key for key in value if key in (picked or [])]
	if not keys or len(keys) != len(set(picked)):
		frappe.throw(_("Choose the price to print."))
	sees_cost = can_see_cost()
	if not sees_cost and any(key in prices.COST_SIDE for key in keys):
		frappe.throw(_("Only users who see the cost print that price."), frappe.PermissionError)
	asked = set(frappe.parse_json(extra) or []) if extra else set()
	extras = [e for e in PRINT_EXTRAS if e in asked]
	if not sees_cost and "supplier" in extras:
		frappe.throw(_("Only users who see the cost print the supplier."), frappe.PermissionError)
	wanted = set(frappe.parse_json(tables) or []) if tables else set()
	picked_rows = (frappe.parse_json(rows) or {}) if rows else {}
	hidden = set(frappe.parse_json(hide) or []) if hide else set()
	data = get_tab(tab)
	out = []
	for t in data["tables"]:
		if wanted and t["name"] not in wanted:
			continue
		head = spec_lines(t.get("spec_columns"))
		n = max((len(line) for line in head), default=0)
		head = [_width(line, n) for line in head]
		columns = [i for g in spec_groups(head) if g["name"] not in hidden for i in g["columns"]]
		head = [_keep(line, columns) for line in head if any(_keep(line, columns))]
		only_rows = picked_rows.get(t["name"])
		printed = [r for r in t["rows"] if only_rows is None or r["item_code"] in only_rows]
		decimals = _decimals(r.get(value[key]) for r in printed for key in keys)
		lines = [
			{
				"description": r.get("description") or r.get("sp_name_ar") or r.get("item_name"),
				"model": r.get("model") or "",
				"specs": _keep(_row_specs(r.get("specs"), n), columns),
				"prices": [_money(r.get(value[key]), decimals) for key in keys],
				"extras": [_extra(r, e, sees_cost, t) for e in extras],
			}
			for r in printed
		]
		out.append(
			{
				"title": print_title(t["title"]),
				"notes": t.get("notes"),
				"head": head,
				"head_rows": max(len(head), 1),
				"with_model": MODEL_COLUMN not in hidden and not n and any(r["model"] for r in lines),
				"rows": lines,
			}
		)
	if not out:
		frappe.throw(_("Choose at least one table."))
	only = out[0]["title"] if len(out) == 1 else tab
	# the title is the list's name only: no price, no date (Eng. Mohamed, 12-12-2026)
	title = only if LIST_WORDS.match(only) else _("Price list of {0}").format(only)
	# the file's name when it is saved: the list, or the quote with what it holds (21-12-2026)
	name = title
	if cint(quote):  # a few items for a customer: a supply-only quote, of any tables (12-12-2026)
		title = _("Supply Quotation Only")
		name = "{0} - {1}".format(title, only)
	extra_labels = {"unit": _("Unit"), "date": _("Date"), "supplier": _("Supplier"), "notes": _("Notes")}
	page = frappe.get_template(PRINT_TEMPLATE).render(
		{
			"title": title,
			# the one date: the day it is printed, top right under the header
			"date_label": _("Date"),
			"date": frappe.utils.formatdate(today(), DATE_FORMAT),
			"labels": {
				"no": _("Ser."),  # «م» and «البيان», as the sheet heads them (12-12-2026)
				"description": _("Price List Statement"),
				"model": _("Model"),
				"prices": [labels[key] for key in keys],
				"extras": [extra_labels[e] for e in extras],
			},
			"tables": out,
			"page_word": _("Page"),
			"of_word": _("of"),
			# the company's own paper, as the quotes print it (header.png and footer.png)
			"header": embed_image(PAPER_HEADER),
			"footer": footer_picture(embed_image(PAPER_FOOTER)),
		},
	)
	return name, page


# --- the printed list saved in the system (Eng. Mohamed, 21-12-2026) --------------------------------


@frappe.whitelist(methods=["POST"])
def save_print(
	tab: str,
	price: str,
	tables: str | None = None,
	rows: str | None = None,
	hide: str | None = None,
	extra: str | None = None,
	quote: str | int | None = None,
	case: str | None = None,
	section: str | None = None,
) -> dict:
	"""The printed list or supply quote as a PDF in the Smart Power Database, so it is kept, and sent
	from there to WhatsApp, without saving it on the device first: in the customer's folder (case:
	the case's folder of «عروض الأسعار», for who opens the case) or in a folder of the database
	(section: for who uploads to it). The same prices and columns as the print, by Chromium as every
	print of the system. Returns the file's record, its url and its name."""
	from smart_power.sp_core import library as lib
	from smart_power.sp_sales import case_archive

	if case:
		doc = frappe.get_doc(case_archive.CASE, case)
		doc.check_permission("read")
		folder = case_archive.folder_of(doc)
		if not folder:
			frappe.throw(_("The database has no «عروض الأسعار» section."))
	elif section and lib.can_upload(section):
		folder = section
	else:
		frappe.throw(_("Choose the customer or a folder you upload to."), frappe.PermissionError)
	name, page = _printed(tab, price, tables, rows, hide, extra, quote)
	now = frappe.utils.now_datetime()
	title = "{0} - {1}".format(name, case_archive._stamp(now)).replace("/", "-")
	kind = case_archive.QUOTE_KIND if cint(quote) else case_archive.PLAIN_KIND
	pdf = case_archive.paper_pdf(page)
	record = case_archive._put(folder, f"{title}.pdf", pdf, kind, title, now.date())
	if not record:  # the same PDF is in the folder already
		digest = hashlib.md5(pdf, usedforsecurity=False).hexdigest()
		record = frappe.db.get_value(lib.FILE, {"section": folder, "content_hash": digest})
	saved = frappe.db.get_value(lib.FILE, record, ["name", "file", "title", "section"], as_dict=True)
	out = {**saved, "file_name": f"{saved.title}.pdf"}
	# the customer's folder is closed to the roles that see cost: who saved it there without seeing
	# that folder still gets the PDF, to send it
	if not lib.rights().get(folder, (False, False))[0]:
		out["content"] = base64.b64encode(pdf).decode()
	return out


@frappe.whitelist(methods=["POST"])
def print_pdf(
	tab: str,
	price: str,
	tables: str | None = None,
	rows: str | None = None,
	hide: str | None = None,
	extra: str | None = None,
	quote: str | int | None = None,
) -> dict:
	"""The printed list or supply quote as a PDF for the device, not kept in the system: the user
	picks the folder of the laptop it goes in (Eng. Mohamed, 21-12-2026). Named as save_print names
	it, with the date and the time."""
	from smart_power.sp_sales import case_archive

	name, page = _printed(tab, price, tables, rows, hide, extra, quote)
	title = "{0} - {1}".format(name, case_archive._stamp(frappe.utils.now_datetime())).replace("/", "-")
	return {"file_name": f"{title}.pdf", "content": base64.b64encode(case_archive.paper_pdf(page)).decode()}


def _extra(row: dict, column: str, sees_cost: bool, table: dict) -> str:
	"""One of the other columns of a printed row: the unit, the price's date (the date in the price
	list, rules v6), the supplier or the note."""
	if column == "unit":  # in words: «عدد», never «Nos» (Eng. Mohamed, 20-12-2026)
		return _(row.get("uom")) if row.get("uom") else ""
	if column == "date":
		date = (sees_cost and row.get("cost_date")) or row.get("btc_date") or row.get("btb_date")
		return frappe.utils.formatdate(date, DATE_FORMAT) if date else ""
	if column == "supplier":
		sheet = table.get("supplier") or table.get("supplier_text")
		return row.get("cost_supplier") or row.get("list_supplier") or sheet or ""
	return row.get("note") or ""


# --- the discounts ----------------------------------------------------------------------------


def discount_changes(doc) -> list[dict]:
	"""The prices of a table that follow its discounts, as the discounts now say: list price less
	the discount, rounded as the table says (else as the item's price category). Only prices whose
	tick is on, of items that have a list price, and only those that differ."""
	keys = [key for key, (_field, calc, _value) in DISCOUNTS.items() if doc.get(calc)]
	codes = list({r.item_code for r in doc.items})
	if not keys or not codes:
		return []
	items = {i.name: i for i in frappe.get_all("Item", filters={"name": ("in", codes)}, fields=ITEM_FIELDS)}
	on_date = getdate(today())
	price_rows = price_list_api._price_rows(codes, on_date)
	out = []
	for r in doc.items:
		item = items.get(r.item_code)
		if not item:
			continue
		supplier = r.supplier or doc.supplier
		line = price_list_api.build_row(item, price_rows, on_date, True, supplier=supplier)
		if not line.get("list_price"):
			continue
		step = flt(doc.round_to) or prices.rounding_step(line.get("category"))
		for key in keys:
			field, _calc, value = DISCOUNTS[key]
			new = prices.round_price(flt(line["list_price"]) * (1 - flt(doc.get(field))), step)
			old = line.get(value)
			if old is not None and prices._same(old, new):
				continue
			out.append(
				{
					"item_code": item.name,
					"description": r.description or item.sp_name_ar or item.item_name,
					"key": key,
					"old": old,
					"new": new,
					"supplier": line.get("cost_supplier") or supplier or item.sp_main_supplier,
				}
			)
	return out


@frappe.whitelist(methods=["POST"])
def set_discounts(
	table: str,
	discounts: str,
	discount_date: str | None = None,
	reason: str | None = None,
	save: int = 0,
) -> dict:
	"""Change a table's discounts on the list price, given in percent ({"btc": 25, "btb": 28,
	"cost": 33}), and its discount date. The prices worked out from the list price follow.
	Without save nothing is written: it returns the prices that would change, to be checked first."""
	doc = frappe.get_doc(TABLE, table)
	doc.check_permission("write")
	if not can_see_cost():
		frappe.throw(_("Only users who see the cost change a table's discounts."), frappe.PermissionError)
	wanted = frappe.parse_json(discounts) or {}
	for key, (field, _calc, _value) in DISCOUNTS.items():
		if wanted.get(key) is not None and wanted.get(key) != "":
			doc.set(field, flt(wanted[key]) / prices.PCT)
	if discount_date:
		doc.discount_date = discount_date
	changes = discount_changes(doc)
	if cint(save):
		if changes:
			frappe.has_permission("Item Price", "write", throw=True)
		doc.save()
		why = (reason or "").strip() or _("The table's discount changed.")
		for c in changes:
			prices.set_price(
				c["item_code"],
				c["key"],
				c["new"],
				supplier=c["supplier"],
				price_date=doc.discount_date,
				reason=why,
			)
	return {"changes": changes}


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


def _seed_items(spec: dict) -> list[dict]:
	"""A table's rows from the seed. An item the sheet repeats for one supplier (a row per offer)
	is kept once, where it last shows: the newest at the bottom (Eng. Mohamed, 12-12-2026)."""
	rows = {}
	for code, row_supplier, note, *sheet in spec["items"]:
		if not frappe.db.exists("Item", code):
			continue
		differs = row_supplier and row_supplier != spec.get("supplier")
		own = _supplier(row_supplier) if differs else None
		description, specs = [*sheet, None, None][:2]
		key = (code, own or "")
		rows.pop(key, None)  # a later row of the same item and supplier moves it down
		rows[key] = {
			"item_code": code,
			"supplier": own,
			"note": note or None,
			"description": description or None,
			"specs": specs or None,
		}
	return list(rows.values())


def _seed_table(tab: str, order: int, spec: dict) -> None:
	rule = spec.get("rule") or {}
	calc = spec.get("calc") or {}
	frappe.get_doc(
		{
			"doctype": TABLE,
			"title": spec["title"],
			"tab": tab,
			"sort_order": order,
			"pinned": cint(spec.get("pinned")),
			"supplier": _supplier(spec.get("supplier")),
			"supplier_text": spec.get("supplier"),
			"discount_pct": flt(spec.get("discount_pct")),
			"discount_date": spec.get("discount_date"),
			"rule_btc": rule.get("btc"),
			"rule_btb": rule.get("btb"),
			"rule_p1": rule.get("p1"),
			"rule_list": rule.get("list"),
			"calc_btc": cint(calc.get("btc")),
			"calc_btb": cint(calc.get("btb")),
			"calc_p1": cint(calc.get("p1")),
			"round_to": flt(spec.get("round_to")),
			"spec_columns": spec.get("spec_columns"),
			"notes": spec.get("notes"),
			"items": _seed_items(spec),
		}
	).insert(ignore_permissions=True)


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
			_seed_table(tab["name"], table_order, spec)
			made += 1
	return made


def _seed_tab(name: str) -> dict | None:
	return next((t for t in frappe.get_file_json(SEED_FILE)["tabs"] if t["name"] == name), None)


def reseed_tab(name: str) -> int:
	"""Make one tab's tables again from the seed (its tables and rows; prices are not touched).
	Returns how many tables were made."""
	tab = _seed_tab(name)
	if not tab or not frappe.db.exists(TAB, name):
		return 0
	for table in frappe.get_all(TABLE, filters={"tab": name}, pluck="name"):
		frappe.delete_doc(TABLE, table, ignore_permissions=True, force=True)
	for order, spec in enumerate(tab["tables"], start=1):
		_seed_table(name, order, spec)
	return len(tab["tables"])


def sheet_prices(name: str) -> int:
	"""A tab's Smart Power prices (P1) from the sheet, where the sheet's newest offer of an item
	from a supplier is newer than the price on the system: that price, dated as the sheet dates
	it. Returns how many prices changed."""
	tab = _seed_tab(name)
	if not tab:
		return 0
	changed = 0
	for spec in tab["tables"]:
		for code, row_supplier, _note, *sheet in spec["items"]:
			newest = [*sheet, None, None, None][2]
			supplier = _supplier(row_supplier or spec.get("supplier"))
			if not newest or not supplier or not frappe.db.exists("Item", code):
				continue
			price_date, rate = getdate(newest[0]), flt(newest[1])
			now = prices.latest_price(code, prices.COST, supplier=supplier)
			if now and getdate(now.date) >= price_date:  # the system has it, or something newer
				continue
			_name, did = prices.set_price(
				code,
				prices.COST,
				rate,
				supplier=supplier,
				price_date=price_date,
				reason=_("The newest offer in the Drive price list"),
			)
			changed += cint(did)
	return changed


# --- the sheet's items the system had not (Eng. Mohamed, 12-12-2026) -------------------------

NAME_LENGTH = 140  # sp-allow-number: a name field's length in the database (the description has it all)


def make_sheet_items() -> list[str]:
	"""The Drive sheet's items the system has not yet (the seed's new_items), each with its code,
	group, unit, brand and supplier, and the sheet's customer, companies and list prices.
	Returns the codes made."""
	made = []
	for spec in frappe.get_file_json(SEED_FILE).get("new_items") or []:
		code = spec["code"]
		if frappe.db.exists("Item", code):
			continue
		brand = spec.get("brand")
		if brand and not frappe.db.exists("Brand", brand):
			frappe.get_doc({"doctype": "Brand", "brand": brand}).insert(ignore_permissions=True)
		supplier = _supplier(spec.get("supplier"))
		name = spec["name"]
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": code,
				"item_name": name[:NAME_LENGTH],
				"sp_name_ar": name[:NAME_LENGTH],
				"description": name,
				"item_group": spec["group"],
				"stock_uom": spec["uom"],
				"brand": brand,
				"sp_model": spec.get("model"),
				"sp_price_age_category": spec.get("category"),
				"sp_main_supplier": supplier,
				"sp_watt": flt(spec.get("watt")),
				"sp_hp": flt(spec.get("hp")),
			}
		).insert(ignore_permissions=True)
		_sheet_item_prices(code, spec.get("prices") or {}, supplier)
		made.append(code)
	return made


def _sheet_item_prices(code: str, sheet: dict, supplier: str | None) -> None:
	"""A new item's sale and list prices as the sheet has them (its Smart Power price comes with
	the tab's, from sheet_prices)."""
	price_date = sheet.get("date") or today()
	for key in (prices.BTC, prices.BTB, prices.LIST):
		rate = flt(sheet.get(key))
		if rate <= 0 or (key in prices.COST_SIDE and not supplier):
			continue
		prices.set_price(code, key, rate, supplier=supplier, price_date=price_date)


def _table_of(tab: str, order: int, title: str) -> str | None:
	"""The system's table a seed table was made as: by its title, and by its place when the tab
	has more than one of that title."""
	found = frappe.get_all(TABLE, filters={"tab": tab, "title": title}, fields=["name", "sort_order"])
	if len(found) == 1:
		return found[0].name
	return next((t.name for t in found if t.sort_order == order), None)


def add_sheet_rows(name: str) -> int:
	"""A tab's tables take the rows of the sheet's items they lacked (the items just made, and those
	the system had under another spelling), each where the sheet has it. A row someone removed
	from a table is not brought back. Returns how many rows were added."""
	data = frappe.get_file_json(SEED_FILE)
	tab = next((t for t in data["tabs"] if t["name"] == name), None)
	if not tab or not frappe.db.exists(TAB, name):
		return 0
	wanted = {i["code"] for i in data.get("new_items") or []} | set(data.get("linked_items") or [])
	added = 0
	for order, spec in enumerate(tab["tables"], start=1):
		table = _table_of(name, order, spec["title"])
		if table:
			added += _add_rows(frappe.get_doc(TABLE, table), _seed_items(spec), wanted)
	return added


def _add_rows(doc, sheet_rows: list[dict], wanted: set) -> int:
	def key(row) -> tuple:
		return (row.get("item_code"), row.get("supplier") or "")

	rows = list(doc.items)
	have = {key(r): r for r in rows}
	after = None  # the row the next new one goes under: the sheet row before it
	added = 0
	for row in sheet_rows:
		if key(row) in have:
			after = have[key(row)]
			continue
		if row["item_code"] not in wanted:
			continue
		new = doc.append("items", row)
		doc.items.remove(new)
		rows.insert(rows.index(after) + 1 if after else 0, new)
		have[key(row)] = after = new
		added += 1
	if added:
		doc.items = rows
		for idx, row in enumerate(rows, start=1):
			row.idx = idx
		doc.save(ignore_permissions=True)
	return added
