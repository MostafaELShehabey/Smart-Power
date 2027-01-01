"""«ملف الموردين» (Eng. Mohamed, 1-1-2027): the suppliers in one screen. A year, the companies in it, and in
each company its statement and its orders, in place of a screen for each.

    companies(year)               the companies, what each is owed at the year's end, its orders awaited
    company(supplier, year)       a company's file: the orders, and the statement for whoever sees it
    save_entry / delete_entry     a line of its own: the opening balance, a charge, a discount
    pay(values)                   a payment to the supplier; the admin's own is confirmed at once
    make(supplier, year)          the statement as a PDF, to print or to send

The statement is the company's own sheet: the date, the item, the quantity, its price, the total, the
payment and the balance after it. Its lines are

    the uploaded orders            once their goods are confirmed (smart_power.sp_stock.supply_orders)
    the supplier's ledger          the invoices, item by item, and the confirmed payments (SP-86)
    the lines written by hand      SP Supplier Entry

A balance above zero is owed to the supplier. The years follow one another: what a year ends with is
carried into the next. An uploaded order is not in the accounting books.
"""

import base64
import re

import frappe
from frappe import _
from frappe.utils import cint, flt, fmt_money, formatdate, getdate, today

from smart_power.sp_finance import supplier_ledger as ledger
from smart_power.sp_finance import supplier_payment as payment
from smart_power.sp_stock import supply_orders as so

ENTRY, GL, INVOICE = "SP Supplier Entry", "GL Entry", "Purchase Invoice"
OPENING = "Opening Balance"
TEMPLATE = "smart_power/templates/print/supplier_statement.html"
DATE_FORMAT = "dd-MM-yyyy"
MONEY_DIGITS = 2  # sp-allow-number: piastres
ROUNDING = 0.005  # sp-allow-number: half a piastre
NOT_IN_A_NAME = re.compile(r'[\\/:*?"<>|\r\n]+')


def rights() -> dict:
	return {
		"orders": so.has_any(so.WORKERS),
		"statement": so.has_any(ledger.VIEWERS),
		"record": payment.can_record(),
		"admin": payment.is_admin(),
	}


def _check(right: str | None = None) -> dict:
	has = rights()
	if right and not has[right]:
		frappe.throw(_("Only supplier accounts open the supplier's statement."), frappe.PermissionError)
	if not has["orders"] and not has["statement"]:
		frappe.throw(_("You do not work on the suppliers."), frappe.PermissionError)
	return has


# --- the years and the companies ------------------------------------------------------------------


def _year(year: int | str | None) -> int:
	return cint(year) or getdate(today()).year


def _ends(year: int) -> tuple:
	return getdate(f"{year}-01-01"), getdate(f"{year}-12-31")


def years() -> list[int]:
	"""The last first: from the first thing written, and last year at the least."""
	now = getdate(today()).year
	firsts = [
		frappe.db.get_value(
			GL,
			{"party_type": ledger.SUPPLIER, "is_cancelled": 0},
			"posting_date",
			order_by="posting_date asc",
		),
		frappe.db.get_value(so.ORDER, {}, "order_date", order_by="order_date asc"),
		frappe.db.get_value(ENTRY, {}, "entry_date", order_by="entry_date asc"),
	]
	return list(range(now, min([now - 1, *(getdate(d).year for d in firsts if d)]) - 1, -1))


def _sums(upto, company: str | None) -> dict[str, list]:
	"""{supplier: [the balance, the last day something moved]}."""
	sources = (
		(
			GL,
			{
				"party_type": ledger.SUPPLIER,
				"company": company,
				"is_cancelled": 0,
				"posting_date": ("<=", upto),
			},
			["party", {"SUM": "credit"}, {"SUM": "debit"}, {"MAX": "posting_date"}],
		),
		(
			so.ORDER,
			{"status": so.SUPPLIED, "supplied_on": ("<=", upto)},
			["supplier", {"SUM": "total"}, {"MAX": "supplied_on"}],
		),
		(ENTRY, {"entry_date": ("<=", upto)}, ["supplier", {"SUM": "amount"}, {"MAX": "entry_date"}]),
	)
	out: dict = {}
	for doctype, filters, fields in sources:
		by = fields[0]
		for supplier, amount, *taken, last in frappe.get_all(
			doctype, filters, fields, group_by=by, order_by=by, as_list=True
		):
			row = out.setdefault(supplier, [0.0, None])
			row[0] += flt(amount) - sum(flt(t) for t in taken)
			row[1] = max(row[1] or getdate(last), getdate(last))
	return out


@frappe.whitelist()
def companies(year: int | str | None = None, company: str | None = None) -> dict:
	has = _check()
	year = _year(year)
	start, end = _ends(year)
	sums = _sums(end, company or payment.default_company()) if has["statement"] else {}
	waiting = so.waiting_counts()
	made = {}
	for supplier in frappe.get_all(so.ORDER, {"year": year}, pluck="supplier"):
		made[supplier] = made.get(supplier, 0) + 1
	rows = []
	for s in frappe.get_all(ledger.SUPPLIER, {"disabled": 0}, ["name", "supplier_name"]):
		balance, last = sums.get(s.name) or (0.0, None)
		rows.append(
			{
				"name": s.name,
				"title": s.supplier_name or s.name,
				"orders": made.get(s.name, 0),
				"waiting": waiting.get(s.name, 0),
				"balance": flt(balance, MONEY_DIGITS),
				"last": last,
				"moved": bool((last and last >= start) or made.get(s.name)),
			}
		)
	# the companies dealt with this year first, each part by its name
	rows.sort(key=lambda r: (not (r["moved"] or r["waiting"] or abs(r["balance"]) > ROUNDING), r["title"]))
	return {"year": year, "years": years(), "rights": has, "companies": rows}


@frappe.whitelist()
def company(supplier: str, year: int | str | None = None, company: str | None = None) -> dict:
	has = _check()
	year = _year(year)
	doc = frappe.get_doc(ledger.SUPPLIER, supplier)
	out = {
		"name": doc.name,
		"title": doc.supplier_name or doc.name,
		"mobile": doc.get("mobile_no"),
		"year": year,
		"years": years(),
		"rights": has,
		"orders": so.orders(supplier, year) if has["orders"] else [],
	}
	if has["statement"]:
		out["statement"] = statement(supplier, year, company)
	return out


# --- the statement --------------------------------------------------------------------------------


def statement(supplier: str, year: int, company: str | None = None) -> dict:
	company = company or payment.default_company()
	start, end = _ends(year)
	rows, carried = [], 0.0
	for row in _movements(supplier, company, end):
		if getdate(row["date"]) < start:
			carried += row["amount"] - row["payment"]
		else:
			rows.append(row)
	carried = flt(carried, MONEY_DIGITS)
	balance, opening, goods, paid = carried, carried, 0.0, 0.0
	for number, row in enumerate(rows, start=1):
		balance = flt(balance + row["amount"] - row["payment"], MONEY_DIGITS)
		row.update({"number": number, "balance": balance})
		paid += row["payment"]
		if row["kind"] == OPENING:
			opening += row["amount"]
		else:
			goods += row["amount"]
	return {
		"carried": carried,
		"opening": flt(opening, MONEY_DIGITS),
		"goods": flt(goods, MONEY_DIGITS),
		"paid": flt(paid, MONEY_DIGITS),
		"balance": balance,
		"rows": rows,
		"pending": _pending(supplier, company),
	}


def _line(date, kind: str, what: str, amount: float = 0.0, paid: float = 0.0, **more) -> dict:
	return {"date": date, "kind": kind, "what": what, "amount": flt(amount), "payment": flt(paid), **more}


def _movements(supplier: str, company: str, upto) -> list[dict]:
	rows = _of_orders(supplier, upto) + _of_ledger(supplier, company, upto) + _of_entries(supplier, upto)
	# a day's goods come before its payment, as the sheet is written
	return sorted(rows, key=lambda r: (getdate(r["date"]), r["kind"] != OPENING, bool(r["payment"])))


def _of_orders(supplier: str, upto) -> list[dict]:
	found = frappe.get_all(
		so.ORDER,
		{"supplier": supplier, "status": so.SUPPLIED, "supplied_on": ("<=", upto)},
		["name", "number", "year", "supplied_on"],
		order_by="supplied_on asc, year asc, number asc",
	)
	items: dict = {}
	for r in frappe.get_all(
		"SP Supply Order Item",
		{"parent": ("in", [o.name for o in found] or [""]), "parenttype": so.ORDER},
		["parent", "item_name", "uom", "qty", "rate", "amount"],
		order_by="parent asc, idx asc",
	):
		items.setdefault(r.parent, []).append(r)
	return [
		_line(
			o.supplied_on,
			"Order",
			r.item_name,
			r.amount,
			uom=r.uom,
			qty=r.qty,
			rate=r.rate,
			order={"name": o.name, "number": o.number, "year": o.year},
		)
		for o in found
		for r in items.get(o.name, [])
	]


def _of_entries(supplier: str, upto) -> list[dict]:
	fields = ["name", "kind", "entry_date", "description", "uom", "qty", "rate", "amount", "owner"]
	where = {"supplier": supplier, "entry_date": ("<=", upto)}
	admin = payment.is_admin()
	out = []
	for r in frappe.get_all(ENTRY, where, fields, order_by="entry_date asc, creation asc"):
		of_goods = {} if r.kind == OPENING else {"uom": r.uom, "qty": r.qty, "rate": r.rate}
		out.append(
			_line(
				r.entry_date,
				r.kind,
				r.description or _("Opening Balance of the Year"),
				r.amount,
				entry=r.name,
				can_delete=admin or r.owner == frappe.session.user,
				**of_goods,
			)
		)
	return out


def _of_ledger(supplier: str, company: str, upto) -> list[dict]:
	"""The supplier's General Ledger, a voucher at a time: an invoice is its items."""
	vouchers: dict = {}
	for line in ledger._lines(supplier, company, str(upto)):
		v = vouchers.setdefault(
			(line.voucher_type, line.voucher_no),
			frappe._dict(date=line.posting_date, credit=0.0, debit=0.0, remarks=line.remarks),
		)
		v.credit += flt(line.credit)
		v.debit += flt(line.debit)
	invoices = [name for doctype, name in vouchers if doctype == INVOICE]
	items: dict = {}
	for r in frappe.get_all(
		"Purchase Invoice Item",
		{"parent": ("in", invoices or [""])},
		["parent", "item_name", "uom", "qty", "base_net_rate", "base_net_amount"],
		order_by="parent asc, idx asc",
	):
		items.setdefault(r.parent, []).append(r)
	paid_by = _payments([name for doctype, name in vouchers if doctype == payment.ENTRY])
	out = []
	for (doctype, name), v in vouchers.items():
		link = {"doc": [doctype, name]}
		if doctype == INVOICE:
			out += _of_invoice(v, items.get(name, []), link)
		elif doctype == payment.ENTRY:
			paid = paid_by.get(name) or {}
			out.append(
				_line(
					v.date,
					"Payment",
					paid.get("what") or _("Payment"),
					paid=v.debit - v.credit,
					url=paid.get("url"),
					**link,
				)
			)
		else:
			net = v.credit - v.debit
			out.append(
				_line(v.date, "Entry", v.remarks or _("Settlement"), max(net, 0), max(-net, 0), **link)
			)
	return out


def _of_invoice(v, items: list, link: dict) -> list[dict]:
	"""Its items, what the tax adds, and what was paid on the invoice itself."""
	paid = v.debit if v.credit and v.debit else 0.0
	billed = v.credit if paid else v.credit - v.debit
	rows = [
		_line(
			v.date,
			"Invoice",
			r.item_name,
			r.base_net_amount,
			uom=r.uom,
			qty=r.qty,
			rate=r.base_net_rate,
			**link,
		)
		for r in items
	]
	rest = billed - sum(r["amount"] for r in rows)
	if abs(rest) > ROUNDING:
		rows.append(_line(v.date, "Invoice", _("Tax and Rounding") if rows else _("Invoice"), rest, **link))
	if paid:
		rows.append(_line(v.date, "Payment", _("Payment"), paid=paid, **link))
	return rows


def _payments(names: list) -> dict[str, dict]:
	"""{payment: what the statement says of it}: the account it went out of, and its receipt."""
	fields = ["name", "paid_from", "sp_receipt_photo"]
	return {
		r.name: {"what": _said(r.paid_from), "url": r.sp_receipt_photo}
		for r in frappe.get_all(payment.ENTRY, {"name": ("in", names or [""])}, fields)
	}


def _said(account: str) -> str:
	return _("Payment from {0}").format(
		frappe.get_cached_value("Account", account, "account_name") or account
	)


def _pending(supplier: str, company: str) -> list[dict]:
	"""The payments recorded and not confirmed yet: said under the statement, not counted."""
	rows = frappe.get_all(
		payment.ENTRY,
		{
			"party_type": ledger.SUPPLIER,
			"party": supplier,
			"company": company,
			"docstatus": 0,
			"sp_payment_status": payment.PENDING,
		},
		["posting_date", "paid_amount", "paid_from"],
		order_by="posting_date asc",
	)
	return [{"date": r.posting_date, "amount": flt(r.paid_amount), "what": _said(r.paid_from)} for r in rows]


# --- writing in it --------------------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
def save_entry(values: str | dict) -> str:
	"""values: supplier, kind, entry_date, description, uom, qty, rate."""
	_check("record")
	values = frappe.parse_json(values)
	fields = ("supplier", "kind", "entry_date", "description", "uom", "qty", "rate")
	doc = frappe.get_doc({"doctype": ENTRY, **{key: values.get(key) for key in fields}})
	return doc.insert(ignore_permissions=True).name  # the role is checked above


@frappe.whitelist(methods=["POST"])
def delete_entry(entry: str) -> None:
	_check("record")
	if not payment.is_admin() and frappe.db.get_value(ENTRY, entry, "owner") != frappe.session.user:
		frappe.throw(_("Only the admin, or who added it, deletes a line."), frappe.PermissionError)
	frappe.delete_doc(ENTRY, entry, ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def pay(values: str | dict) -> str:
	"""As the supplier ledger records it (supplier_payment.record_payment). What the admin records is
	confirmed already: he is the one who would confirm it."""
	name = payment.record_payment(values)
	if payment.is_admin():
		payment.confirm(name)
	return name


# --- its paper ------------------------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
def make(supplier: str, year: int | str | None = None) -> dict:
	from frappe.translate import print_language

	from smart_power.sp_sales import case_archive

	_check("statement")
	year = _year(year)
	title = frappe.db.get_value(ledger.SUPPLIER, supplier, "supplier_name") or supplier
	with print_language("ar"):
		content = case_archive.paper_pdf(page(title, year, statement(supplier, year)))
		name = (
			f"{_('Supplier Statement')} {title} {year} - {case_archive._stamp(frappe.utils.now_datetime())}"
		)
	return {
		"file_name": f"{NOT_IN_A_NAME.sub('-', name)}.pdf",
		"content": base64.b64encode(content).decode(),
	}


def page(title: str, year: int, figures: dict) -> str:
	from smart_power.sp_core.printing import ar_words, embed_image
	from smart_power.sp_stock.price_book import PAPER_FOOTER, PAPER_HEADER, footer_picture

	return frappe.get_template(TEMPLATE).render(
		{
			"s": figures,
			"title": title,
			"year": year,
			"amount": _amount,
			"day": _day,
			"words": ar_words,
			"today": today(),
			"header": embed_image(PAPER_HEADER),
			"footer": footer_picture(embed_image(PAPER_FOOTER)),
		}
	)


def _amount(value) -> str:
	whole = abs(flt(value) - round(flt(value))) < ROUNDING
	return fmt_money(flt(value), precision=0 if whole else MONEY_DIGITS)


def _day(value) -> str:
	return formatdate(value, DATE_FORMAT) if value else ""
