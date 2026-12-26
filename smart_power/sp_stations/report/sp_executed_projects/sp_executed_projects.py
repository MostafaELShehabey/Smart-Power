"""The executed projects (Eng. Mohamed, 26-12-2026): one row per station whose work is finished, with
where its execution and its money stand.

    execution   the contract, the operation and the technical close days, and the status
    money       agreed, collected (confirmed), remaining and overdue: the station's own figures, as in
                Customer Balances (AR1); paid in full, late, or still owing
    the admin   also the actual cost and the profit, as in the station financial position (R1)

Filters: the year it was finished in, the money's status, and the projects still under way too. Each
user sees the stations their work opens (SP Station row rule)."""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

from smart_power.sp_finance.balances import overdue
from smart_power.sp_finance.station_position import VIEWERS

STATION = "SP Station"
EXECUTED = ("Technically closed", "Financially closed")
PAID, LATE, OWES = "Paid in Full", "Overdue", "Still Owing"
NARROW, MONEY, NAME = 110, 130, 180  # sp-allow-number: column widths in pixels


def execute(filters: dict | None = None):
	sees_cost = frappe.session.user == "Administrator" or bool(set(VIEWERS) & set(frappe.get_roles()))
	return columns(sees_cost), rows(frappe._dict(filters or {}), sees_cost)


def rows(filters: dict, sees_cost: bool) -> list[dict]:
	from smart_power.sp_stations.costing import actual_cost

	where = {"status": ("!=", "Cancelled") if cint(filters.get("under_way")) else ("in", EXECUTED)}
	out = []
	for name in frappe.get_list(STATION, where, pluck="name", order_by="tech_closed_on desc, name desc"):
		doc = frappe.get_doc(STATION, name)
		if filters.get("year") and (
			not doc.tech_closed_on or getdate(doc.tech_closed_on).year != cint(filters.year)
		):
			continue
		late = overdue(doc)
		money = PAID if flt(doc.remaining_amount) <= 0 else LATE if late > 0 else OWES
		if filters.get("money") and filters.money != money:
			continue
		row = {
			"station": doc.name,
			"customer_name": doc.customer_name or doc.customer,
			"systems": doc.systems_summary,
			"capacity_kw": flt(doc.capacity_kw_total),
			"contract_date": doc.contract_date,
			"tech_closed_on": doc.tech_closed_on,
			"operation_date": doc.operation_date,
			"status": _(doc.status),
			"agreed": flt(doc.agreed_amount),
			"collected": flt(doc.paid_amount),
			"remaining": flt(doc.remaining_amount),
			"overdue": late,
			"money": _(money),
			"money_key": money,
		}
		if sees_cost:
			row["actual_cost"] = actual_cost(doc.name)["total"]
			row["profit"] = row["agreed"] - row["actual_cost"]
		out.append(row)
	return out


def columns(sees_cost: bool) -> list[dict]:
	money = {"fieldtype": "Currency", "width": MONEY}
	date = {"fieldtype": "Date", "width": NARROW}
	out = [
		{
			"fieldname": "station",
			"label": _("Station"),
			"fieldtype": "Link",
			"options": STATION,
			"width": NARROW,
		},
		{"fieldname": "customer_name", "label": _("Customer"), "fieldtype": "Data", "width": NAME},
		{"fieldname": "systems", "label": _("Systems"), "fieldtype": "Data", "width": NAME},
		{"fieldname": "capacity_kw", "label": _("Capacity (kW)"), "fieldtype": "Float", "width": NARROW},
		{"fieldname": "contract_date", "label": _("Contract Date"), **date},
		{"fieldname": "tech_closed_on", "label": _("Technically Closed On"), **date},
		{"fieldname": "operation_date", "label": _("Operation Date"), **date},
		{"fieldname": "status", "label": _("Execution Status"), "fieldtype": "Data", "width": NARROW},
		{"fieldname": "agreed", "label": _("Agreed"), **money},
		{"fieldname": "collected", "label": _("Collected"), **money},
		{"fieldname": "remaining", "label": _("Remaining"), **money},
		{"fieldname": "overdue", "label": _("Overdue"), **money},
		{"fieldname": "money", "label": _("Financial Status"), "fieldtype": "Data", "width": NARROW},
	]
	if sees_cost:
		out += [
			{"fieldname": "actual_cost", "label": _("Actual Cost"), **money},
			{"fieldname": "profit", "label": _("Profit"), **money},
		]
	return out
