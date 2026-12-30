"""«طريقة الدفع المتفق عليها» changed after the contract (Eng. Mohamed, 30-12-2026): a payment put off,
taken away, divided or added, as agreed with the customer.

    save_terms(station, rows, basis, agreed_on)   the whole plan as it is now: [{"name", "due_date",
                                                  "amount", "description"}], a new payment with no name
    changes(station)                              every change: who, when, on what basis, before and after

The payments always add up to the agreed price: what changes the price itself is a change order. The basis
(the meeting, the call) is always written, and is kept with the plan as it was (SP Terms Change). Only the
admin changes the plan. What the customer has paid covers the payments by their dates, the oldest first
(installments.allocation).
"""

import json

import frappe
from frappe import _
from frappe.utils import flt, getdate, today

from smart_power.sp_stations import project_board as pb
from smart_power.sp_stations import project_rights as pr
from smart_power.sp_stations.change_order import (
	MONEY_DIGITS,
	ROUNDING,
	SUBMITTED,
	_contract_total,
	_renumber,
	row_amounts,
)

CHANGE = "SP Terms Change"


@frappe.whitelist(methods=["POST"])
def save_terms(station: str, rows: str | list, basis: str, agreed_on: str | None = None) -> str:
	doc = pb._station(station)
	if not pr.is_admin():
		frappe.throw(_("Only the admin changes the agreed way of payment."), frappe.PermissionError)
	if doc.status == pb.CANCELLED:
		frappe.throw(_("Project {0} is cancelled.").format(doc.name))
	if not doc.sales_order:
		frappe.throw(_("The project has no contract yet."))
	basis = (basis or "").strip()
	if not basis:
		frappe.throw(_("Write what the change is based on."), frappe.MandatoryError)
	before = _plan(doc.sales_order)
	rows = _checked(doc, frappe.parse_json(rows), before)
	_write(doc.sales_order, rows, before)
	after = _plan(doc.sales_order)
	change = frappe.get_doc(
		{
			"doctype": CHANGE,
			"station": doc.name,
			"basis": basis,
			"agreed_on": getdate(agreed_on or today()),
			"before": json.dumps(_shown(before)),
			"after": json.dumps(_shown(after)),
		}
	).insert()
	from smart_power.sp_stations.money import refresh

	refresh(doc.name)  # the next due and what is late follow the new dates
	doc.add_comment("Info", _("The agreed way of payment was changed: {0}").format(basis))
	return change.name


def _plan(sales_order: str) -> list:
	return frappe.get_all(
		pb.ROW,
		{"parent": sales_order, "parenttype": pb.SO},
		["name", "due_date", "payment_amount", "paid_amount", "description"],
		order_by="due_date asc, idx asc",
	)


def _shown(plan: list) -> list:
	return [{"due_date": str(r.due_date or ""), "amount": flt(r.payment_amount)} for r in plan]


def _checked(doc, rows: list, before: list) -> list:
	"""The new plan, by its dates; refused when it does not hold."""
	there = {r.name: r for r in before}
	out, days = [], set()
	starts = getdate(frappe.db.get_value(pb.SO, doc.sales_order, "transaction_date"))
	for r in rows or []:
		r = frappe._dict(r)
		amount = flt(r.amount, MONEY_DIGITS)
		if not r.due_date or amount <= 0:
			frappe.throw(_("Each payment has a date and an amount."))
		day = getdate(r.due_date)
		shown = frappe.format(day, "Date")
		if day < starts:
			frappe.throw(_("The payment of {0} is before the contract's date.").format(shown))
		if day in days:
			frappe.throw(_("Two payments are on {0}: put them together, or change a date.").format(shown))
		days.add(day)
		if r.name:
			kept = there.pop(r.name, None)
			if not kept:
				frappe.throw(_("This payment is not in the project's contract."))
			if amount < flt(kept.paid_amount) - ROUNDING:
				frappe.throw(
					_("{0} is posted in the books on the payment of {1}: it is not made less.").format(
						frappe.format(kept.paid_amount, "Currency"), shown
					)
				)
		text = (r.description or "").strip() or None
		out.append(frappe._dict(name=r.name, due_date=day, amount=amount, description=text))
	posted = next((r for r in there.values() if flt(r.paid_amount) > ROUNDING), None)
	if posted:
		frappe.throw(
			_("The payment of {0} has money posted on it in the books: it is not taken away.").format(
				frappe.format(posted.due_date, "Date")
			)
		)
	total = _contract_total(doc.sales_order)
	planned = sum(r.amount for r in out)
	if abs(planned - total) > ROUNDING:
		frappe.throw(
			_("The payments add up to {0}, and the agreed price is {1}.").format(
				frappe.format(planned, "Currency"), frappe.format(total, "Currency")
			)
		)
	return sorted(out, key=lambda r: r.due_date)


def _write(sales_order: str, rows: list, before: list) -> None:
	there = {r.name: r for r in before}
	total = sum(r.amount for r in rows)
	rate = flt(frappe.db.get_value(pb.SO, sales_order, "conversion_rate")) or 1
	kept = {r.name for r in rows if r.name}
	for name in there:
		if name not in kept:
			frappe.db.delete(pb.ROW, {"name": name})
	for idx, r in enumerate(rows, start=1):
		old = there.get(r.name)
		values = {
			"idx": idx,
			"due_date": r.due_date,
			"description": r.description,
			**row_amounts(r.amount, flt(old.paid_amount) if old else 0, total, rate),
		}
		if not old:
			new = {"doctype": pb.ROW, "parent": sales_order, "parenttype": pb.SO, "docstatus": SUBMITTED}
			frappe.get_doc({**new, "parentfield": "payment_schedule", **values}).db_insert()
			continue
		if getdate(old.due_date) != r.due_date:
			values.update(sp_due_alerted=0, sp_overdue_alerted=0)  # its new date is reminded of again
		frappe.db.set_value(pb.ROW, r.name, values, update_modified=False)
	_renumber(sales_order)
	frappe.clear_document_cache(pb.SO, sales_order)


def changes(station: str) -> list[dict]:
	rows = frappe.get_all(
		CHANGE,
		{"station": station},
		["name", "owner", "creation", "agreed_on", "basis", "before", "after"],
		order_by="creation desc",
	)
	return [
		{
			"by": pb.st._name(r.owner),
			"on": getdate(r.creation),
			"agreed_on": r.agreed_on,
			"basis": r.basis,
			"before": json.loads(r.before or "[]"),
			"after": json.loads(r.after or "[]"),
		}
		for r in rows
	]
