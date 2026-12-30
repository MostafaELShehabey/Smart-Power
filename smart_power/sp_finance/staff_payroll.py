"""The staff's monthly payroll (Eng. Mohamed, 20-12-2026): the office and site staff, apart from the
winch and Jumbo crew, whose salaries stay in the winch's Crew Salary (SP-181).

One payroll (SP Staff Payroll) a month, a line for each employee: the basic salary (the employee's
monthly salary when a new line leaves it empty; a zero that was typed stays zero), the incentives,
what is due to them of the projects' incentives (sp_stations.project_incentive), the deductions and the net. Each line is on the
employee's center: Indirect (the office), Projects, Showroom, Winch or Jumbo, so each center's
profit carries its people (SP Center PnL).

    submitted   Dr Staff Salaries / Cr the account it was paid from, each line's net on its
                center                                                       (event Staff Salary)

An employee is paid once a month: not twice on payrolls, nor on a payroll and a crew salary.
Cancelling the payroll cancels its entries (posting.cancel_postings). Who: the HR and payroll
role and the admin record and submit it; the accountant reads it.
"""

import frappe
from frappe import _
from frappe.utils import flt, get_first_day, getdate

from smart_power.sp_finance.centers import INDIRECT, JUMBO, PROJECTS, SHOWROOM, WINCH, center
from smart_power.sp_finance.posting import post
from smart_power.sp_finance.queries import picker_accounts

PAYROLL, LINE = "SP Staff Payroll", "SP Staff Payroll Line"
CREW_SALARY, EMPLOYEE = "SP Crew Salary", "Employee"
EVENT, ACCOUNT = "Staff Salary", "Staff Salaries"
CENTER_KEYS = {
	"Indirect": INDIRECT,
	"Projects": PROJECTS,
	"Showroom": SHOWROOM,
	"Winch": WINCH,
	"Jumbo": JUMBO,
}
CANCELLED_DOC = 2  # sp-allow-number: Frappe's docstatus of a cancelled document
PENNY = 0.005  # sp-allow-number: half a piastre, rounding


def validate(doc) -> None:
	from smart_power.sp_core.workers import fill_worker
	from smart_power.sp_stations.project_incentive import due_for

	doc.month = get_first_day(getdate(doc.month))
	if not doc.lines:
		frappe.throw(_("Add the employees of the payroll."))
	seen = set()
	for row in doc.lines:
		fill_worker(row)  # the name from the server: HR's Employee list is not read by the form
		if row.employee in seen:
			frappe.throw(_("{0} is twice on the payroll.").format(row.employee_name or row.employee))
		seen.add(row.employee)
		# a new line that names no basic salary takes the employee's; a typed zero (unpaid leave)
		# and a saved line stay as they are
		fresh = doc.is_new() or not row.name or not frappe.db.exists(LINE, row.name)
		if fresh and row.get("basic_salary") is None:
			row.basic_salary = _monthly_salary(row.employee)
		# the shares of the projects' incentives that became due and are not paid yet (30-12-2026)
		row.project_incentives = due_for(row.employee, doc.month)
		earned = flt(row.basic_salary) + flt(row.incentives) + flt(row.project_incentives)
		row.net_amount = earned - flt(row.deductions)
		if flt(row.basic_salary) < 0 or flt(row.incentives) < 0 or flt(row.deductions) < 0:
			frappe.throw(_("{0}: no amount below zero.").format(row.employee_name or row.employee))
		if row.net_amount < -PENNY:
			frappe.throw(
				_("{0}: the deductions are more than the salary.").format(row.employee_name or row.employee)
			)
		_paid_once(doc, row)
	doc.total_basic = sum(flt(r.basic_salary) for r in doc.lines)
	doc.total_incentives = sum(flt(r.incentives) + flt(r.project_incentives) for r in doc.lines)
	doc.total_deductions = sum(flt(r.deductions) for r in doc.lines)
	doc.total_net = sum(flt(r.net_amount) for r in doc.lines)
	if doc.docstatus == 0 and not _may_pay_from(doc):
		frappe.throw(_("Paid From: choose an official account, or your own cash or custody."))


def _may_pay_from(doc) -> bool:
	"""An official account, or the cash or custody of the one who records the payroll: another
	user (the admin correcting a line) saves it with the account its owner chose."""
	holders = {frappe.session.user, doc.owner or frappe.session.user}
	return any(doc.paid_from in picker_accounts(doc.company, user) for user in holders)


def _monthly_salary(employee: str | None) -> float:
	return flt(frappe.db.get_value(EMPLOYEE, employee, "sp_monthly_salary")) if employee else 0.0


def _paid_once(doc, row) -> None:
	who = row.employee_name or row.employee
	month = frappe.format(doc.month, "Date")
	other = frappe.db.sql(
		"""select p.name from `tabSP Staff Payroll` p join `tabSP Staff Payroll Line` l on l.parent = p.name
		where l.employee = %s and p.month = %s and p.docstatus < %s and p.name != %s limit 1""",
		(row.employee, doc.month, CANCELLED_DOC, doc.name or ""),
	)
	if other:
		frappe.throw(_("{0} is already on the payroll of {1}: {2}.").format(who, month, other[0][0]))
	crew = frappe.db.exists(
		CREW_SALARY, {"employee": row.employee, "month": doc.month, "docstatus": ("!=", CANCELLED_DOC)}
	)
	if crew:
		frappe.throw(_("{0} already has the crew salary of {1}: {2}.").format(who, month, crew))


def on_cancel(doc) -> None:
	from smart_power.sp_stations.project_incentive import unmark

	unmark(doc)


def on_submit(doc) -> None:
	from smart_power.sp_stations.project_incentive import mark

	mark(doc)
	month = frappe.format(doc.month, "Date")
	frappe.flags.sp_system_posting = True  # the posting is the system's (SP-26)
	try:
		for row in doc.lines:
			if flt(row.net_amount) <= PENNY:
				continue
			cost_center = center(CENTER_KEYS.get(row.center, INDIRECT), doc.company)
			post(
				EVENT,
				doc,
				flt(row.net_amount),
				company=doc.company,
				posting_date=doc.work_date,
				remark=_("Salary of {0} for {1}").format(row.employee_name or row.employee, month),
				cost_center=cost_center,
				debit_center=cost_center,
				credit_center=cost_center,
				credit_account=doc.paid_from,
			)
	finally:
		frappe.flags.sp_system_posting = False


@frappe.whitelist()
def monthly_salary(employee: str) -> float:
	"""The employee's monthly salary, for the line he is picked on: the payroll's roles may not
	read HR's Employee list, so the form does not fetch it."""
	frappe.has_permission(PAYROLL, "create", throw=True)
	return _monthly_salary(employee)


@frappe.whitelist()
def employees(company: str | None = None) -> list[dict]:
	"""The active employees with a monthly salary, for a new payroll: not the crew, whose salaries
	are the winch's."""
	frappe.has_permission(PAYROLL, "create", throw=True)
	return [
		{"employee": r.name, "employee_name": r.employee_name, "basic_salary": flt(r.sp_monthly_salary)}
		for r in staff(company)
	]


def staff(company: str | None = None) -> list:
	crew = set(frappe.get_all(CREW_SALARY, pluck="employee", distinct=True))
	filters = {"status": "Active", **({"company": company} if company else {})}
	fields = ["name", "employee_name", "sp_monthly_salary", "sp_is_daily_worker"]
	rows = frappe.get_all(EMPLOYEE, filters, fields, order_by="employee_name")
	return [r for r in rows if r.name not in crew and not r.sp_is_daily_worker]


def seed_account_map(company: str) -> None:
	"""The Staff Salary row of the Account Map, once; the admin can change it."""
	from smart_power.constants import SETTINGS_DOCTYPE
	from smart_power.sp_finance.accounts import OFFICIAL

	settings = frappe.get_single(SETTINGS_DOCTYPE)
	if any(r.event == EVENT for r in settings.account_map):
		return
	debit = frappe.db.get_value("Account", {"company": company, "account_name": ACCOUNT, "is_group": 0})
	official = frappe.db.get_value(
		"Account",
		{"company": company, "sp_account_kind": OFFICIAL, "is_group": 0, "disabled": 0},
		order_by="account_name asc",
	)
	cc = frappe.get_cached_value("Company", company, "cost_center")
	if not (debit and official and cc):
		return
	settings.append(
		"account_map",
		{
			"event": EVENT,
			"debit_account": debit,
			"debit_center_rule": "From document",
			"debit_cost_center": cc,
			"credit_account": official,
			"credit_center_rule": "From document",
			"credit_cost_center": cc,
			"project_rule": "None",
			"note": "The credit is the account the salaries were paid from; the center is each line's.",
		},
	)
	settings.flags.ignore_permissions = True
	settings.save()
