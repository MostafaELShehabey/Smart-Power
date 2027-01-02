"""A full copy of the price list for the admin's laptop (Eng. Mohamed, 1-1-2027): one workbook named
with its date and time, a sheet for each tab in its order, each with its tables, all four prices, the
discounts, the dates, the suppliers and the notes, as they stand at that minute. Its first sheet says
when it was taken and what is in it. Nothing is kept in the system.
"""

import base64
import re
from io import BytesIO

import frappe
from frappe import _
from frappe.utils import getdate, now_datetime

from smart_power.sp_core.library import is_admin
from smart_power.sp_stock import price_book as book

NAVY, ORANGE, WHITE, LINE = "1F4678", "F2A23A", "FFFFFF", "BFC7D1"
FONT = "Calibri"
TEXT_SIZE, TITLE_SIZE = 11, 14  # sp-allow-number: points
SHEET_NAME = 31  # sp-allow-number: the letters Excel allows in a sheet's name
NOT_IN_A_NAME = re.compile(r"[\[\]:*?/\\]")
# the headings as the Drive sheet writes them: the system reads such a sheet (price_sheet.py)
NO, NAME, MODEL, UNIT = "م", "البيان", "MODEL", "الوحدة"
PRICES = (
	("سعر العميل", "btc", "rule_btc"),
	("سعر الشركات", "btb", "rule_btb"),
	("سعر سمارت باور", "cost", "rule_p1"),
	("سعر اللستة", "list_price", "rule_list"),
)
NAME_COLUMN = 2  # sp-allow-number: after the row numbers
LAST = ("التاريخ", "المورد", "ملاحظات")
WIDTHS = {NO: 6, NAME: 58, MODEL: 20, UNIT: 10, "المورد": 24, "ملاحظات": 44}  # sp-allow-number: letters
WIDTH, WIDEST = 14, 60  # sp-allow-number: any other column's, in letters
DATE, WHOLE, PARTS, PERCENT = "dd-mm-yyyy", "#,##0", "#,##0.00", "0.0%"


@frappe.whitelist(methods=["POST"])
def full_copy() -> dict:
	if not is_admin():
		frappe.throw(_("Only the admin takes a full copy of the price list."), frappe.PermissionError)
	from smart_power.sp_sales.case_archive import _stamp

	tabs = [book.get_tab(tab["name"]) for tab in book.get_tabs()["tabs"]]
	stamp = _stamp(now_datetime())
	return {
		"file_name": "لستة اسعار سمارت باور - {0}.xlsx".format(stamp),
		"content": base64.b64encode(workbook(tabs, stamp)).decode(),
		"tabs": len(tabs),
		"items": sum(len(t["rows"]) for tab in tabs for t in tab["tables"]),
	}


def workbook(tabs: list[dict], stamp: str) -> bytes:
	"""tabs: as price_book.get_tab gives them."""
	from openpyxl import Workbook

	out = Workbook()
	first = out.active
	first.title = "بيانات النسخة"
	names = {first.title}
	listed = []
	for tab in tabs:
		sheet = out.create_sheet(_sheet_name(tab["tab"], names))
		_write_tab(sheet, tab["tables"])
		listed.append(
			(tab["tab"], sheet.title, len(tab["tables"]), sum(len(t["rows"]) for t in tab["tables"]))
		)
	_write_first(first, stamp, listed)
	for sheet in out.worksheets:
		sheet.sheet_view.rightToLeft = True
		sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
		sheet.page_setup.orientation = "landscape"
		sheet.sheet_properties.pageSetUpPr.fitToPage = True
		sheet.page_setup.fitToHeight = 0
	content = BytesIO()
	out.save(content)
	return content.getvalue()


def _sheet_name(tab: str, names: set) -> str:
	"""A name Excel takes, and no other sheet has."""
	plain = NOT_IN_A_NAME.sub(" ", tab).strip()[:SHEET_NAME] or "تاب"
	name, n = plain, 1
	while name.lower() in {other.lower() for other in names}:
		n += 1
		name = f"{plain[: SHEET_NAME - len(str(n)) - 1]} {n}"
	names.add(name)
	return name


def _put(sheet, row: int, column: int, value, *, fill=None, size=TEXT_SIZE, shape=None, name=False):
	from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

	cell = sheet.cell(row, column, value)
	if isinstance(value, str):
		cell.data_type = "s"  # a text that begins with «=» is no formula
	cell.font = Font(name=FONT, bold=True, size=size, color=WHITE if fill == NAVY else NAVY)
	cell.alignment = Alignment(horizontal="right" if name else "center", vertical="center", wrap_text=True)
	side = Side(style="thin", color=LINE)
	cell.border = Border(left=side, right=side, top=side, bottom=side)
	if fill:
		cell.fill = PatternFill("solid", start_color=fill)
	if shape:
		cell.number_format = shape
	return cell


def _band(sheet, row: int, width: int, text: str, **style) -> None:
	_put(sheet, row, 1, text, **style)
	if width > 1:
		sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=width)


def _write_first(sheet, stamp: str, listed: list) -> None:
	heads = ("التاب", "عدد الجداول", "عدد البنود")
	_band(sheet, 1, len(heads), "لستة اسعار سمارت باور", fill=NAVY, size=TITLE_SIZE)
	_band(sheet, 2, len(heads), f"نسخة كاملة بتاريخ {stamp}")  # sp-allow-number: the second row
	row = 3  # sp-allow-number: under the two titles
	for column, head in enumerate(heads, 1):
		_put(sheet, row, column, head, fill=ORANGE)
	for tab, name, tables, items in listed:
		row += 1
		for column, value in enumerate((tab, tables, items), 1):
			_put(sheet, row, column, value, name=column == 1)
		quoted = name.replace("'", "''")
		sheet.cell(row, 1).hyperlink = f"#'{quoted}'!A1"
	for letter, width in zip("ABC", (WIDTHS[NAME], WIDTH, WIDTH), strict=True):
		sheet.column_dimensions[letter].width = width


def _write_tab(sheet, tables: list[dict]) -> None:
	widths, row = {}, 1
	for table in tables:
		row = _write_table(sheet, row, table, widths) + 2  # sp-allow-number: an empty row between tables
	from openpyxl.utils import get_column_letter

	for column, width in widths.items():
		sheet.column_dimensions[get_column_letter(column)].width = min(width, WIDEST)


def _write_table(sheet, row: int, table: dict, widths: dict) -> int:
	"""The table from this row; returns its last row."""
	specs = book.spec_lines(table.get("spec_columns"))
	n = max([len(line) for line in specs] + [0])
	specs = [book._width(line, n) for line in specs]
	heads = [NO, NAME, MODEL, UNIT, *(specs[0] if specs else []), *(p[0] for p in PRICES), *LAST]
	_band(sheet, row, len(heads), table["title"], fill=NAVY, size=TITLE_SIZE)
	row += 1
	for column, head in enumerate(heads, 1):
		_put(sheet, row, column, head, fill=ORANGE)
		widths[column] = max(widths.get(column, 0), WIDTHS.get(head, WIDTH))
	before_specs = heads.index(UNIT) + 1
	for line in specs[1:]:
		row += 1
		for column, text in enumerate(line, before_specs + 1):
			_put(sheet, row, column, text, fill=ORANGE)
	rules = [table.get(rule) for _head, _key, rule in PRICES]
	if any(rules):  # the discounts off the list price, under their prices
		row += 1
		for column, rule in enumerate(rules, before_specs + n + 1):
			_put(sheet, row, column, rule or None, shape=PERCENT)
	shape = PARTS if book._decimals(r.get(key) for r in table["rows"] for _h, key, _r in PRICES) else WHOLE
	for number, item in enumerate(table["rows"], 1):
		row += 1
		_write_item(sheet, row, number, item, table, n, shape)
	if table.get("notes"):
		row += 1
		_band(sheet, row, len(heads), table["notes"], name=True)
	return row


def _write_item(sheet, row: int, number: int, item: dict, table: dict, n: int, shape: str) -> None:
	date = item.get("cost_date") or item.get("btc_date") or item.get("btb_date") or item.get("list_date")
	values = [
		(number, None),
		(item.get("description") or item.get("sp_name_ar") or item.get("item_name"), None),
		(item.get("model"), None),
		(book._extra(item, "unit", True, table), None),
		*((text, None) for text in book._row_specs(item.get("specs"), n)),
		*((item.get(key), shape) for _head, key, _rule in PRICES),
		(getdate(date) if date else None, DATE),
		(book._extra(item, "supplier", True, table), None),
		(item.get("note"), None),
	]
	for column, (value, its_shape) in enumerate(values, 1):
		_put(sheet, row, column, value or None, shape=its_shape, name=column == NAME_COLUMN)
