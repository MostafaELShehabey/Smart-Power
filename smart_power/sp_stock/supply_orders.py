"""The orders to the suppliers, as the company makes them (Eng. Mohamed, 1-1-2027): written on the computer,
uploaded into the supplier's file, given a number, and entered in the supplier's statement only once the
goods are confirmed as supplied, item by item with what really came and its price.

    orders(supplier, year)          the orders of the supplier's file, the ones made on the system too
    read_sheet(file_url)            the items of an order's Excel sheet, to be reviewed before saving
    add_order(values) / save_order  a new order, or a change in one that is not supplied yet
    confirm_order(...)              what was supplied: the statement takes it on that day
    undo_confirm(order)             the admin takes it off the statement to correct it
    add_files(order, kind, ...)     the order, the photos of the loading, the store's receipt, the invoice

A Purchase Order of the system is listed beside them; it enters the statement by its own receipt and
invoice (SP-85). An uploaded order moves no stock: it is the supplier's account only.
"""

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt, getdate, today

from smart_power.sp_quotes import outside_sheet as sheet

ORDER, FILE, PURCHASE_ORDER = "SP Supply Order", "SP Supply Order File", "Purchase Order"
WAITING, SUPPLIED = "Not Supplied Yet", "Supplied"
ORDER_FILE = "Supply Order"
FILE_KINDS = (ORDER_FILE, "Loading Photo", "Store Receipt", "Supplier Invoice", "Other File")
ADMIN = ("SP Admin", "System Manager")
WORKERS = ("SP Purchase Officer", "SP Supplier Accounts", *ADMIN)
SHEETS = (".xlsx", ".xlsm")
MOST_ITEMS = 300  # sp-allow-number: more lines than any order has: a wrong sheet


def has_any(roles: tuple, user: str | None = None) -> bool:
	user = user or frappe.session.user
	return user == "Administrator" or bool(set(roles) & set(frappe.get_roles(user)))


def check_worker() -> None:
	if not has_any(WORKERS):
		frappe.throw(
			_("Only purchasing and the supplier accounts work on the orders."), frappe.PermissionError
		)


def _order(name: str, waiting: bool = False):
	check_worker()
	doc = frappe.get_doc(ORDER, name, for_update=True)
	if waiting and doc.status != WAITING:
		frappe.throw(_("The order is in the supplier's statement already: undo its confirmation first."))
	return doc


# --- the supplier's orders ------------------------------------------------------------------------


def orders(supplier: str, year: int) -> list[dict]:
	"""The year's orders, the last first; one of another year that is still awaited, or came in this one."""
	found = [
		r
		for r in frappe.get_all(
			ORDER,
			{"supplier": supplier, "year": ("<=", year)},
			["name", "year", "status", "supplied_on"],
		)
		if r.year == year or r.status == WAITING or (r.supplied_on and getdate(r.supplied_on).year == year)
	]
	out = [_shown(frappe.get_doc(ORDER, r.name)) for r in found] + _system_orders(supplier, year)
	return sorted(out, key=lambda r: (getdate(r["date"]), r["number"] or 0), reverse=True)


def _shown(doc) -> dict:
	admin = has_any(ADMIN)
	return {
		"name": doc.name,
		"number": doc.number,
		"year": doc.year,
		"date": doc.order_date,
		"subject": doc.subject,
		"station": doc.station,
		"status": doc.status,
		"supplied_on": doc.supplied_on,
		"confirmed_by": frappe.utils.get_fullname(doc.confirmed_by) if doc.confirmed_by else None,
		"made_by": frappe.utils.get_fullname(doc.owner),
		"note": doc.note,
		"total": flt(doc.total),
		"items": [
			{"item": r.item_name, "uom": r.uom, "qty": r.qty, "rate": r.rate, "amount": r.amount}
			for r in doc.items
		],
		"files": [
			{
				"row": r.name,
				"kind": r.kind,
				"title": r.title,
				"url": r.file_url,
				"type": cstr(r.title).rsplit(".", 1)[-1].lower(),
				"can_remove": admin or r.owner == frappe.session.user,
			}
			for r in doc.files
		],
		"can_delete": doc.status == WAITING and (admin or doc.owner == frappe.session.user),
		"can_undo": doc.status == SUPPLIED and admin,
	}


def _system_orders(supplier: str, year: int) -> list[dict]:
	rows = frappe.get_all(
		PURCHASE_ORDER,
		{
			"supplier": supplier,
			"docstatus": ("<", 2),  # sp-allow-number: not the cancelled ones
			"transaction_date": ("between", [f"{year}-01-01", f"{year}-12-31"]),
		},
		["name", "transaction_date", "sp_status", "sp_station", "base_grand_total"],
	)
	return [
		{
			"system": True,
			"name": r.name,
			"number": None,
			"date": r.transaction_date,
			"station": r.sp_station,
			"status": r.sp_status,
			"total": flt(r.base_grand_total),
		}
		for r in rows
	]


# --- an order's items -----------------------------------------------------------------------------


def _items(rows: str | list | None) -> list[dict]:
	rows = frappe.parse_json(rows) if isinstance(rows, str) else rows
	out = []
	for r in rows or []:
		item = cstr(r.get("item")).strip()
		if not item and not flt(r.get("qty")) and not flt(r.get("rate")):
			continue  # an empty line of the table
		out.append(
			{
				"item_name": item,
				"uom": cstr(r.get("uom")).strip(),
				"qty": flt(r.get("qty")),
				"rate": flt(r.get("rate")),
			}
		)
	if len(out) > MOST_ITEMS:
		frappe.throw(_("These are more items than an order has: check the sheet."))
	return out


def _own_file(file_url: str):
	"""A file this user has just uploaded, attached to nothing yet."""
	mine = {"file_url": file_url, "owner": frappe.session.user, "attached_to_name": ("is", "not set")}
	name = frappe.db.get_value("File", mine, order_by="creation desc")
	if not name:
		frappe.throw(_("Attach a file you uploaded yourself."), frappe.PermissionError)
	return frappe.get_doc("File", name)


@frappe.whitelist(methods=["POST"])
def read_sheet(file_url: str) -> list[dict]:
	"""The items written in an order's Excel sheet; none when it has no table of items."""
	check_worker()
	file = _own_file(file_url)
	if not cstr(file.file_name).lower().endswith(SHEETS):
		return []
	content = file.get_content()
	try:
		grids = sheet.grids(content if isinstance(content, bytes) else content.encode())
	except sheet.UnreadableSheet:
		frappe.throw(_("This Excel sheet cannot be read: write its items by hand."))
	return next((found for found in (sheet_items(rows) for _title, rows in grids) if found), [])


def sheet_items(rows: list[list]) -> list[dict]:
	"""The lines under the row that names the item and the quantity."""
	columns = None
	out = []
	for row in rows:
		if columns is None:
			columns = _head(row)
			continue
		item = sheet.text(_at(row, columns["item"]))
		qty = sheet.number(_at(row, columns["qty"]))
		if not item or qty is None or sheet.key(item).startswith(sheet.SUM_WORDS):
			continue
		rate = sheet.number(_at(row, columns.get("rate")))
		out.append(
			{"item": item, "uom": sheet.text(_at(row, columns.get("uom"))), "qty": qty, "rate": rate or 0}
		)
	return out


def _at(row: list, column: int | None):
	return row[column] if column is not None and column < len(row) else None


def _head(row: list) -> dict | None:
	heads = [(i, sheet.key(v)) for i, v in enumerate(row) if isinstance(v, str) and v.strip()]

	def first(*names) -> int | None:
		return next((i for i, h in heads if h.startswith(names)), None)

	columns = {
		"item": first("البند", "البنود", "البيان", "بيان", "الصنف"),
		"qty": first("الكميه", "العدد"),
		"uom": first("الوحده"),
		"rate": first("سعر الوحده", "السعر", "سعر"),
	}
	return columns if columns["item"] is not None and columns["qty"] is not None else None


# --- writing an order -----------------------------------------------------------------------------


def _write(doc, values: dict) -> None:
	doc.update(
		{
			"order_date": values.get("order_date") or doc.order_date or today(),
			"subject": cstr(values.get("subject")).strip(),
			"station": values.get("station") or None,
			"note": cstr(values.get("note")).strip(),
		}
	)
	doc.set("items", _items(values.get("items")))


@frappe.whitelist(methods=["POST"])
def add_order(values: str | dict) -> str:
	"""values: supplier, order_date, subject, station, note, items, file_urls."""
	check_worker()
	values = frappe.parse_json(values)
	doc = frappe.new_doc(ORDER)
	doc.supplier = values.get("supplier")
	_write(doc, values)
	urls = values.get("file_urls") or []
	if not doc.items and not urls:
		frappe.throw(_("Attach the order, or write its items."), frappe.MandatoryError)
	doc.status = WAITING
	doc.insert(ignore_permissions=True)  # the roles are checked above
	if urls:
		_keep(doc, ORDER_FILE, urls)
	return doc.name


@frappe.whitelist(methods=["POST"])
def save_order(order: str, values: str | dict) -> None:
	doc = _order(order, waiting=True)
	_write(doc, frappe.parse_json(values))
	doc.save(ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def confirm_order(order: str, supplied_on: str, items: str | list) -> None:
	"""The goods came: `items` are what was really supplied, with its prices."""
	doc = _order(order, waiting=True)
	if getdate(supplied_on) > getdate(today()):
		frappe.throw(_("The day of the supply is not in the future."))
	doc.set("items", _items(items))
	doc.update({"status": SUPPLIED, "supplied_on": supplied_on, "confirmed_by": frappe.session.user})
	doc.run_method("validate")
	if flt(doc.total) <= 0:
		frappe.throw(_("Write the items that were supplied and their prices."), frappe.MandatoryError)
	doc.save(ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def undo_confirm(order: str) -> None:
	doc = _order(order)
	if not has_any(ADMIN):
		frappe.throw(_("Only the admin takes an order off the statement."), frappe.PermissionError)
	doc.update({"status": WAITING, "supplied_on": None, "confirmed_by": None})
	doc.save(ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def delete_order(order: str) -> None:
	doc = _order(order, waiting=True)
	if not has_any(ADMIN) and doc.owner != frappe.session.user:
		frappe.throw(_("Only the admin, or who added it, deletes an order."), frappe.PermissionError)
	frappe.delete_doc(ORDER, doc.name, ignore_permissions=True)


# --- its files ------------------------------------------------------------------------------------


def _keep(doc, kind: str, file_urls: list) -> None:
	for url in file_urls:
		file = _own_file(url)
		file.db_set({"attached_to_doctype": ORDER, "attached_to_name": doc.name})
		doc.append(
			"files",
			{
				"kind": kind,
				"title": file.file_name,
				"file_url": file.file_url,
				"file_id": file.name,
				"owner": frappe.session.user,  # a row is its order's owner's otherwise
			},
		)
	doc.flags.sp_files = True
	doc.save(ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def add_files(order: str, kind: str, file_urls: str | list) -> None:
	doc = _order(order)
	if kind not in FILE_KINDS:
		frappe.throw(_("Choose the kind of the file."))
	_keep(doc, kind, frappe.parse_json(file_urls) if isinstance(file_urls, str) else file_urls)


@frappe.whitelist(methods=["POST"])
def remove_file(order: str, row: str) -> None:
	doc = _order(order)
	found = next((r for r in doc.files if r.name == row), None)
	if not found:
		return
	if not has_any(ADMIN) and found.owner != frappe.session.user:
		frappe.throw(_("Only the admin, or who added it, deletes a file."), frappe.PermissionError)
	doc.remove(found)
	doc.flags.sp_files = True
	doc.save(ignore_permissions=True)
	if found.file_id and frappe.db.exists("File", found.file_id):
		frappe.delete_doc("File", found.file_id, ignore_permissions=True)


def waiting_counts() -> dict[str, int]:
	"""{supplier: the orders not supplied yet}, of every year."""
	rows = frappe.get_all(
		ORDER, {"status": WAITING}, ["supplier", {"COUNT": "name"}], group_by="supplier", as_list=True
	)
	return {supplier: cint(count) for supplier, count in rows}
