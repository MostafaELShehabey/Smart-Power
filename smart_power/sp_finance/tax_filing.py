"""The taxes' file (Eng. Mohamed, 20-12-2026): each tax or insurance filing to follow, with its last
day, whether it was filed and paid, and the filing and the receipt attached to it.

- A filing is Due, then Filed (the filing date), then Paid (the payment date). Filed and Paid
  need their dates, given today when left empty.
- The tax paid itself is an expense (SP Expense, its type the tax's): this follows the filing.
- A daily reminder to the responsible, the tax and insurance role, the accountant and the admin:
  a week before the last day, the day before, on the day and the day after it, while still Due.
"""

import frappe
from frappe import _
from frappe.utils import date_diff, getdate, today

FILING, DUE, FILED, PAID = "SP Tax Filing", "Due", "Filed", "Paid"
EVENT = "tax_filing_due"
WEEK, DAY, ON_THE_DAY, LATE = 7, 1, 0, -1  # sp-allow-number: the days before the last day it reminds
REMIND_DAYS = (WEEK, DAY, ON_THE_DAY, LATE)
ROLES = ("SP Tax Insurance", "SP Accountant", "SP Admin")


def validate(doc) -> None:
	if getdate(doc.period_to) < getdate(doc.period_from):
		frappe.throw(_("The period ends before it starts."))
	if doc.status in (FILED, PAID) and not doc.filed_on:
		doc.filed_on = today()
	if doc.status == PAID and not doc.paid_on:
		doc.paid_on = today()


def remind() -> list[str]:
	"""The Due filings a reminder day falls on today; returns them."""
	from smart_power.notify import send
	from smart_power.sp_sales.quote_request import _users_with

	staff = set()
	for role in ROLES:
		staff.update(_users_with(role))
	reminded = []
	fields = ["name", "tax_type", "due_date", "responsible"]
	for row in frappe.get_all(FILING, {"status": DUE}, fields):
		left = date_diff(row.due_date, today())
		if left not in REMIND_DAYS:
			continue
		send(
			EVENT,
			{row.responsible, *staff},
			FILING,
			row.name,
			lambda row=row, left=left: (
				_("The {0} filing was due on {1}: file it now.")
				if left < 0
				else _("The {0} filing is due on {1}.")
			).format(_(row.tax_type), frappe.format(getdate(row.due_date), "Date")),
		)
		reminded.append(row.name)
	return reminded
