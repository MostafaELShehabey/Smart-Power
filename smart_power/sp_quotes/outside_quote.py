"""A quote made outside the system, put on it from its price analysis sheet and the customer's PDF
(Eng. Mohamed, 24-12-2026): the sheet is how the quotes are made and changed quickly, so nobody
types them a second time.

    read(sheet, pdf)          what the sheet says, for the review window; nothing is saved
    customer_of(mobile)       the customer of a mobile and their open cases
    create(sheet, pdf, data)  the draft quote, on a new case or as the next version of one

The lines always come from the sheet, read again on the server when the quote is made: the window
only chooses between the sheet's tables, ties a line to its item, completes the customer's data and
confirms the total when the sheet, its lines and the PDF do not say the same one.
A line is tied to the price list's item of the same name; a line with no item stays as a written
line with its name, cost and price. The quote's total is the customer's PDF's, to the piastre.

The two files go to the customer's folder in «عروض الأسعار» under its rules: the sheet, which holds
the cost, to the managers and the quote's creator; the PDF to whoever sees the sale. The quote points
to both, and sending it sends that PDF, not one printed by the system (quote_send). A new version
made on the system points to neither: it is another quote than the PDF.
"""

import os
import re
from io import BytesIO

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt, getdate, today

from smart_power.sp_core import library as lib
from smart_power.sp_core.services.lists import by_code, get_values
from smart_power.sp_quotes import outside_sheet
from smart_power.sp_quotes.special_lines import MANUAL, service_item
from smart_power.sp_sales import case_archive
from smart_power.sp_sales.customer import find_by_mobile, is_valid_mobile, normalize_mobile

QUOTATION, CASE, ITEM = "Quotation", "SP Case", "Item"
ADD_ROLES = ("SP Quote Creator", "SP Admin")  # محمد سليمان، أميرة، آية
SHEET_TYPES, PDF_TYPE = ("xlsx", "xlsm"), "pdf"
SHEET_FIELD, PDF_FIELD = "sp_outside_sheet", "sp_outside_pdf"
CLOSED = ("Won", "Lost")
QUOTE_REQUEST = "Quote request"
CHANNELS = ("Call", "Showroom")  # marketing's requests come with a source, from their own form
SUPPLY, SUPPLY_INSTALL = "Supply only", "Supply and install"
MONEY = 2  # sp-allow-number: amounts to the piastre
QTY_DIGITS = 3  # sp-allow-number: a quantity in a line's text, to 3 decimals (42.9 kW)
NEAR = 10  # sp-allow-number: the sheets round a total to the ten
CLOSE_ITEMS = 5  # sp-allow-number: the price list's nearest names offered for a line
# the kind of station by a word of the sheet's title or name, the first found; the off-grid and
# on-grid ones before the pump, as their words are the more certain
SYSTEM_WORDS = (
	("HYBRID", ("هايبرد", "هجين", "hybrid")),
	("OFFGRID", ("اوف جريد", "off grid", "offgrid")),
	("ONGRID", ("اون جريد", "on grid", "ongrid")),
	("PUMP", ("طلمبه", "غاطس", "موتور")),
	("CHASSIS", ("شاسيه",)),
)
# the customer's name in a file's name: «تحليل سعر أ أحمد عيسى - طلمبة 40 حصان - …»
FILE_NAME = re.compile(
	r"^(?:مقايسة و)?(?:تحليل|عرض) (?:ال)?سعر\s*-?\s*(?!شاسيه|لوحة)(?P<name>[^-–]+?)\s*[-–]"  # noqa: RUF001
)
ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٬٫", "0123456789,.")  # noqa: RUF001


def check_may_add() -> None:
	if not set(ADD_ROLES) & set(frappe.get_roles()):
		frappe.throw(
			_("Only the quote creators and the admin add a quote made outside the system."),
			frappe.PermissionError,
		)


# --- the uploaded files --------------------------------------------------------------------------


def _upload(file_url: str | None, types: tuple[str, ...]):
	"""A file the user has just uploaded, not on any record yet."""
	name = file_url and frappe.db.get_value(
		"File", {"file_url": file_url, "owner": frappe.session.user, "attached_to_name": ("is", "not set")}
	)
	if not name:
		frappe.throw(_("Upload the file again: it was not found."))
	doc = frappe.get_doc("File", name)
	if cstr(doc.file_name).rsplit(".", 1)[-1].lower() not in types:
		frappe.throw(
			_("{0} is not one of the types: {1}.").format(frappe.bold(doc.file_name), ", ".join(types))
		)
	return doc


def _read_sheet(file_doc) -> dict:
	try:
		book = outside_sheet.read_book(lib._bytes(file_doc))
	except outside_sheet.UnreadableSheet:
		frappe.throw(
			_(
				"The sheet could not be opened. Open it in Excel, save it as .xlsx with no password, then upload it."
			)
		)
	if not book["tables"]:
		frappe.throw(
			_(
				"No price analysis was found in this sheet: it needs one table with the item, the quantity, the cost price and the sale price. If it has one, open it in Excel, save it, then upload it again."
			),
			title=_("The sheet was not read"),
		)
	return book


def pdf_numbers(content: bytes) -> set[float] | None:
	"""The numbers written in a PDF; None when it holds no text (a scan) or cannot be read."""
	from pypdf import PdfReader

	try:
		written = " ".join(page.extract_text() or "" for page in PdfReader(BytesIO(content)).pages)
	except Exception:
		return None
	found = re.findall(r"\d[\d,]*(?:\.\d+)?", written.translate(ARABIC_DIGITS))
	return {float(n.replace(",", "")) for n in found} or None


def total_of(table: dict, numbers: set[float] | None) -> dict:
	"""The quote's total: the one the customer's PDF shows, the bigger when it shows two (the other is a
	part's); else the one written in the sheet, else its lines'. `in_pdf`: whether the PDF shows it,
	None when that cannot be known. `differs`: it is not the lines' total, so a line was not read, was
	counted twice, or its price is an Excel error (`broken`)."""
	said = [t for t in (table["printed_total"], table["total"]) if t]
	shown = []
	for t in said:
		near = min(numbers or [0], key=lambda n: abs(n - t))
		if abs(near - t) <= NEAR:
			shown.append(near)
	total = max(shown) if shown else said[0] if said else 0
	return {
		"quote_total": total,
		"in_pdf": bool(shown) if numbers is not None else None,
		"differs": bool(table["broken"]) or abs(total - table["total"]) > NEAR,
	}


# --- the items -----------------------------------------------------------------------------------


def price_list_items() -> dict[str, list[str]]:
	"""{a name in one spelling: the items of that name}, from the items' names, Arabic ones too."""
	out: dict[str, list[str]] = {}
	for item in frappe.get_all(
		ITEM,
		{"disabled": 0, "is_sales_item": 1, "has_variants": 0},
		["name", "item_name", "sp_name_ar"],
	):
		for name in {outside_sheet.item_key(item.item_name), outside_sheet.item_key(item.sp_name_ar)}:
			if name:
				out.setdefault(name, []).append(item.name)
	return out


def match(name: str, items: dict[str, list[str]]) -> str | None:
	"""The item of exactly this name; None when there is none, or more than one."""
	found = items.get(outside_sheet.item_key(name)) or []
	return found[0] if len(found) == 1 else None


def closest(name: str, items: dict[str, list[str]]) -> list[str]:
	"""The items whose names share the most words with the line's, at least half of them: offered for
	the user to pick, never tied by themselves."""
	words = set(outside_sheet.item_key(name).split())
	scored = []
	for other, codes in items.items():
		theirs = set(other.split())
		shared = 2 * len(words & theirs) / (len(words) + len(theirs) or 1)  # sp-allow-number: Dice
		if shared >= 0.5:  # sp-allow-number: half of the words
			scored += [(shared, code) for code in codes]
	scored.sort(key=lambda s: (-s[0], s[1]))
	return list(dict.fromkeys(code for _score, code in scored))[:CLOSE_ITEMS]


# --- the review window ---------------------------------------------------------------------------


def system_code(title: str) -> str | None:
	text = outside_sheet.key(title)
	return next((code for code, words in SYSTEM_WORDS if any(w in text for w in words)), None)


def name_in_file(file_name: str | None) -> str:
	found = FILE_NAME.match(cstr(file_name))
	return found["name"].strip() if found else ""


def _date(value) -> str | None:
	"""A sheet's date, day first as the company writes it; None when it is not one."""
	found = re.search(
		r"(\d{1,4})\s*[-/.]\s*(\d{1,2})\s*[-/.]\s*(\d{1,4})", cstr(value).translate(ARABIC_DIGITS)
	)
	if not found:
		return None
	first, month, last = found.groups()
	year, day = (first, last) if len(first) > 2 else (last, first)  # sp-allow-number: a 4-digit year
	try:
		return str(getdate(f"{int(year):04d}-{int(month):02d}-{int(day):02d}"))
	except Exception:
		return None


def _mobile(value) -> str:
	"""The first Egyptian mobile of a cell; what is written there when it holds none."""
	text = cstr(value).translate(ARABIC_DIGITS)
	for part in (text, *re.split(r"[/،,\-–]| {2,}", text)):  # noqa: RUF001
		number = normalize_mobile(part)
		# Excel drops the zero a number starts with
		number = f"0{number}" if number.startswith("1") else number
		if is_valid_mobile(number):
			return number
	return text.strip() if re.search(r"\d", text) else ""


@frappe.whitelist(methods=["POST"])
def read(sheet: str, pdf: str) -> dict:
	"""What the review window shows. `choices`: each price analysis table of the sheet, the one whose
	total is in the PDF first."""
	from smart_power.sp_sales.quote_request import team

	check_may_add()
	sheet_file, pdf_file = _upload(sheet, SHEET_TYPES), _upload(pdf, (PDF_TYPE,))
	book = _read_sheet(sheet_file)
	numbers, items = pdf_numbers(lib._bytes(pdf_file)), price_list_items()
	choices, wanted = [], set()
	for index, table in enumerate(book["tables"]):
		for line in (*table["lines"], *table["alternatives"]):
			line["item_code"] = match(line["item_name"], items)
			line["closest"] = [] if line["item_code"] else closest(line["item_name"], items)
			wanted.update(line["closest"])
		header = table["header"]
		choices.append(
			{
				**table,
				"index": index,
				**total_of(table, numbers),
				"header": {
					"customer_name": header.get("customer_name") or name_in_file(sheet_file.file_name),
					"mobile": _mobile(header.get("mobile")),
					"location": header.get("location") or "",
					"date": _date(header.get("date")) or _date(sheet_file.file_name),
				},
			}
		)
	choices.sort(key=lambda c: not c["in_pdf"])
	title = f"{sheet_file.file_name} {book['title']}"
	code = system_code(title)
	return {
		"choices": choices,
		# the names of the items offered for the lines with none
		"item_names": dict(
			frappe.get_all(ITEM, {"name": ("in", list(wanted) or [""])}, ["name", "item_name"], as_list=True)
		),
		"system_type": by_code("System Type", code) if code else None,
		"scope": SUPPLY if "توريد فقط" in title else SUPPLY_INSTALL,
		"near": NEAR,
		"scopes": [SUPPLY_INSTALL, SUPPLY],
		"channels": list(CHANNELS),
		"team": team(),
		"payment_terms": frappe.get_all("Payment Terms Template", pluck="name", order_by="name asc"),
		"system_types": [{"value": v["name"], "label": v["value_ar"]} for v in get_values("System Type")],
	}


@frappe.whitelist()
def customer_of(mobile: str) -> dict:
	"""The customer of a mobile, who follows them up, and their open cases a new version can go on.
	`others`: open cases of theirs with a colleague, that the user does not open."""
	from smart_power.sp_sales.quote_request import customer_owner

	check_may_add()
	number = _mobile(mobile)
	customer = find_by_mobile(number) if is_valid_mobile(number) else None
	if not customer:
		return {"mobile": number, "valid": is_valid_mobile(number), "cases": [], "others": 0}
	cases, others = [], 0
	for case in frappe.get_all(
		CASE,
		{"customer": customer, "status": ("not in", CLOSED)},
		["name", "status", "creation"],
		order_by="creation desc",
	):
		if not frappe.has_permission(CASE, "read", doc=case.name):
			others += 1
			continue
		last = _last_version(case.name)
		cases.append(
			{
				"name": case.name,
				"status": case.status,
				"date": str(getdate(case.creation)),
				"version": last and last.sp_version,
				"total": last and (last.rounded_total or last.grand_total),
			}
		)
	owner = customer_owner(customer)
	return {
		"mobile": number,
		"valid": True,
		"customer": customer,
		"customer_name": frappe.db.get_value("Customer", customer, "customer_name"),
		"owner": owner,
		"cases": cases,
		"others": others,
	}


def _last_version(case: str):
	return frappe.db.get_value(
		QUOTATION,
		{"sp_case": case, "docstatus": ("<", 2)},  # sp-allow-number: docstatus cancelled
		["name", "sp_version", "sp_root", "sp_option_label", "rounded_total", "grand_total"],
		as_dict=True,
		order_by="sp_version desc",
	)


# --- the quote -----------------------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
def create(sheet: str, pdf: str, data: dict | str) -> dict:
	"""The draft quote. data: choice (the table's index), items ({line's place: item_code}),
	alternative_items, customer_name, mobile, location, date, system_type, scope, channel,
	follow_up_owner, payment_terms_template, total and confirmed (the user looked at a total that is
	not the lines' or not in the PDF), and case for a new version of an open case."""
	from smart_power.sp_sales.quotes_register import mark_ready

	check_may_add()
	frappe.has_permission(QUOTATION, "create", throw=True)
	data = frappe._dict(frappe.parse_json(data) or {})
	sheet_file, pdf_file = _upload(sheet, SHEET_TYPES), _upload(pdf, (PDF_TYPE,))
	tables = _read_sheet(sheet_file)["tables"]
	index = cint(data.choice)
	if not 0 <= index < len(tables):
		frappe.throw(_("Choose which price analysis of the sheet this quote is."))
	table = tables[index]
	said = total_of(table, pdf_numbers(lib._bytes(pdf_file)))
	total = flt(data.total, MONEY) or said["quote_total"]
	if total <= 0:
		frappe.throw(_("Enter the quote's total."))
	sure = not said["differs"] and said["in_pdf"] is not False and abs(total - said["quote_total"]) <= NEAR
	if not sure and not cint(data.confirmed):
		frappe.throw(_("Check the quote's total against the customer's PDF, then confirm it."))
	case = _case(data)
	folder = case_archive.folder_of(case)
	if not folder:
		frappe.throw(_("The database has no «عروض الأسعار» section."))
	doc = _draft(case, data)
	unlinked = _write_lines(doc, table, total, frappe.parse_json(data.get("items")) or {})
	_write_alternatives(doc, table, frappe.parse_json(data.get("alternative_items")) or {})
	doc.insert()
	# after the quote is saved: a quote that is refused leaves the uploaded files as they were
	doc.db_set(
		{
			SHEET_FIELD: _keep(folder, sheet_file, case_archive.PLAIN_KIND, doc.transaction_date),
			PDF_FIELD: _keep(folder, pdf_file, case_archive.QUOTE_KIND, doc.transaction_date),
		},
		update_modified=False,
	)
	doc.add_comment("Info", _("Added from a sheet made outside the system."))
	mark_ready(doc, case)  # it is made already: next is its sending
	return {
		"quotation": doc.name,
		"case": case.name,
		"total": doc.rounded_total or doc.grand_total,
		"unlinked": unlinked,
	}


def _case(data):
	"""The case the quote goes on: the open one picked, else a new one of the customer."""
	from frappe.model.workflow import apply_workflow

	mobile = normalize_mobile(data.mobile)
	if not is_valid_mobile(mobile):
		frappe.throw(_("{0} is not a valid Egyptian mobile.").format(frappe.bold(data.mobile or "")))
	customer = find_by_mobile(mobile)
	if data.case:
		case = frappe.get_doc(CASE, data.case)
		case.check_permission("read")
		if case.customer != customer:
			frappe.throw(_("Case {0} is for another customer.").format(case.name))
		if case.status in CLOSED:
			frappe.throw(_("Case {0} is {1}; it takes no new version.").format(case.name, _(case.status)))
		return apply_workflow(case, "Take Request") if case.status == QUOTE_REQUEST else case

	from smart_power.sp_sales.followers import check_follower
	from smart_power.sp_sales.quote_request import customer_owner

	if not data.system_type:
		frappe.throw(_("Choose the system type first."), frappe.MandatoryError)
	# a colleague's customer stays theirs: only the admin gives them to someone else
	owner = customer and customer_owner(customer)
	if not owner or (data.follow_up_owner and "SP Admin" in frappe.get_roles()):
		owner = data.follow_up_owner
	if not owner:
		frappe.throw(_("Choose who follows the customer up."), frappe.MandatoryError)
	check_follower(owner)
	if not customer:
		if not cstr(data.customer_name).strip():
			frappe.throw(_("Enter the customer's name: this mobile is new."), frappe.MandatoryError)
		customer = (
			frappe.get_doc(
				{
					"doctype": "Customer",
					"customer_name": cstr(data.customer_name).strip(),
					"sp_mobile": mobile,
				}
			)
			# the case and its customer are opened for the quote's creator, as when a quote is copied
			# for another customer (quote_list.duplicate_for_customer)
			.insert(ignore_permissions=True)
			.name
		)
	case = frappe.get_doc(
		{
			"doctype": CASE,
			"customer": customer,
			"channel": data.channel if data.channel in CHANNELS else CHANNELS[0],
			"requested_by": frappe.session.user,
			"quote_creator": frappe.session.user,
			"follow_up_owner": owner,
			"system_types": [{"system_type": data.system_type}],
			"location_text": cstr(data.location).strip() or None,
		}
	).insert(ignore_permissions=True)
	return apply_workflow(case, "Take Request")


def _draft(case, data):
	"""The draft without its lines: dated as the PDF is, and the next version of the case's quote."""
	from smart_power.sp_quotes.builder import _company

	date = getdate(data.date) if data.date else getdate(today())
	last = _last_version(case.name)
	return frappe.get_doc(
		{
			"doctype": QUOTATION,
			"quotation_to": "Customer",
			"party_name": case.customer,
			"company": _company(),
			"order_type": "Sales",
			"transaction_date": min(date, getdate(today())),
			"ignore_pricing_rule": 1,
			"sp_case": case.name,
			# whoever uploads a quote made it (Eng. Mohamed, 26-12-2026), on a colleague's request too
			"sp_quote_creator": frappe.session.user,
			"sp_scope": data.scope if data.scope in (SUPPLY, SUPPLY_INSTALL) else None,
			"payment_terms_template": data.payment_terms_template or None,
			**(
				{
					"sp_previous_version": last.name,
					"sp_root": last.sp_root or last.name,
					"sp_option_label": last.sp_option_label,
				}
				if last
				else {}
			),
		}
	)


def _row(line: dict, item_code: str | None) -> dict:
	"""A sheet's line as the quote's. Where the unit takes whole numbers only (42.9 kW of chassis), it
	goes as one lump of its amount, the quantity in its text, as a calculated line does."""
	qty, rate, cost, name = line["qty"], flt(line["rate"], MONEY), line["cost"], line["item_name"]
	if item_code and not frappe.db.exists(ITEM, {"name": item_code, "disabled": 0}):
		frappe.throw(_("Item {0} not found.").format(item_code))
	whole = float(qty).is_integer()
	uom = item_code and frappe.get_cached_value(ITEM, item_code, "stock_uom")
	if not whole and (not item_code or frappe.get_cached_value("UOM", uom, "must_be_whole_number")):
		item_code = None
		name = f"{name} x {flt(qty, QTY_DIGITS):g}"
		qty, rate, cost = 1, line["amount"], line["cost_amount"]
	return {
		"item_code": item_code or service_item(MANUAL),
		"item_name": name,
		"qty": qty,
		"rate": rate,
		"sp_cost": cost,
		"sp_line_kind": None if item_code else MANUAL,
	}


def _write_lines(doc, table: dict, total: float, picked: dict) -> list[str]:
	"""The quote's lines, its total made `total`. Returns the lines tied to no item."""
	unlinked, written = [], 0.0
	for place, line in enumerate(table["lines"]):
		item_code = picked.get(str(place)) or None
		row = _row(line, item_code)
		if not item_code:
			unlinked.append(line["item_name"])
		doc.append("items", {**row, "sp_line_section": line["section"]})
		written += flt(flt(row["rate"]) * flt(row["qty"]), MONEY)
	# the sheet rounds its lines to the ten, and may take a sum off its total: the customer's PDF has
	# that total, so the difference is a line of its own when it adds, a discount when it takes off
	difference = flt(total - written, MONEY)
	if difference > 0:
		doc.append(
			"items",
			{
				"item_code": service_item(MANUAL),
				"item_name": _("Rounding"),
				"qty": 1,
				"rate": difference,
				"sp_line_kind": MANUAL,
			},
		)
	elif difference < 0:
		doc.apply_discount_on = "Net Total"
		doc.discount_amount = -difference
	return unlinked


def _write_alternatives(doc, table: dict, picked: dict) -> None:
	"""«عرض بديل»: the quote's optional lines, outside its total (SP-59)."""
	for place, line in enumerate(table["alternatives"]):
		row = _row(line, picked.get(str(place)) or None)
		doc.append(
			"sp_optional_lines",
			{k: row[k] for k in ("item_code", "item_name", "qty", "rate", "sp_cost")},
		)


# --- the two files -------------------------------------------------------------------------------


def _keep(folder: str, file_doc, kind: str, date) -> str:
	"""The file in the customer's folder. The same file there already is not kept twice; another of
	the same name is its next version."""
	there = frappe.db.get_value(lib.FILE, {"section": folder, "content_hash": file_doc.content_hash})
	if there:
		frappe.delete_doc("File", file_doc.name, ignore_permissions=True)
		return there
	record = {
		"doctype": lib.FILE,
		"section": folder,
		"title": os.path.splitext(cstr(file_doc.file_name))[0],
		"kind": kind,
		"doc_date": date,
		"file": file_doc.file_url,
	}
	# the folder is closed to uploads by hand: its rules are the case's (case_archive)
	return frappe.get_doc(record).insert(ignore_permissions=True).name


def customer_pdf(doc) -> bytes | None:
	"""The PDF made outside the system for this quote: what is sent to the customer."""
	if not doc.get(PDF_FIELD):
		return None
	url = frappe.db.get_value(lib.FILE, doc.get(PDF_FIELD), "file")
	name = url and frappe.db.get_value("File", {"file_url": url, "attached_to_doctype": lib.FILE})
	if not name:
		# never one printed by the system in its place: the customer was shown another
		frappe.throw(_("The customer's PDF is no longer in the database. Upload the quote again."))
	return lib._bytes(frappe.get_doc("File", name))


def quote_onload(doc, method=None) -> None:
	"""The quote's «Analysis Sheet» and «Customer's PDF» buttons, for who may open each."""
	files = {}
	for field in (SHEET_FIELD, PDF_FIELD):
		name = doc.get(field)
		if name and frappe.db.exists(lib.FILE, name) and frappe.has_permission(lib.FILE, "read", doc=name):
			files[field] = frappe.db.get_value(lib.FILE, name, "file")
	if files:
		doc.set_onload("sp_outside_files", files)
