"""Reads a price analysis sheet made outside the system (Eng. Mohamed, 24-12-2026).

    read_book(content) -> {tables, header, title}

No database here: the workbook in, plain values out. sp_quotes/outside_quote.py makes the quote.

The sheets are not all alike, so nothing goes by a cell's address. A table is found by the names in
its heading row: the item, the quantity, the unit's cost and the unit's sale price («تحليل السعر»
holds them side by side). Its lines are the rows under it with a quantity and a sale price; a total,
a price a kilowatt or an empty line is not one. «عرض بديل» is an alternative the customer may pick,
kept out of the total. The customer's data is found by its label anywhere in the workbook, the
table's own sheet first.
"""

import re
from io import BytesIO

from smart_power.sp_core.search_key import normalize

MAX_ROWS, MAX_COLUMNS = 400, 40  # sp-allow-number: the cells read of a sheet
LABEL_CELLS = 200  # sp-allow-number: the longest text the customer's data is looked for in
TITLE_ROWS = 3  # sp-allow-number: a sheet's title is at its top
MONEY = 2  # sp-allow-number: amounts to the piastre
ENERGY, PUMP = "الطاقة", "الغاطس"  # the sections of the pump template
SUM_WORDS = (
	"اجمالي",
	"الاجمالي",
	"سعر الكيلو",
	"مراجعه",
	"فرق ",
	"الفرق",
	"نسبه",
	"ملحوظ",
	"المجموع",
	"الربح",
)
# «الإجمالي», «الإجمالي الكلي»; «إجمالي محطة …» is a part's, «الإجمالي في عرض …» another quote's
GRAND = re.compile(r"الاجمالي(?! (في|ب))(?!.*في حاله)")
PART = "اجمالي "
ADJUST = ("تعديل", "خصم", "تقريب")  # a sum alone, up or down, that the total holds
# 5-1, 5-2 …: what the lump line 5 is made of, counted in it already
PART_OF_A_LINE = re.compile(r"(\d+)\s*-\s*\d+")
APART = ("عرض بديل", "العرض البديل", "بند اختياري", "بنود اختياري", "عرض منفصل")
LABELS = {
	"customer_name": ("اسم العميل", "العميل"),
	"mobile": (
		"رقم الموبايل",
		"رقم الموبيل",
		"رقم موبايل",
		"رقم موبيل",
		"رقم التليفون",
		"موبايل",
		"الموبايل",
		"التليفون",
	),
	"location": ("الموقع",),
	"date": ("التاريخ",),
}
# every label of the sheets' heads: the value of one is never another label
OTHER_LABELS = ("عمق", "وش المياه", "طريقه الري", "مصدر المياه", "قدره", "عدد", "المسافه", "الطول", "الالواح")
# where one cell holds more than one: «التاريخ: … | الموقع: …», «الحاج … رقم التليفون: …»
NEXT_LABEL = re.compile(
	r"\s*\|\s*|\s+(?=(?:اسم العميل|رقم ال\w+|رقم \w+|الموبايل|التليفون|الموقع|"
	r"التاريخ|مصدر المياه|عمق|طريقة الري|وش المياه)[^:|]{0,20}:)"
)
INVISIBLE = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069]")  # the marks that turn a date's direction
# «السيد / …» is the customer, beside «اسم العميل» or with no label
SIR = re.compile(r"(السيد|الساده|السادة)\s*/\s*")


class UnreadableSheet(Exception):
	"""Not a workbook this can read: an old .xls, a password, a damaged file."""


def key(value) -> str:
	"""A cell's text in one spelling, for finding a heading or a label."""
	return normalize(str(value)).strip(" :/-–") if value is not None else ""  # noqa: RUF001


def number(value) -> float | None:
	"""A cell's number, or None: a number typed as text counts, a text with a number in it does not."""
	if isinstance(value, bool) or value is None:
		return None
	if isinstance(value, int | float):
		return float(value)
	text = str(value).replace(",", "").replace("٬", "").strip()
	return float(text) if re.fullmatch(r"-?\d+(\.\d+)?", text) else None


def text(value) -> str:
	return re.sub(r"\s+", " ", str(value)).strip() if value is not None else ""


def item_key(value) -> str:
	"""An item's name as it is compared with the price list's: one spelling, letters and numbers
	only, so a space or a dash more or less does not make another item."""
	return " ".join(re.findall(r"[^\W_]+", normalize(str(value or ""))))


def grids(content: bytes) -> list[tuple[str, list[list]]]:
	"""The visible sheets: (name, rows of values), the values Excel saved for the formulas."""
	from openpyxl import load_workbook

	try:
		book = load_workbook(BytesIO(content), read_only=True, data_only=True)
	except Exception as e:
		raise UnreadableSheet(str(e)) from e
	try:
		out = []
		for sheet in book.worksheets:
			if sheet.sheet_state != "visible":
				continue
			sheet.reset_dimensions()  # some programs write a wrong size, and rows would be missed
			rows = sheet.iter_rows(max_row=MAX_ROWS, max_col=MAX_COLUMNS, values_only=True)
			out.append((sheet.title.strip(), [list(row) for row in rows]))
		return out
	finally:
		book.close()


# --- the tables ----------------------------------------------------------------------------------


def head_columns(row: list) -> dict | None:
	"""The columns of a price analysis table when this row is its heading, else None."""
	heads = [(i, key(v)) for i, v in enumerate(row) if isinstance(v, str) and v.strip()]
	columns = {}

	def first(name: str, test) -> None:
		found = next((i for i, h in heads if test(h) and i not in columns.values()), None)
		if found is not None:
			columns[name] = found

	first("item", lambda h: h.startswith(("البند", "البنود", "البيان", "بيان", "الصنف")))
	first("unit", lambda h: h.startswith("الوحده"))
	first("qty", lambda h: h.startswith(("الكميه", "العدد")))
	first("cost", lambda h: ("تكلفه" in h or h.startswith("سعر سمارت باور")) and "اجمالي" not in h)
	# the unit's price, not the kilo's: a chassis part is weighed, and sold by the piece
	first("rate", lambda h: h.startswith(("سعر بيع الوحده", "سعر البيع", "سعر العميل")))
	if not {"item", "qty", "cost", "rate"} <= set(columns):
		return None
	first("amount", lambda h: h.startswith("اجمالي") and "بيع" in h)
	first("cost_amount", lambda h: h.startswith("اجمالي") and "تكلفه" in h)
	# two columns both named «الاجمالي»: each is the total of the price just before it
	plain = [i for i, h in heads if h in ("الاجمالي", "اجمالي") and i not in columns.values()]
	for name, price in (("cost_amount", "cost"), ("amount", "rate")):
		if name not in columns:
			after = [i for i in plain if i > columns[price]]
			prices = (columns["cost"], columns["rate"])
			between = [c for c in prices if after and columns[price] < c < after[0]]
			if after and not between:
				columns[name] = after[0]
	return columns


def section_of(heading: str) -> str | None:
	"""A pump station's part by its heading: the solar plant, or the pump and the well."""
	k = key(heading)
	if "طاقه" in k or "المحطه" in k:
		return ENERGY
	return PUMP if any(w in k for w in ("موتور", "طلمبه", "غاطس", "البئر")) else None


def read_table(rows: list[list], at: int, columns: dict) -> dict:
	"""The table whose heading is the row `at`: its lines, its alternatives and its total."""

	def cell(row, name):
		i = columns.get(name)
		return row[i] if i is not None and i < len(row) else None

	lines, alternatives, broken, section = [], [], [], None
	parts, grand, unnamed, adjust = [], None, None, 0
	numbers, last, restarted = set(), 0, False
	apart = False  # under the grand total: what the quote leaves out
	for row in rows[at + 1 :]:
		if head_columns(row):
			break  # the next table of the sheet
		name = text(cell(row, "item"))
		qty, cost, rate = (number(cell(row, n)) for n in ("qty", "cost", "rate"))
		amount, cost_amount = number(cell(row, "amount")), number(cell(row, "cost_amount"))
		k = key(name)
		if not name:
			if lines and amount and not apart:
				unnamed = amount  # a total with no word beside it
			continue
		# the line's number is before its name, under «م» or under no heading at all
		place = next((text(v) for v in row[: columns["item"]] if text(v)), "")
		part = PART_OF_A_LINE.fullmatch(place)
		if part and part[1] in numbers:
			continue
		if place.isdigit():
			if int(place) <= last:
				# numbered from the start again: a second part, and a sum with no word is that part's alone
				numbers, restarted = set(), True
			last = int(place)
		numbers.add(place)
		if k.startswith(SUM_WORDS):
			if not apart and not alternatives and amount:
				if GRAND.match(k):
					grand, apart = amount, True
				elif k.startswith(PART):
					parts.append(amount)
			continue
		if not apart and any(text(cell(row, n)).startswith("#") for n in ("qty", "cost", "rate")):
			# an Excel error (#N/A, #REF!) where a number should be: said, never passed over
			broken.append(name)
			continue
		if qty is None and rate is None:
			if amount:
				adjust += amount if k.startswith(ADJUST) and not apart else 0
				continue
			apart = apart or any(w in k for w in APART)
			section = section_of(name) or section
			continue
		if not qty or qty < 0 or rate is None:
			continue
		line = {
			"item_name": name,
			"unit": text(cell(row, "unit")),
			"qty": qty,
			"cost": cost or 0,
			"rate": rate,
			# the sheet's own total of the line: it may be rounded to the ten
			"amount": round(rate * qty if amount is None else amount, MONEY),
			"cost_amount": round((cost or 0) * qty if cost_amount is None else cost_amount, MONEY),
			"section": section,
		}
		if apart or k.startswith(APART):
			line["item_name"] = text(name.split(":", 1)[-1])
			alternatives.append(line)
		elif line["amount"] or line["cost_amount"]:
			lines.append(line)
	total = round(sum(line["amount"] for line in lines) + adjust, MONEY)
	return {
		"lines": lines,
		"alternatives": alternatives,
		"broken": broken,
		"total": total,
		"cost": round(sum(line["cost_amount"] for line in lines), MONEY),
		"printed_total": grand or (round(sum(parts), MONEY) if parts else None if restarted else unnamed),
	}


# --- the customer --------------------------------------------------------------------------------


def _is_label(value) -> bool:
	k = key(value)
	names = [n for group in LABELS.values() for n in group]
	return isinstance(value, str) and k.startswith((*names, *OTHER_LABELS))


def _after_label(part: str, after: list, names: tuple) -> str:
	"""A label's value: what follows its colon, else the next filled cell that is not a label."""
	written = text(part)
	if ":" in written and written.split(":", 1)[1].strip():
		return written.split(":", 1)[1].strip()
	if key(written) not in names:
		return ""  # a sentence that starts with the word, not a label
	for value in after:
		if text(value):
			return "" if _is_label(value) else INVISIBLE.sub("", text(_whole(value)))
	return ""


def _whole(value):
	"""A mobile typed as a number has no «.0»."""
	return int(value) if isinstance(value, float) and value.is_integer() else value


def read_header(sheets: list[tuple[str, list[list]]]) -> dict:
	"""The customer's name, mobile, site and the quote's date: the first of each found."""
	out: dict = {}
	for _name, rows in sheets:
		for row in rows:
			for i, value in enumerate(row):
				if not isinstance(value, str) or len(value) > LABEL_CELLS:
					continue
				for part in NEXT_LABEL.split(INVISIBLE.sub("", value)):
					_read_label(part, row[i + 1 :], out)
	return out


def _read_label(part: str, after: list, out: dict) -> None:
	k = key(part)
	sir = SIR.match(part.strip())
	if sir and "customer_name" not in out:
		out["customer_name"] = part.strip()[sir.end() :].strip("-–— ")  # noqa: RUF001
		return
	for field, names in LABELS.items():
		if field not in out and k.startswith(names):
			found = SIR.sub("", _after_label(part, after, names)).strip("-–— ")  # noqa: RUF001
			if found:
				out[field] = found


def _announces_an_alternative(rows: list[list]) -> bool:
	return any(isinstance(v, str) and key(v).startswith(APART) for row in rows for v in row)


def read_book(content: bytes) -> dict:
	"""{tables: [{sheet, lines, alternatives, total, cost, printed_total, header}], title}: every
	price analysis table of the workbook, one a choice when it holds more than one."""
	sheets = grids(content)
	tables = []
	for index, (name, rows) in enumerate(sheets):
		for at, row in enumerate(rows):
			columns = head_columns(row)
			if not columns:
				continue
			table = read_table(rows, at, columns)
			before = tables[-1] if tables and tables[-1]["index"] == index else None
			if before and _announces_an_alternative(rows[before["at"] : at]):
				# «العرض البديل» in a table of its own, under the quote's
				before["alternatives"] += table["lines"]
				continue
			if table["lines"]:
				# the table's own sheet first: a tab left from another customer's quote comes after it
				order = [sheets[index], *sheets[index + 1 :], *sheets[:index]]
				tables.append(
					{"sheet": name, "index": index, "at": at, **table, "header": read_header(order)}
				)
	top = [row for _name, rows in sheets for row in rows[:TITLE_ROWS]]
	titles = [text(v) for row in top for v in row if isinstance(v, str)]
	return {"tables": tables, "title": " ".join(titles)}
