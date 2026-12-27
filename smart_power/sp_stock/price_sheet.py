"""Reads the Drive price list «لستة اسعار سمارت باور.xlsx» as it is laid out (Eng. Mohamed, 26-12-2026).

    read_book(content) -> [{tab, tables: [{title, rule, spec_columns, rows: [...]}]}]

No database here: the workbook in, plain values out. sp_stock/price_sync.py compares it with the
system. A tab holds tables one under another, each with its own columns, so nothing goes by a cell's
address: a table starts at a row that names the prices («سعر سمارت باور», «سعر العميل» …), its title
is the last row above it with one cell filled, or the name column's own heading when it says more than
«البيان», and the small numbers right under the heading are its discounts on the list price.
"""

import re
from datetime import date, datetime, timedelta
from io import BytesIO

from smart_power.sp_quotes.outside_sheet import UnreadableSheet, number, text

SKIP = ("جدول الكابلات", "جدول المواسير", "قطع غيار طلمبات")  # design tables, not prices
MAX_COLUMNS = 60  # sp-allow-number: the cells read of a row
LIST, P1, BTB, BTC = "list", "p1", "btb", "btc"
PRICES = (LIST, P1, BTB, BTC)
HEAD = re.compile(r"سعر|^الوحد|تاريخ|المورد|^البيان|البند|DESCRIPTION|^MODEL|^Price|^PRICE")
HEAD_PRICE = re.compile("سمارت باور|عميل|السعر")
HEAD_CELLS = 4  # sp-allow-number: how many of these words make a row a heading
NAME = re.compile("البيان|البند|DESCRIPTION|قدرة|^الطلمبة")
PLAIN_NAME = re.compile(r"^(البيان|البند|DESCRIPTION)\s*$")
HEAD_TITLE = re.compile(r"^(?:البيان|البند|DESCRIPTION)\s*\(\s*(.+?)\s*\)$")
TITLE_HEAD = re.compile(r"^\(\s*(.+?)\s*\)\s*(?:البيان|البند)$")
LONG_TITLE = 15  # sp-allow-number: a name heading longer than this is the table's title
RULE_ROWS = 2  # sp-allow-number: how far under a heading its discounts are looked for
FIRST_DAY, LAST_DAY = 40000, 60000  # sp-allow-number: Excel's day numbers of 2009 and 2064
EXCEL_START = date(1899, 12, 30)  # sp-allow-number: day 0 of Excel's calendar
WRITTEN_DATE = re.compile(r"(\d{1,2})\s*[-/.]\s*(\d{1,2})\s*[-/.]\s*(\d{4})")
NUMBERING = ("NO", "No", "No.", "م")


def day(value) -> str | None:
	"""A cell's date as yyyy-mm-dd: a date, Excel's day number, or one written day first."""
	if isinstance(value, datetime | date):
		return value.strftime("%Y-%m-%d")
	n = number(value)
	if n is not None:
		return str(EXCEL_START + timedelta(days=int(n))) if FIRST_DAY < n < LAST_DAY else None
	found = WRITTEN_DATE.search(text(value))
	if not found:
		return None
	try:
		d, m, y = (int(part) for part in found.groups())
		return str(date(y, m, d))
	except ValueError:
		return None


def shown(value) -> str:
	"""A spec as it is written on the list: a number to two places, a text as it is."""
	n = number(value)
	return text(value) if n is None else f"{round(n, 2):g}"  # sp-allow-number: decimals shown


def read_book(content: bytes) -> list[dict]:
	from openpyxl import load_workbook

	try:
		book = load_workbook(BytesIO(content), read_only=True, data_only=True)
	except Exception as e:
		raise UnreadableSheet(str(e)) from e
	try:
		out = []
		for sheet in book.worksheets:
			name = sheet.title.strip()
			if name in SKIP or sheet.sheet_state != "visible":
				continue
			sheet.reset_dimensions()
			rows = sheet.iter_rows(max_col=MAX_COLUMNS, values_only=True)
			tables = read_tab([list(row) for row in rows])
			if tables:
				out.append({"tab": name, "tables": tables})
		return out
	finally:
		book.close()


def head_columns(cells: list) -> dict | None:
	"""{what: column} when this row is a table's heading, else None."""
	heads = [(i, text(v)) for i, v in enumerate(cells) if text(v) and number(v) is None]
	if sum(bool(HEAD.search(h)) for _i, h in heads) < HEAD_CELLS:
		return None
	if not any(HEAD_PRICE.search(h) for _i, h in heads):
		return None
	at, priced = {}, False
	for i, h in heads:
		if "نسبة" in h:
			continue
		if "name" not in at and h not in NUMBERING and (NAME.search(h) or i == 0):
			at["name"] = i
		if h == "MODEL":
			at["model"] = i
		if h.startswith("الوحد"):
			at["unit"] = i
		if "ملاحظ" in h:
			at["note"] = i
		if "سمارت باور" in h and P1 not in at:
			at[P1], priced = i, True
		elif "عميل" in h and BTC not in at:
			at[BTC], priced = i, True
		elif "شركات" in h and BTB not in at:
			at[BTB] = i
		elif (("اللستة" in h and "تاريخ" not in h) or h.lower() == "price") and LIST not in at:
			at[LIST] = i
		elif h == "السعر" and P1 not in at:
			at[P1], priced = i, True
		elif "تاريخ" in h and "اللستة" not in h and "date" not in at:
			at["date"] = i
		elif "المورد" in h and "supplier" not in at:
			at["supplier"] = i
	if not priced:
		return None
	at.setdefault("name", 0)
	return at


def spec_positions(cells: list, at: dict) -> list[int]:
	"""The columns of the item's specs: between its name and the first price, and between the last
	known column and the notes; the profit percents are the sheet's working, not specs."""
	taken = set(at.values())
	first = min(at[k] for k in PRICES if k in at)
	out = [i for i in range(at["name"] + 1, first) if i not in taken]
	if "note" in at:
		last = max(at[k] for k in (*PRICES, "date", "supplier") if k in at)
		out += [
			i for i in range(last + 1, at["note"]) if i not in taken and "نسبة" not in text(_cell(cells, i))
		]
	return out


def _cell(cells: list, i: int | None):
	return cells[i] if i is not None and i < len(cells) else None


def read_tab(rows: list[list]) -> list[dict]:
	"""The tables of a tab, each with its priced rows."""
	tables, table, title, under = [], None, "", 0
	for row_no, cells in enumerate(rows, start=1):
		filled = [v for v in cells if text(v)]
		if not filled:
			continue
		at = head_columns(cells)
		if at:
			own = text(cells[at["name"]])
			if "(" in own or "بطارية" in own or (len(own) > LONG_TITLE and not PLAIN_NAME.match(own)):
				title = own
			specs = spec_positions(cells, at)
			table = {"title": title, "at": at, "specs": specs, "rule": {}, "rows": []}
			table["head"] = [[_cell(cells, i) for i in specs]]
			tables.append(table)
			title, under = "", RULE_ROWS
			continue
		alone = text(filled[0]) if len(filled) == 1 and number(filled[0]) is None else ""
		if not table:
			title = alone or title
			continue
		if _read_row(table, row_no, cells):
			under = 0
			continue
		if not table["rows"]:
			specs = [_cell(cells, i) for i in table["specs"]]
			if any(text(v) for v in specs):
				table["head"].append(specs)
			if under and _read_rule(table, cells):
				under = 0
				continue
		if alone:
			if not table["rows"] and not table["title"]:
				table["title"] = alone
			else:
				title = alone
		under = max(under - 1, 0)
	return [_finish(t) for t in tables if t["rows"]]


def _read_row(table: dict, row_no: int, cells: list) -> bool:
	"""Adds the line to the table when it is an item: a name, and a price above one pound."""
	at = table["at"]
	name = text(cells[at["name"]])
	price = {k: number(_cell(cells, at[k])) for k in PRICES if k in at}
	if not name or number(name) is not None or not any(v and v > 1 for v in price.values()):
		return False
	table["rows"].append(
		{
			"row": row_no,
			"name": name,
			"model": text(_cell(cells, at.get("model"))),
			"unit": text(_cell(cells, at.get("unit"))),
			"supplier": text(_cell(cells, at.get("supplier"))),
			"note": text(_cell(cells, at.get("note"))),
			"date": day(_cell(cells, at.get("date"))) or day(table["title"]),
			"prices": {k: v for k, v in price.items() if v and v > 0},
			"specs": [_cell(cells, i) for i in table["specs"]],
		}
	)
	return True


def _read_rule(table: dict, cells: list) -> bool:
	"""The discounts under the heading (0.25  0.28  0.33), each under its price."""
	found = {k: number(_cell(cells, table["at"][k])) for k in PRICES if k in table["at"]}
	found = {k: v for k, v in found.items() if v is not None and abs(v) < 1}
	if len(found) < 2:  # sp-allow-number: one number alone is not a rule
		return False
	table["rule"] = found
	return True


def _title(title: str) -> str:
	"""«DESCRIPTION (Hybrid inverter)», «(مواسير) البيان» → what is in the brackets."""
	found = HEAD_TITLE.match(title) or TITLE_HEAD.match(title)
	return found[1] if found else title


def _finish(table: dict) -> dict:
	"""The specs as one line a row: empty columns and row numbers left out, a word merged over the
	rows shown on each, an efficiency as a percent."""
	rows, head = table["rows"], table["head"]
	keep, percent = [], set()
	for k in range(len(table["specs"])):
		values = [r["specs"][k] for r in rows if text(r["specs"][k])]
		names = [text(line[k]) for line in head if text(line[k])]
		if len(values) == 1 and len(rows) > 1 and number(values[0]) is None:
			for r in rows:
				r["specs"][k] = values[0]
		if (values or names) and not any(n in NUMBERING for n in names):
			keep.append(k)
		if any("Efficiency" in n or "كفاءة" in n for n in names):
			percent.add(k)

	def spec(value, k) -> str:
		n = number(value)
		if k in percent and n and 0 < n <= 1:
			return f"{round(n * 100, 1):g}%"
		return shown(value)

	for r in rows:
		r["specs"] = " | ".join(spec(r["specs"][k], k) for k in keep)
	lines = [" | ".join(shown(line[k]) for k in keep) for line in head]
	return {
		"title": _title(table["title"]) or rows[0]["supplier"] or rows[0]["name"],
		"rule": table["rule"],
		"spec_columns": "\n".join(line for line in lines if line.strip(" |")),
		"rows": rows,
	}
