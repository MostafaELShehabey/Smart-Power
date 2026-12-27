"""An Excel sheet or a Word document shown on the screen (Eng. Mohamed, 26-12-2026).

    as_html(file_url) -> {"sheets": [{"name", "html", "rtl", "note"}], "first", "note"} or {"html": …} or {}

A browser shows a picture and a PDF, and only downloads these. The viewer (public/js/sp_viewer.js) shows
this page instead, in a frame that runs no script. Whoever may download the file may see it, no one else.
A sheet looks as in Excel: the values it was saved with, its colours, borders, merged cells, widths and
pictures. A chart is not drawn, and the viewer says so.
"""

import base64
import csv
import datetime
import html
import re
import zipfile
from io import BytesIO, StringIO
from urllib.parse import unquote

import frappe
from frappe import _
from frappe.utils import cint, cstr

MAX_MB = 25  # sp-allow-number: a file larger than this is downloaded
MAX_ROWS, MAX_COLUMNS = 3000, 100  # sp-allow-number: the cells shown of a sheet
MAX_PICTURE = 2 * 1024 * 1024  # sp-allow-number: bytes; a larger picture is left out
# Excel's measures in pixels: a character's width, a column's margin, a usual column in characters, a
# usual row in points, a point, and a pixel in a drawing
CHARACTER, MARGIN, USUAL_COLUMN, USUAL_ROW = 7, 5, 8.43, 15  # sp-allow-number: Excel's measures
POINT, EMU = 4 / 3, 9525  # sp-allow-number: Excel's measures
WORKBOOKS, OLD_WORKBOOKS, TEXT_SHEETS, DOCUMENTS = ("xlsx", "xlsm"), ("xls",), ("csv",), ("docx",)
SHOWN = (*WORKBOOKS, *OLD_WORKBOOKS, *TEXT_SHEETS, *DOCUMENTS)

# a formula saved with no value: the file was made by a program and never opened in Excel
# (a text left empty by its formula is saved as t="str")
NOT_CALCULATED = re.compile(rb'<c (?![^>]*t="str")[^>]*><f[^>]*>[^<]*</f>(<v\s*/>|<v></v>)?</c>')
# the parts of a number format: quoted text, an escaped letter, a space's width, [colour], the digits
FORMAT_PART = re.compile(r'"[^"]*"|\\.|_.|\*.|\[[^\]]*\]|[#0?][#0?.,]*|.', re.S)
LINES = {"medium": "2px solid", "thick": "3px solid", "double": "3px double", "dashed": "1px dashed"}
LINES |= {"dotted": "1px dotted", "hair": "1px dotted", "mediumDashed": "2px dashed"}
# a theme's colours as a cell names them: Excel swaps the first two pairs
THEME = ("lt1", "dk1", "lt2", "dk2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6")


@frappe.whitelist()
def as_html(file_url: str) -> dict:
	"""The file as a page; {} for another type, or one too large."""
	from frappe.core.doctype.file.utils import find_file_by_url

	from smart_power.sp_core.library import _bytes

	url = cstr(file_url).split("?")[0]
	# as downloading it: only one the user may read. A link's address has its Arabic letters and spaces encoded
	file = find_file_by_url(url) or find_file_by_url(unquote(url))
	if not file:
		frappe.throw(_("You don't have permission to access this file"), frappe.PermissionError)
	extension = cstr(file.file_url).rsplit(".", 1)[-1].lower()
	if extension not in SHOWN or cint(file.file_size) > MAX_MB * 1024 * 1024:  # sp-allow-number: bytes
		return {}
	try:
		return page_of(_bytes(file), extension)
	except Exception:
		# a password, or a damaged file: the viewer offers to download it
		frappe.clear_last_message()
		return {}


def page_of(content: bytes, extension: str) -> dict:
	if extension in DOCUMENTS:
		return {"html": _document(content)}
	if extension in WORKBOOKS:
		return _workbook(content)
	if extension in OLD_WORKBOOKS:
		return {"sheets": _old_workbook(content)}
	return {"sheets": [_plain("", _csv_rows(content))]}


def _document(content: bytes) -> str:
	"""A Word document with its headings, tables, lists and pictures by mammoth, else its paragraphs."""
	from smart_power.sp_core.library import _paragraphs

	try:
		import mammoth

		page = mammoth.convert_to_html(BytesIO(content)).value
	except Exception:
		page = ""
	return page if page.strip() else "".join(f"<p>{html.escape(text)}</p>" for text in _paragraphs(content))


# --- a sheet with no look: .xls and .csv ---------------------------------------------------------


def _csv_rows(content: bytes) -> list[list]:
	try:
		text = content.decode("utf-8-sig")
	except UnicodeDecodeError:
		text = content.decode("cp1256", errors="replace")  # Excel's own Arabic
	first = text.split("\n", 1)[0]
	return list(csv.reader(StringIO(text), delimiter=max(",;\t", key=first.count)))


def _old_workbook(content: bytes) -> list[dict]:
	import xlrd

	book = xlrd.open_workbook(file_contents=content)

	def value(cell):
		if cell.ctype == xlrd.XL_CELL_DATE:
			return xlrd.xldate.xldate_as_datetime(cell.value, book.datemode)
		return cell.value

	return [
		_plain(sheet.name, [[value(c) for c in sheet.row(r)] for r in range(min(sheet.nrows, MAX_ROWS))])
		for sheet in book.sheets()
		if not sheet.visibility
	]


def _plain(name: str, rows: list[list]) -> dict:
	body = "".join(
		"<tr>" + "".join(f"<td>{html.escape(shown(v))}</td>" for v in row[:MAX_COLUMNS]) + "</tr>"
		for row in rows[:MAX_ROWS]
	)
	arabic = re.search("[\u0600-\u06ff]", body)
	return {"name": name, "rtl": bool(arabic), "html": f'<table class="plain">{body}</table>'}


# --- a value as Excel writes it ------------------------------------------------------------------


def shown(value, code: str = "General") -> str:
	if value is None:
		return ""
	if isinstance(value, bool):
		return "TRUE" if value else "FALSE"
	if isinstance(value, datetime.datetime):
		return value.strftime("%d-%m-%Y %H:%M" if value.time() != datetime.time() else "%d-%m-%Y")
	if isinstance(value, datetime.date):
		return value.strftime("%d-%m-%Y")
	if isinstance(value, int | float):
		return _number(value, code or "General")
	return cstr(value)


def _general(value) -> str:
	return f"{value:.9f}".rstrip("0").rstrip(".") if isinstance(value, float) else str(value)


def _number(value, code: str) -> str:
	sections = re.split(r';(?=(?:[^"]*"[^"]*")*[^"]*$)', code)
	negative = value < 0
	section = sections[0]
	if negative and len(sections) > 1:
		section, negative = sections[1], False  # the section says how a negative looks
	elif value == 0 and len(sections) > 2:  # sp-allow-number: positive; negative; zero
		section = sections[2]  # sp-allow-number: the zero's section
	parts = FORMAT_PART.findall(section)
	digits = [i for i, part in enumerate(parts) if part[0] in "#0?"]
	if "general" in section.lower() or "/" in parts or "E" in parts:
		return ("-" if negative else "") + _general(abs(value))
	if any(part in "%" for part in parts):
		value *= 100
	out = []
	for i, part in enumerate(parts):
		if digits and i == digits[0]:
			out.append(("-" if negative else "") + _digits(abs(value), part))
		elif part[0] == '"':
			out.append(part[1:-1])
		elif part[0] == "\\":
			out.append(part[1:])
		elif part[0] == "_":
			out.append(" ")
		elif part[0] == "[":  # [$ج.م-C01] is a currency, [Red] is not written
			out.append(part[2:-1].split("-")[0] if part[1:2] == "$" else "")
		elif part[0] not in "*#0?@":
			out.append(part)
	return "".join(out).strip()


def _digits(value, part: str) -> str:
	while part.endswith(","):  # each comma at the end is a thousand
		part, value = part[:-1], value / 1000  # sp-allow-number: a thousand
	whole, _dot, after = part.partition(".")
	places = len(after)
	# half a piastre goes up, as in Excel
	text = f"{value + 10 ** -(places + 6):{',' if ',' in whole else ''}.{places}f}"  # sp-allow-number: a hair
	for mark in reversed(after):  # a # is a digit written only when it is there
		if mark == "0" or not text.endswith("0"):
			break
		text = text[:-1]
	text = text.rstrip(".")
	least = whole.count("0")
	if not least and text.startswith("0"):
		text = text[1:]  # «#» writes nothing for a zero
	return text if "," in whole else text.zfill(least + (len(text) - len(text.split(".")[0])))


# --- a workbook with its look --------------------------------------------------------------------


def _workbook(content: bytes) -> dict:
	from openpyxl import load_workbook

	book = load_workbook(BytesIO(content), data_only=True)
	theme = _theme(book)
	note = (
		_("Some totals show only after the file is opened and saved in Excel.")
		if _not_calculated(content)
		else ""
	)
	sheets, first = [], 0
	for sheet in book.worksheets:
		if sheet.sheet_state != "visible":
			continue
		if sheet == book.active:
			first = len(sheets)  # the one Excel opens
		drawn, notes = _Sheet(sheet, theme), []
		if drawn.cut:
			notes.append(_("The sheet is long: its first part is shown."))
		if sheet._charts:
			notes.append(_("This sheet has a chart that shows only in Excel."))
		sheets.append({"name": sheet.title, "rtl": drawn.rtl, "html": drawn.html(), "note": " ".join(notes)})
	return {"sheets": sheets, "first": first, "note": note}


def _not_calculated(content: bytes) -> bool:
	with zipfile.ZipFile(BytesIO(content)) as book:
		return any(
			NOT_CALCULATED.search(book.read(name))
			for name in book.namelist()
			if name.startswith("xl/worksheets/sheet")
		)


def _theme(book) -> list[str]:
	xml = cstr(book.loaded_theme.decode("utf-8", errors="replace")) if book.loaded_theme else ""
	out = []
	for name in THEME:
		found = re.search(rf"<a:{name}>.*?(?:lastClr|srgbClr val)=\"([0-9A-Fa-f]{{6}})\"", xml, re.S)
		out.append(found.group(1) if found else ("FFFFFF" if name.startswith("lt") else "000000"))
	return out


def _pixels(characters: float) -> int:
	"""A column's width."""
	return round(characters * CHARACTER + MARGIN)


def _tinted(rgb: str, tint: float) -> str:
	"""A theme's colour made lighter (tint above 0) or darker."""
	parts = [int(rgb[i : i + 2], 16) for i in (0, 2, 4)]  # sp-allow-number: two hex digits a colour
	white = 255  # sp-allow-number: a full colour
	parts = [p + (white - p) * tint if tint > 0 else p * (1 + tint) for p in parts]
	return "".join(f"{round(p):02X}" for p in parts)


class _Sheet:
	def __init__(self, sheet, theme: list[str]):
		from openpyxl.utils import column_index_from_string

		self.sheet, self.theme = sheet, theme
		self.rtl = bool(sheet.sheet_view.rightToLeft)
		self.looks: dict = {}  # a cell's style → its class
		self.css: list = []
		self.spans, self.under = {}, set()  # a merged cell's size, and the cells beneath it
		merged = [m for m in sheet.merged_cells.ranges]
		filled = [at for at, cell in sheet._cells.items() if cell.value is not None]
		ends = [(m.max_row, m.max_col) for m in merged if sheet.cell(m.min_row, m.min_col).value is not None]
		self.pictures = self._pictures()
		self.rows = max([r for r, _c in [*filled, *ends, *self.pictures]], default=0)
		self.columns = max([c for _r, c in [*filled, *ends, *self.pictures]], default=0)
		self.cut = self.rows > MAX_ROWS or self.columns > MAX_COLUMNS
		self.rows, self.columns = min(self.rows, MAX_ROWS), min(self.columns, MAX_COLUMNS)
		self.widths, self.hidden = {}, set()
		for letter, column in sheet.column_dimensions.items():
			first = column.min or column_index_from_string(letter)
			for c in range(first, min(column.max or first, self.columns) + 1):
				if column.hidden:
					self.hidden.add(c)
				elif column.customWidth or column.width:
					self.widths[c] = _pixels(column.width)
		self.hidden_rows = {r for r, row in sheet.row_dimensions.items() if row.hidden}
		for m in merged:
			rows = [r for r in range(m.min_row, min(m.max_row, self.rows) + 1) if r not in self.hidden_rows]
			columns = [c for c in range(m.min_col, min(m.max_col, self.columns) + 1) if c not in self.hidden]
			if rows and columns:
				self.spans[(rows[0], columns[0])] = (len(rows), len(columns), (m.min_row, m.min_col))
				self.under |= {(r, c) for r in rows for c in columns} - {(rows[0], columns[0])}

	def html(self) -> str:
		if not self.rows:
			return ""
		shown_columns = [c for c in range(1, self.columns + 1) if c not in self.hidden]
		usual = _pixels(self.sheet.sheet_format.defaultColWidth or USUAL_COLUMN)
		widths = [self.widths.get(c, usual) for c in shown_columns]
		grid = "" if self.sheet.sheet_view.showGridLines in (None, True) else ' class="bare"'
		out = [f'<table{grid} style="width: {sum(widths)}px"><colgroup>']
		out += [f'<col style="width: {w}px">' for w in widths]
		out.append("</colgroup>")
		for r in range(1, self.rows + 1):
			if r in self.hidden_rows:
				continue
			height = self.sheet.row_dimensions[r].height if r in self.sheet.row_dimensions else None
			out.append(f'<tr style="height: {round(height * POINT)}px">' if height else "<tr>")
			out += [self._cell(r, c) for c in shown_columns if (r, c) not in self.under]
			out.append("</tr>")
		out.append("</table>")
		return f"<style>{''.join(self.css)}</style>{''.join(out)}"

	def _cell(self, r: int, c: int) -> str:
		rows, columns, start = self.spans.get((r, c), (1, 1, (r, c)))
		cell = self.sheet._cells.get(start)
		size = (f' rowspan="{rows}"' if rows > 1 else "") + (f' colspan="{columns}"' if columns > 1 else "")
		picture = self.pictures.get((r, c), "")
		if cell is None:
			return f"<td{size}>{picture}</td>"
		text = html.escape(shown(cell.value, cell.number_format)).replace("\n", "<br>")
		kind = "" if isinstance(cell.value, str) or cell.value is None else " n"
		beside = self.sheet._cells.get((r, c + columns))
		if not kind and not cell.alignment.wrap_text and (beside is None or beside.value is None):
			kind = " o"  # a long text goes on over the empty cell after it
		return f'<td class="{self._look(cell)}{kind}"{size}>{picture}{text}</td>'

	def _look(self, cell) -> str:
		"""The class of the cell's style, made the first time the style is met."""
		if cell.style_id in self.looks:
			return self.looks[cell.style_id]
		name = self.looks[cell.style_id] = f"s{len(self.looks)}"
		font, place, css = cell.font, cell.alignment, []
		if font.b:
			css.append("font-weight: bold")
		if font.i:
			css.append("font-style: italic")
		if font.u:
			css.append("text-decoration: underline")
		if font.sz:
			css.append(f"font-size: {font.sz}pt")
		if colour := self._colour(font.color):
			css.append(f"color: #{colour}")
		if cell.fill.fill_type == "solid" and (colour := self._colour(cell.fill.fgColor)):
			css.append(f"background: #{colour}")
		if place.horizontal in ("left", "right", "center", "justify"):
			css.append(f"text-align: {place.horizontal}")
		elif place.horizontal == "centerContinuous":
			css.append("text-align: center")
		css.append(f"vertical-align: {({'top': 'top', 'center': 'middle'}).get(place.vertical, 'bottom')}")
		if place.wrap_text:
			css.append("white-space: normal")
		for side in ("top", "bottom", "left", "right"):
			line = getattr(cell.border, side)
			if line and line.style:
				colour = self._colour(line.color) or "000000"
				css.append(f"border-{side}: {LINES.get(line.style, '1px solid')} #{colour}")
		self.css.append(f"td.{name} {{ {'; '.join(css)} }}")
		return name

	def _colour(self, colour) -> str | None:
		from openpyxl.styles.colors import COLOR_INDEX

		if colour is None:
			return None
		if colour.type == "rgb" and re.fullmatch(r"[0-9A-Fa-f]{8}", cstr(colour.rgb)):
			return colour.rgb[2:]  # sp-allow-number: without its transparency
		if colour.type == "theme" and colour.theme < len(self.theme):
			return _tinted(self.theme[colour.theme], colour.tint or 0)
		if colour.type == "indexed" and colour.indexed < len(COLOR_INDEX):
			return COLOR_INDEX[colour.indexed][2:]  # sp-allow-number: without its transparency
		return None

	def _pictures(self) -> dict:
		"""{(row, column): the pictures that start in the cell}"""
		out: dict = {}
		for image in self.sheet._images:
			try:
				start, size = image.anchor._from, getattr(image.anchor, "ext", None)
				content = image._data()
			except Exception:
				continue  # a picture this cannot read
			kind = cstr(image.format).lower()
			if len(content) > MAX_PICTURE or kind not in ("png", "jpeg", "jpg", "gif", "bmp"):
				continue
			width, height = (size.width // EMU, size.height // EMU) if size else self._between(image.anchor)
			data = base64.b64encode(content).decode()
			at = (start.row + 1, start.col + 1)
			out[at] = out.get(at, "") + (
				f'<span class="picture"><img alt="" src="data:image/{kind};base64,{data}"'
				f' style="width: {width}px; height: {height}px"></span>'
			)
		return out

	def _between(self, anchor) -> tuple[int, int]:
		"""The size of a picture held between two cells."""
		from openpyxl.utils import get_column_letter

		a, b = anchor._from, anchor.to
		columns, rows = self.sheet.column_dimensions, self.sheet.row_dimensions
		letters = [get_column_letter(c + 1) for c in range(a.col, b.col)]
		width = sum(_pixels(columns[c].width if c in columns else USUAL_COLUMN) for c in letters)
		points = [(rows[r + 1].height if r + 1 in rows else None) or USUAL_ROW for r in range(a.row, b.row)]
		height = sum(points) * POINT
		return (
			max(1, round(width + (b.colOff - a.colOff) / EMU)),
			max(1, round(height + (b.rowOff - a.rowOff) / EMU)),
		)
