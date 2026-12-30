"""Who sees which projects, and what of each (Eng. Mohamed, 30-12-2026).

    scope()        "All", "Own" (the projects whose quote the user made, or put on the system), or ""
    rights()       what the user sees of a project they open
    mine(rows)     the projects of a list the user opens
    opens(doc)     whether they open this one

It is the admin's table in Smart Power Settings, «Station Tabs by Role», its columns of the projects
screen: a user has what any of their roles has, and the admin has everything. The seed is his own words:

    أميرة، آية     their own projects: agreed, the quote, paid, remaining, the estimated cost; no profit
    كاميليا        every project: what remains and the way of payment, for the collection
    مصطفى         every project: the stages, the photos and the customer's file; no money
    the others    no projects screen: the customer's file is in «عروض الأسعار», each by their own work

A project's full record follows the same table (30-12-2026): who works in it opens it, Amira and Aya
theirs only, and whoever has the projects screen alone is taken there. The customer's file keeps its own
rules, and the document its permissions, for the purchases, the bookings and the site.
"""

import frappe
from frappe import _
from frappe.utils import cint, cstr

from smart_power.sp_stations import station_tabs as st

CASE, QUOTATION = "SP Case", "Quotation"
ALL, OWN = "All", "Own"
SCOPE = "projects_seen"
ADMIN = ("SP Admin", "System Manager")
MONEY = {
	"contract": "see_agreed",
	"payments": "see_paid",
	"remaining": "see_remaining",
	"terms": "see_terms",
	"estimate": "see_estimate",
	"costs": "see_profit",
}
FORM_LOAD, LIST_VIEW = "frappe.desk.form.load.getdoc", "frappe.desk.reportview."
RECORD_ROLES = ("SP Installation Manager", "SP Accountant", *ADMIN)  # work in the full record too


def is_admin(user: str | None = None) -> bool:
	user = user or frappe.session.user
	return user == "Administrator" or bool(set(ADMIN) & set(frappe.get_roles(user)))


def _rows(user: str) -> list:
	roles = set(frappe.get_roles(user))
	return [r for r in frappe.get_cached_doc(st.SETTINGS).get(st.ACCESS_TABLE) or [] if r.role in roles]


def scope(user: str | None = None) -> str:
	user = user or frappe.session.user
	if is_admin(user):
		return ALL
	seen = {r.get(SCOPE) for r in _rows(user)}
	return next((s for s in (ALL, OWN) if s in seen), "")


def rights(user: str | None = None) -> dict:
	user = user or frappe.session.user
	admin = is_admin(user)
	rows = [] if admin else _rows(user)
	out = {key: admin or any(cint(r.get(field)) for r in rows) for key, field in MONEY.items()}
	out["estimate"] = out["estimate"] or out["costs"]
	out["admin"] = admin
	out["record"] = admin or scope(user) == OWN or bool(set(RECORD_ROLES) & set(frappe.get_roles(user)))
	return out


def mine(rows: list, user: str | None = None) -> list:
	"""rows: {"name", "case", "quotation_accepted"}."""
	user = user or frappe.session.user
	seen = scope(user)
	if seen != OWN:
		return rows if seen == ALL else []
	cases = {r.case for r in rows if r.case}
	quotes = {r.quotation_accepted for r in rows if r.quotation_accepted}
	made = set(
		frappe.get_all(CASE, {"name": ("in", list(cases) or [""]), "quote_creator": user}, pluck="name")
	)
	kept = set(
		frappe.get_all(
			QUOTATION,
			{"name": ("in", list(quotes) or [""])},
			or_filters={"owner": user, "sp_quote_creator": user},
			pluck="name",
		)
	)
	return [r for r in rows if r.case in made or r.quotation_accepted in kept]


def opens(doc, user: str | None = None) -> bool:
	return bool(mine([doc], user))


def check_record(doc) -> None:
	"""Refuse the full record of a project to whom it is not theirs to open."""
	if not (rights()["record"] and opens(doc)):
		frappe.throw(_("This project is not one of yours."), frappe.PermissionError)


def _called() -> str:
	"""The method the browser called."""
	return cstr((frappe.local.form_dict or {}).get("cmd"))


def on_form_load(doc, method=None) -> None:
	"""onload of SP Station, as its form opens: whoever has the projects screen only is sent there, and
	nothing of the record's money goes with them."""
	if _called() != FORM_LOAD:
		return
	if not opens(doc) or rights()["record"]:
		return check_record(doc)
	for field in doc.meta.fields:
		if field.permlevel:
			doc.set(field.fieldname, None)
	doc.set_onload("sp_projects_screen", 1)


def list_conditions(user: str | None = None, doctype: str | None = None) -> str:
	"""permission_query_conditions of SP Station for its list and its export: the records the user opens.
	What else reads the stations (a purchase, a booking) keeps to the document's own rules."""
	user = user or frappe.session.user
	if not _called().startswith(LIST_VIEW):
		return ""
	if not rights(user)["record"]:
		return "1=0"
	if scope(user) != OWN:
		return ""
	u, t = frappe.db.escape(user), "`tabSP Station`"
	return (
		f"({t}.`case` in (select name from `tabSP Case` where quote_creator = {u})"
		f" or {t}.quotation_accepted in"
		f" (select name from `tabQuotation` where owner = {u} or sp_quote_creator = {u}))"
	)


def seed_row(role: str) -> dict:
	"""The columns of the projects screen for a role, as the seed has them."""
	from smart_power.sp_core.setup.seed import defaults

	seed = defaults()["station_tab_access"]["projects_screen"]
	out = {field: cint(role in seed[field]) for field in MONEY.values()}
	out[SCOPE] = ALL if role in seed["all"] else OWN if role in seed["own"] else ""
	return out
