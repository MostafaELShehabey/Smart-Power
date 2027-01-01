"""«كشف حساب العميل» of a project (Eng. Mohamed, 1-1-2027): a paper for the customer himself, printed or sent
to him, of where his money stands.

    make(station)      the PDF, for the project's screen: {"file_name", "content" in base64}
    pdf(station)       the same PDF opened by its address (the customer balances report)

It says the agreed price with what was added to it or taken off, the agreed way of payment, every payment
with its date and what was left after it, and what remains. Nothing of the company's own is on it: no cost,
no note of the staff, no bank account. A payment that is not confirmed yet is said apart and not counted.

Whoever sees what remains of the project makes it: the admin, Amira and Aya for their own projects, and who
follows the collection, for whom it is the one place that says the agreed price and the payments. It is
always in Arabic, on the company's own paper (the print rules).
"""

import base64
import re

import frappe
from frappe import _
from frappe.utils import flt, fmt_money, formatdate, getdate, strip_html, today

from smart_power.sp_stations import project_board as pb
from smart_power.sp_stations import project_rights as pr

TEMPLATE = "smart_power/templates/print/customer_statement.html"
DATE_FORMAT = "dd-MM-yyyy"
CONFIRMED, PENDING = "Confirmed", "Pending"
NOT_IN_A_NAME = re.compile(r'[\\/:*?"<>|\r\n]+')
ROUNDING = 0.005  # sp-allow-number: half a piastre


def allowed(doc) -> bool:
	return pr.rights()["remaining"] and doc.status != pb.CANCELLED


def project(station: str):
	"""The project, for whom its statement is made."""
	doc = pb._station(station)
	if doc.status == pb.CANCELLED:
		frappe.throw(_("Project {0} is cancelled.").format(doc.name))
	if not allowed(doc):
		frappe.throw(_("You do not see the money of this project."), frappe.PermissionError)
	return doc


@frappe.whitelist(methods=["POST"])
def make(station: str) -> dict:
	name, content = _made(station)
	return {"file_name": name, "content": base64.b64encode(content).decode()}


@frappe.whitelist(methods=["GET"])
def pdf(station: str) -> None:
	name, content = _made(station)
	frappe.local.response.filename = name
	frappe.local.response.filecontent = content
	frappe.local.response.type = "download"
	frappe.local.response.display_content_as = "inline"


def _made(station: str) -> tuple[str, bytes]:
	from frappe.translate import print_language

	from smart_power.sp_sales import case_archive

	doc = project(station)
	with print_language("ar"):
		title = " - ".join((_("Customer Statement"), doc.customer_name or doc.customer or doc.name))
		content = case_archive.paper_pdf(page(doc))
	name = f"{title} - {case_archive._stamp(frappe.utils.now_datetime())}"
	return f"{NOT_IN_A_NAME.sub('-', name)}.pdf", content


def page(doc) -> str:
	from smart_power.sp_core.printing import ar_words, embed_image
	from smart_power.sp_stock.price_book import PAPER_FOOTER, PAPER_HEADER, footer_picture

	return frappe.get_template(TEMPLATE).render(
		{
			"s": figures(doc),
			"amount": _amount,
			"day": _day,
			"words": ar_words,
			"today": today(),
			"header": embed_image(PAPER_HEADER),
			"footer": footer_picture(embed_image(PAPER_FOOTER)),
		}
	)


def figures(doc) -> dict:
	"""What the paper says; the payments and the agreed price are the project's own screen's."""
	contract, payments = pb._contract(doc), pb._payments(doc)
	net = contract["net"]
	paid = _paid(payments)
	left = net
	for r in paid:
		left -= r["amount"]
		r["left"] = max(left, 0.0)
	terms = _terms(doc)
	return {
		"customer": doc.customer_name or doc.customer,
		"number": f"{pb._number(doc.name)} / {pb._year(doc)}",
		"location": doc.location_text,
		"system": doc.systems_summary,
		"kw": flt(doc.capacity_kw_total),
		"contract_date": doc.contract_date,
		"original": contract["original"],
		"changes": [
			{
				"date": c.posting_date,
				"items": "، ".join(line.item_name for line in c["lines"] if line.item_name),
				"amount": flt(c.delta_amount),
			}
			for c in contract["changes"]
		],
		"discount": contract["discount"],
		"agreed": net,
		"terms": terms,
		"next": next((t for t in terms if t["left"] > ROUNDING), None),
		"rows": paid,
		"paid": payments["paid"],
		"waiting": _waiting(payments["rows"]),
		"remaining": payments["remaining"],
	}


def _paid(payments: dict) -> list[dict]:
	"""Every payment that is counted, by its date; they add up to what is paid."""
	rows = [
		{"date": r.work_date, "amount": flt(r.amount), "what": r.method, "deposit": r.is_deposit}
		for r in payments["rows"]
		if r.status == CONFIRMED and not r.third_party
	]
	if payments["opening"]:
		rows.insert(0, {"date": None, "amount": payments["opening"], "what": _("Earlier Payments")})
	if abs(payments["direct"]) > ROUNDING:
		rows.append({"date": None, "amount": payments["direct"], "what": _("Other Payments and Settlements")})
	return rows


def _waiting(rows: list) -> list[dict]:
	"""What the customer gave and is not in what is paid, so that he finds it on the paper."""
	out = []
	for r in rows:
		if r.status == PENDING:
			said = _("Under review, not counted yet")
		elif r.status == CONFIRMED and r.third_party:
			said = _("Paid directly to {0}, not counted above").format(r.third_party)
		else:
			continue
		out.append({"date": r.work_date, "amount": flt(r.amount), "what": r.method, "said": said})
	return out


def _terms(doc) -> list[dict]:
	stages = pb._stages(doc, False)
	return [
		{**t, "description": strip_html(t["description"] or "").strip(), "said": _said(t)}
		for t in pb._terms(doc, stages)
	]


def _said(term: dict) -> str:
	if term["left"] <= ROUNDING:
		return _("Settled")
	if term["due_date"] and getdate(term["due_date"]) < getdate(today()):
		return _("Past Its Date")
	return _("Settled in Part") if term["paid"] > ROUNDING else _("Not Settled Yet")


def _amount(value) -> str:
	whole = abs(flt(value) - round(flt(value))) < ROUNDING
	return fmt_money(flt(value), precision=0 if whole else 2)  # sp-allow-number: piastres


def _day(value) -> str:
	return formatdate(value, DATE_FORMAT) if value else ""
