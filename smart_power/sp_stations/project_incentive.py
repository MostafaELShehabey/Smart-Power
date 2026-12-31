"""«حافز العاملين» of a project (Eng. Mohamed, 30-12-2026): a part of the expected profit that the admin
sets, and shares out between the employees he names.

    save(station, values)     the part (a percent of the profit, or an amount) and each one's share of it (a
                              percent of the part, or an amount)
    view(doc)                 what the project's screen shows of it
    summary(stations)         the incentives of the year's projects, by employee and by project
    settle(station)           it becomes due once the customer has paid the whole price; its amounts are
                              fixed then. It is not due any more when a payment is taken back before it is paid
    due_for(employee, …)      what an employee's line of the month's payroll takes
    mark(payroll)             the shares a submitted payroll paid; unmark(payroll) when it is cancelled

A share is paid once, in the payroll (SP Staff Payroll) of the month it became due, or of the next one. Only
the admin sees and sets it.
"""

import frappe
from frappe import _
from frappe.utils import flt, get_last_day, getdate, today

from smart_power.sp_stations import project_rights as pr

INCENTIVE, SHARE, STATION = "SP Project Incentive", "SP Project Incentive Share", "SP Station"
EMPLOYEE = "Employee"
PERCENT, AMOUNT = "Percent", "Amount"
CANCELLED = "Cancelled"
MONEY_DIGITS = 2  # sp-allow-number: piastres
ROUNDING = 0.05  # sp-allow-number: the piastres that rounding the shares leaves


def _admin() -> None:
	if not pr.is_admin():
		frappe.throw(_("Only the admin sets the incentive of a project."), frappe.PermissionError)


def amounts(doc, profit: float | None) -> tuple:
	"""(the part, [each share]); None for what is not known before the project's costs are written."""
	pool = _of(doc.pool_type, doc.pool_value, None if profit is None else max(profit, 0.0))
	return pool, [_of(s.share_type, s.share_value, pool) for s in doc.shares]


def _of(kind: str, value: float, whole: float | None) -> float | None:
	if kind == AMOUNT:
		return flt(value, MONEY_DIGITS)
	return None if whole is None else flt(whole * flt(value) / 100, MONEY_DIGITS)


def _profit(station) -> float | None:
	from smart_power.sp_stations.project_board import expected_profit

	return expected_profit(station)


def _kept(station: str):
	name = frappe.db.get_value(INCENTIVE, {"station": station})
	return frappe.get_doc(INCENTIVE, name) if name else None


@frappe.whitelist(methods=["POST"])
def save(station: str, values: str | dict) -> None:
	from smart_power.sp_stations.project_board import _station

	_admin()
	doc = _station(station)
	values = frappe._dict(frappe.parse_json(values))
	kept = _kept(doc.name) or frappe.new_doc(INCENTIVE)
	_not_paid(kept)
	kept.update({"station": doc.name, "pool_type": values.pool_type, "pool_value": flt(values.pool_value)})
	kept.due_on = None
	kept.set("shares", [])
	for r in values.shares or []:
		kept.append("shares", {key: r.get(key) for key in ("employee", "share_type", "share_value")})
	_check(kept, _profit(doc))
	_put(kept, _profit(doc))
	kept.save()
	settle(doc.name)


@frappe.whitelist(methods=["POST"])
def remove(station: str) -> None:
	_admin()
	kept = _kept(station)
	if kept:
		_not_paid(kept)
		frappe.delete_doc(INCENTIVE, kept.name)


def _not_paid(doc) -> None:
	if any(s.payroll for s in doc.shares or []):
		frappe.throw(_("The incentive of this project is already paid in a payroll."))


def _check(doc, profit: float | None) -> None:
	if doc.pool_type not in (PERCENT, AMOUNT) or flt(doc.pool_value) <= 0:
		frappe.throw(_("Write the part of the profit that goes to the staff."))
	if doc.pool_type == PERCENT and flt(doc.pool_value) > 100:
		frappe.throw(_("The percent is not more than 100."))
	seen = set()
	for s in doc.shares:
		if not s.employee or s.share_type not in (PERCENT, AMOUNT) or flt(s.share_value) <= 0:
			frappe.throw(_("Choose each employee and write their share."))
		if s.employee in seen:
			frappe.throw(_("{0} is in the incentive twice.").format(_name(s.employee)))
		seen.add(s.employee)
	pool, shares = amounts(doc, profit)
	if pool is not None and profit is not None and pool > max(profit, 0.0) + ROUNDING:
		frappe.throw(
			_("The incentive is more than the expected profit: {0}.").format(
				frappe.format(profit, "Currency")
			)
		)
	percents = sum(flt(s.share_value) for s in doc.shares if s.share_type == PERCENT)
	given = sum(flt(a) for a in shares)
	if percents > 100 or (pool is not None and given > pool + ROUNDING):
		frappe.throw(_("The shares are more than the incentive itself."))


def _name(employee: str) -> str:
	return frappe.db.get_value(EMPLOYEE, employee, "employee_name") or employee


def _put(doc, profit: float | None) -> bool:
	"""Writes the amounts; whether all of them are known."""
	pool, shares = amounts(doc, profit)
	doc.pool_amount = flt(pool)
	for s, amount in zip(doc.shares, shares, strict=True):
		s.employee_name = _name(s.employee)
		s.amount = flt(amount)
	return pool is not None and None not in shares


def settle(station: str) -> None:
	"""After the project's money or costs change."""
	kept = _kept(station)
	if not kept or any(s.payroll for s in kept.shares):
		return
	doc = frappe.get_doc(STATION, station)
	paid = doc.status != CANCELLED and flt(doc.agreed_amount) > 0 and flt(doc.remaining_amount) <= ROUNDING
	if paid and kept.due_on:
		return  # fixed since it became due
	known = _put(kept, _profit(doc))
	kept.due_on = today() if paid and known and kept.shares else None
	kept.flags.ignore_permissions = True
	kept.save()


def view(doc) -> dict:
	"""Only for the admin (project_board.project)."""
	kept = _kept(doc.name)
	return {"people": people(), "set": bool(kept), **(_shown(doc, kept) if kept else {})}


def _shown(doc, kept) -> dict:
	profit = _profit(doc)
	pool, shares = amounts(kept, profit)
	if kept.due_on:
		pool, shares = kept.pool_amount, [s.amount for s in kept.shares]
	months = _months({s.payroll for s in kept.shares if s.payroll})
	return {
		"pool_type": kept.pool_type,
		"pool_value": kept.pool_value,
		"pool": pool,
		"due_on": kept.due_on,
		"paid": any(s.payroll for s in kept.shares),
		"shares": [
			{
				"employee": s.employee,
				"name": s.employee_name,
				"share_type": s.share_type,
				"share_value": s.share_value,
				"amount": amount,
				"month": months.get(s.payroll),
			}
			for s, amount in zip(kept.shares, shares, strict=True)
		],
	}


def summary(stations: list) -> dict | None:
	"""Only for the admin (project_board.register): «حافز العاملين» of the year's projects, what each
	employee was paid of it, what is due to them, and what waits for the customers to pay."""
	kept = frappe.get_all(INCENTIVE, {"station": ("in", stations or [""])}, ["name", "station"])
	projects, staff = [], {}
	for row in sorted(kept, key=lambda r: r.station, reverse=True):
		doc = frappe.get_doc(STATION, row.station)
		if doc.status == CANCELLED:
			continue
		shown = _shown(doc, frappe.get_doc(INCENTIVE, row.name))
		projects.append(
			{
				"name": doc.name,
				"customer": doc.customer_name,
				"pool": shown["pool"],
				"due_on": shown["due_on"],
				"paid": bool(shown["shares"]) and all(s["month"] for s in shown["shares"]),
				"remaining": flt(doc.remaining_amount),
			}
		)
		for s in shown["shares"]:
			one = staff.setdefault(s["employee"], {"name": s["name"], "paid": 0.0, "due": 0.0, "waits": 0.0})
			state = "paid" if s["month"] else "due" if shown["due_on"] else "waits"
			one[state] += flt(s["amount"])
	return {"projects": projects, "staff": sorted(staff.values(), key=lambda e: e["name"])}


def _months(payrolls: set) -> dict:
	rows = frappe.get_all("SP Staff Payroll", {"name": ("in", list(payrolls) or [""])}, ["name", "month"])
	return {r.name: r.month for r in rows}


def people() -> list[dict]:
	"""Those the monthly payroll pays: the winch's crew has its own salaries."""
	from smart_power.sp_finance.staff_payroll import staff

	return [{"employee": r.name, "name": r.employee_name} for r in staff()]


# --- the month's payroll ---------------------------------------------------------------------------


def _due(month) -> list:
	"""The shares due by the end of the month and not paid yet."""
	due = frappe.get_all(
		INCENTIVE,
		[
			["due_on", "is", "set"],
			["due_on", "<=", get_last_day(getdate(month))],
		],  # an empty date is before any
		pluck="name",
	)
	return frappe.get_all(
		SHARE,
		{"parent": ("in", due or [""]), "parenttype": INCENTIVE, "payroll": ("is", "not set")},
		["name", "employee", "amount"],
	)


def due_for(employee: str, month) -> float:
	return sum(flt(s.amount) for s in _due(month) if s.employee == employee)


def mark(payroll) -> None:
	on_it = {row.employee for row in payroll.lines}
	for s in _due(payroll.month):
		if s.employee in on_it:
			frappe.db.set_value(SHARE, s.name, "payroll", payroll.name)


def unmark(payroll) -> None:
	for name in frappe.get_all(SHARE, {"payroll": payroll.name}, pluck="name"):
		frappe.db.set_value(SHARE, name, "payroll", None)
