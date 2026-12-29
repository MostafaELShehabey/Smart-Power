"""The customer's request, read and changed from «عروض الأسعار» (Eng. Mohamed, 28-12-2026: all the work is
from the quotes, there is no request screen of its own). Whatever opens a request opens the customer's
file (sp-quotes-register/case/<name>): the file of its quote, or its own until a quote is made.

    case_file(case)                     its quote, or the request itself with its files and follow-ups
    save_request(case, request)         the station's data, the place, the notes
    set_co_followers(case, users)       who follows the customer up with the follow-up owner (the admin)

The rules stay the case's own: whoever could not read or change it before cannot here.
"""

import frappe
from frappe import _
from frappe.model.docstatus import DocStatus
from frappe.utils import cint, cstr, getdate

from smart_power.sp_core import library as lib
from smart_power.sp_sales import quotes_register as register
from smart_power.sp_sales.case import REASSIGN_ROLES
from smart_power.sp_sales.followers import TABLE as CO_FOLLOWERS
from smart_power.sp_sales.followup import can_hand_over, entries, may_log
from smart_power.sp_sales.quote_clock import OVERDUE, clock
from smart_power.sp_sales.quote_queue import (
	OPEN_STATUSES,
	QUOTE_CREATOR_ROLE,
	_load_counts,
	_surveys,
	_system_types,
)
from smart_power.sp_sales.quote_request import (
	PUMP_HP,
	_as_pump_hp,
	_parse,
	_user_list,
	check_loads,
	request_fields,
	summarize_request,
	team,
)

CASE, QUOTATION = "SP Case", "Quotation"
LOAD_COLUMNS = ("device", "qty", "watts", "day_hours", "night_hours")
PLAIN = ("location_text", "payment_method", "request_notes")


@frappe.whitelist()
def case_file(case: str) -> dict:
	doc = frappe.get_doc(CASE, case)
	doc.check_permission("read")
	quote = _quote_of(doc)
	if quote:
		return {"quote": quote}
	user, roles = frappe.session.user, frappe.get_roles()
	admin, creator = lib.is_admin(), QUOTE_CREATOR_ROLE in roles
	waits = doc.status in OPEN_STATUSES and not doc.quote_sent_at
	folder = register._folder(doc.name)
	opens = bool(folder) and lib.rights().get(folder, (False, False))[0]
	return {
		"name": doc.name,
		"case": doc.name,
		"customer": doc.customer_name or doc.customer,
		"status": doc.status,
		"late": waits and clock(doc.as_dict())["state"] == OVERDUE,
		"opened": str(getdate(doc.creation)),
		"due": doc.quote_due_at and str(getdate(doc.quote_due_at)),
		"opener": register._name(doc.requested_by or doc.owner),
		"creator": register._name(doc.quote_creator),
		"owner": register._name(doc.follow_up_owner),
		"can_take": waits and creator and not doc.quote_creator and doc.status == OPEN_STATUSES[0],
		"can_act": waits and (admin or (creator and doc.quote_creator in (None, "", user))),
		"can_follow": doc.status not in register.case_archive.CLOSED and may_log(doc),
		"can_add": bool(doc.has_permission("write")),
		"folder": folder if opens else None,
		"files": (register._folder_files(folder) if opens else []) + register._attached(doc.name, [], folder),
		"followups": entries(doc.name),
		**of_case(doc),
	}


def _quote_of(doc) -> str | None:
	"""The quote the customer's file opens on: the agreed one, or the last one the user reads."""
	if not frappe.has_permission(QUOTATION, "read"):
		return None
	among = {"sp_case": doc.name, "docstatus": ("<", DocStatus.cancelled())}
	quotes = frappe.get_list(QUOTATION, among, pluck="name", order_by="creation desc", limit_page_length=0)
	return doc.accepted_quotation if doc.accepted_quotation in quotes else next(iter(quotes), None)


def of_case(doc) -> dict:
	"""For the customer's file, with or without a quote: the request's data, and what this user may do
	on the request. Nothing for whoever does not read it."""
	from smart_power.sp_stations.contract import CONTRACT_ROLES, contract_of

	if not frappe.has_permission(CASE, "read", doc=doc):
		return {}
	user = frappe.session.user
	roles = set(frappe.get_roles())
	contracts = user == "Administrator" or bool(roles & set(CONTRACT_ROLES))
	agreed = doc.accepted_quotation if doc.status != register.LOST else None
	return {
		"request": _data(doc),
		"can_edit": doc.status in OPEN_STATUSES and bool(frappe.has_permission(CASE, "write", doc=doc)),
		"can_reassign": user == "Administrator" or bool(roles & set(REASSIGN_ROLES)),
		"can_hand_over": can_hand_over(doc),
		"to_contract": agreed if contracts and agreed and not contract_of(doc.name) else None,
	}


def _data(doc) -> dict:
	code, system = _system_types([doc.name]).get(doc.name, (None, None))
	loads = _load_counts([doc.name]).get(doc.name, 0)
	payment = doc.payment_method and frappe.get_cached_value("SP List Value", doc.payment_method, "value_ar")
	return {
		"system": system,
		"location": doc.location_text,
		"payment": payment or doc.payment_method,
		"notes": doc.request_notes,
		"mobile": doc.mobile,
		"indicative": doc.indicative_price,
		"survey": _surveys([doc.name]).get(doc.name),
		"site_visit_needed": cint(doc.site_visit_needed),
		**summarize_request(code, doc.request_details, loads),
	}


# --- its data ------------------------------------------------------------------------------------


@frappe.whitelist()
def request_form(case: str) -> dict:
	"""What the form of the request's data opens with: the fields of its station, and what is filled."""
	doc = _open_request(case)
	fields = request_fields(_type_of(doc))
	return {
		"fields": [_as_pump_hp(f) if f["fieldtype"] == PUMP_HP else f for f in fields],
		"details": _parse(doc.request_details),
		"loads": [{key: row.get(key) for key in LOAD_COLUMNS} for row in doc.loads],
		"site_visit_needed": cint(doc.site_visit_needed),
		**{key: doc.get(key) for key in PLAIN},
	}


@frappe.whitelist(methods=["POST"])
def save_request(case: str, request: dict | str) -> str:
	doc = _open_request(case)
	request = frappe._dict(frappe.parse_json(request))
	loads = [{key: row.get(key) for key in LOAD_COLUMNS} for row in request.get("loads") or []]
	check_loads(_type_of(doc), loads)
	doc.request_details = request.get("details") or {}  # cleaned and checked by the case (sp_sales.case)
	doc.set("loads", loads)
	doc.site_visit_needed = cint(request.get("site_visit_needed"))
	for key in PLAIN:
		doc.set(key, cstr(request.get(key)).strip() or None)
	doc.save()
	return doc.name


def _open_request(case: str):
	doc = frappe.get_doc(CASE, case)
	doc.check_permission("write")
	if doc.status not in OPEN_STATUSES:
		frappe.throw(_("Case {0} is no longer an open request.").format(doc.name))
	return doc


def _type_of(doc) -> str | None:
	return doc.system_types[0].system_type if doc.system_types else None


# --- who follows it up ---------------------------------------------------------------------------


@frappe.whitelist()
def co_followers(case: str) -> dict:
	doc = _for_admin(case)
	return {
		"users": [row.user for row in doc.get(CO_FOLLOWERS)],
		"team": [u for u in team() if u["name"] != doc.follow_up_owner],
	}


@frappe.whitelist(methods=["POST"])
def set_co_followers(case: str, users: list | str) -> str:
	"""The co-followers in the order picked; the shares are split again when they change."""
	doc, users = _for_admin(case), _user_list(users)
	if users != [row.user for row in doc.get(CO_FOLLOWERS)]:
		doc.set(CO_FOLLOWERS, [{"user": user} for user in users])
		doc.save()
	return doc.name


def _for_admin(case: str):
	if frappe.session.user != "Administrator" and not set(REASSIGN_ROLES) & set(frappe.get_roles()):
		frappe.throw(_("Only the admin changes the co-followers of an open case."), frappe.PermissionError)
	doc = frappe.get_doc(CASE, case)
	doc.check_permission("write")
	return doc
