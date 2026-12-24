"""Where each customer stands, who it waits on, and the red flag when it is late (Eng. Mohamed,
24-12-2026).

    positions(cases)    {case: where it stands now}
    late_customers()    the late ones the user may see, the longest late first: the home page

A customer is at one step at a time, and each step has its day and its person:

    Quote           the request's quote, within Quote Due Within hours: its creator
    Send            the creator said it is done, the same hours: whoever follows the customer up
    Revision        the customer asked for a change, or a new version is being made, the same hours from
                    then: the creator, and once it is done whoever sends it
    Follow-up       the next call's day; with none set, Follow-up Call After days from the sending or
                    Case Inactivity Alert days from the last call: whoever follows up
    Contract        accepted, within Contract Due Within days: the projects manager
    Deposit         the contract is made, within Deposit Due Within days: the collection owner
    Confirmation    the deposit is recorded, the same day: the admin
    Collection      the next instalment's day: the collection owner

The hours and the days are in Smart Power Settings; a step whose setting is 0 is never late. The
screens show the day it was due, not a count of days (his rule, 11-12-2026).
"""

import frappe
from frappe import _
from frappe.model.docstatus import DocStatus
from frappe.utils import add_days, add_to_date, cint, get_datetime, get_fullname, getdate, now_datetime

from smart_power.sp_core.services.settings import get_value
from smart_power.sp_sales.followup import CALL_TASK, CLOSED, TASK_OPEN, WANTS_REVISION
from smart_power.sp_sales.quote_clock import due_at, due_hours
from smart_power.sp_stations.installments import OPEN_STATUSES

CASE, STATION, TASK, CALL, QUOTE = "SP Case", "SP Station", "SP Task", "SP Call Log", "Quotation"
ORDER, PAYMENT, SEND_LOG = "Sales Order", "SP Customer Payment", "SP Quote Send Log"
NOT_SENT = ("Quote request", "Draft")
WON = "Won"
MAKE, SEND, REVISION, FOLLOW_UP = "Quote", "Send", "Revision", "Follow-up"
CONTRACT, DEPOSIT, CONFIRMATION, COLLECTION = "Contract", "Deposit", "Confirmation", "Collection"
BY_THE_HOUR = (MAKE, SEND, REVISION)
CASE_FIELDS = [
	"name",
	"creation",
	"status",
	"quote_due_at",
	"quote_sent_at",
	"quote_creator",
	"follow_up_owner",
	"intends_to_proceed_on",
]


def labels() -> dict[str, str]:
	return {
		MAKE: _("Making the Quote"),
		SEND: _("Sending the Quote"),
		REVISION: _("Changing the Quote"),
		FOLLOW_UP: _("Following the Customer Up"),
		CONTRACT: _("Making the Contract"),
		DEPOSIT: _("Collecting the Deposit"),
		CONFIRMATION: _("Confirming the Deposit"),
		COLLECTION: _("Collecting the Rest"),
	}


def positions(cases: list[str]) -> dict[str, dict]:
	"""{case: {"stage", "label", "who", "due", "late"}}; a refused case and one that owes nothing
	more have none."""
	rows = frappe.get_all(CASE, {"name": ("in", list(set(cases)) or [""])}, CASE_FIELDS)
	facts = _facts([r.name for r in rows])
	out = {}
	for r in rows:
		found = _of_station(facts["stations"].get(r.name)) if r.status == WON else _of_case(r, facts)
		if found:
			out[r.name] = _position(*found)
	return out


def _facts(names: list[str]) -> dict:
	"""What the steps are read from, for all the cases together."""
	among = ("in", names or [""])
	live = {"docstatus": ("<", DocStatus.cancelled())}
	facts = {
		key: {} for key in ("quotes", "revisions", "sent", "calls", "tasks", "contracts", "paid", "stations")
	}
	newest = {"sp_case": among, "sp_is_latest": 1, **live}
	fields = ["sp_case", "creation", "docstatus", "sp_version", "sp_ready_on"]
	for q in frappe.get_all(QUOTE, newest, fields, order_by="creation asc"):
		facts["quotes"][q.sp_case] = q
	for s in frappe.get_all(SEND_LOG, {"case": among}, ["case", "sent_at"], order_by="sent_at asc"):
		facts["sent"][s.case] = s.sent_at
	about_the_quote = {"case": among, "station": ("is", "not set")}
	fields = ["case", "call_time", "result"]
	for c in frappe.get_all(CALL, about_the_quote, fields, order_by="call_time asc"):
		facts["calls"][c.case] = c
		if _wants_revision(c.result):
			facts["revisions"][c.case] = c.call_time
	calls = {
		"reference_doctype": CASE,
		"reference_name": among,
		"task_type": CALL_TASK,
		"status": TASK_OPEN,
		"due_at": ("is", "set"),
	}
	fields = ["reference_name", "due_at", "assigned_to"]
	for t in frappe.get_all(TASK, calls, fields, order_by="due_at asc"):
		facts["tasks"].setdefault(t.reference_name, t)
	for o in frappe.get_all(ORDER, {"sp_case": among, **live}, ["sp_case", "transaction_date"]):
		facts["contracts"][o.sp_case] = o.transaction_date
	waiting = {"case": among, "is_deposit": 1, "status": "Pending", "docstatus": DocStatus.submitted()}
	for p in frappe.get_all(PAYMENT, waiting, ["case", "entry_time", "creation"]):
		facts["paid"][p.case] = p.entry_time or p.creation
	fields = ["case", "status", "collection_owner", "remaining_amount", "next_due_date"]
	for s in frappe.get_all(STATION, {"case": among, "status": ("in", OPEN_STATUSES)}, fields):
		facts["stations"][s.case] = s
	return facts


def _of_case(r, facts: dict) -> tuple | None:
	"""(step, who, due) of a case that is not won yet."""
	if r.status in CLOSED:
		return None
	if r.name in facts["paid"]:
		return CONFIRMATION, None, facts["paid"][r.name]
	if r.name in facts["contracts"]:
		station = facts["stations"].get(r.name) or {}
		who = station.get("collection_owner") or r.follow_up_owner
		return DEPOSIT, who, _after("deposit_due_days", facts["contracts"][r.name])
	if r.intends_to_proceed_on:
		from smart_power.sp_stations.station import _projects_manager

		return CONTRACT, _projects_manager(), _after("contract_due_days", r.intends_to_proceed_on)
	if r.status in NOT_SENT and not r.quote_sent_at:
		due = (r.quote_due_at or due_at(r.creation)) if due_hours() else None
		ready = (facts["quotes"].get(r.name) or {}).get("sp_ready_on")
		return (SEND, r.follow_up_owner, due) if ready else (MAKE, r.quote_creator, due)
	call, sent = facts["calls"].get(r.name), facts["sent"].get(r.name) or r.quote_sent_at
	quote = facts["quotes"].get(r.name)
	since = changing_since(quote, facts["revisions"].get(r.name), sent)
	if since:
		due = add_to_date(since, hours=due_hours()) if due_hours() else None
		ready = quote and cint(quote.docstatus) == 0 and quote.sp_ready_on
		return (SEND, r.follow_up_owner, due) if ready else (REVISION, r.quote_creator, due)
	task = facts["tasks"].get(r.name)
	if task:
		return FOLLOW_UP, task.assigned_to or r.follow_up_owner, task.due_at
	if call:
		return FOLLOW_UP, r.follow_up_owner, _after("case_inactivity_days", call.call_time)
	return FOLLOW_UP, r.follow_up_owner, _after("followup_delay_days", sent or r.creation)


def changing_since(quote, asked, sent):
	"""Since when the quote is being changed, or None: the customer asked and nothing was sent since, or
	its new version is a draft. `quote`: the newest version; `asked`, `sent`: the last time of each."""
	draft = quote and cint(quote.docstatus) == 0 and cint(quote.sp_version) > 1
	if asked:
		answered = sent and get_datetime(sent) > get_datetime(asked)
		# submitted with no send in the log: the customer has it from outside the system
		given = quote and cint(quote.docstatus) == 1 and get_datetime(quote.creation) > get_datetime(asked)
		if not answered and not given:
			return asked
	return quote.creation if draft else None


def _of_station(station) -> tuple | None:
	"""(step, who, due) of a project: what is left of its money."""
	if not station or not frappe.utils.flt(station.remaining_amount):
		return None
	return COLLECTION, station.collection_owner, station.next_due_date


def _after(setting: str, start):
	days = cint(get_value(setting, 0))
	return add_days(getdate(start), days) if days else None


def _wants_revision(result: str | None) -> bool:
	return bool(result) and frappe.get_cached_value("SP List Value", result, "code") == WANTS_REVISION


def _position(stage: str, who: str | None, due) -> dict:
	if who:
		name = get_fullname(who)
	else:
		name = _("The Admin") if stage == CONFIRMATION else _("Nobody took it yet")
	late = False
	if due:
		# a call, a contract or money due today is late from tomorrow; a quote, once its hours are over
		by_the_hour = stage in BY_THE_HOUR
		late = get_datetime(due) < now_datetime() if by_the_hour else getdate(due) < getdate()
	return {
		"stage": stage,
		"label": labels()[stage],
		"who": name,
		"due": str(getdate(due)) if due else None,
		"late": late,
	}


# --- the home page -------------------------------------------------------------------------------


@frappe.whitelist()
def late_customers() -> list[dict] | None:
	"""The late customers this user may see, the longest late first; None for a user whose work has no
	customers. A project opened with no case (before the system) is late by its own instalments."""
	if not frappe.has_permission(CASE, "read"):
		return None
	names = ["name", "customer", "customer_name"]
	still_open = {"status": ("not in", CLOSED)}
	rows = [{**r, "case": r.name} for r in frappe.get_list(CASE, still_open, names, limit_page_length=0)]
	at = positions([r["case"] for r in rows])
	late = [{**r, **at[r["case"]]} for r in rows if r["case"] in at and at[r["case"]]["late"]]
	late += _late_projects()
	quotes = _quotes([r["case"] for r in late if r["case"]])
	late.sort(key=lambda r: r["due"])
	return [
		{
			"customer": r["customer_name"] or r["customer"],
			"quote": quotes.get(r["case"]),
			"case": r["case"],
			"station": r.get("station"),
			**{key: r[key] for key in ("stage", "label", "who", "due")},
		}
		for r in late
	]


def _late_projects() -> list[dict]:
	if not frappe.has_permission(STATION, "read"):
		return []
	owing = {
		"status": ("in", OPEN_STATUSES),
		"remaining_amount": (">", 0),
		"next_due_date": ("<", getdate()),
	}
	fields = ["name", "case", "customer", "customer_name", "collection_owner", "next_due_date"]
	projects = frappe.get_list(STATION, owing, [*fields, "remaining_amount"], limit_page_length=0)
	won = {c for c in frappe.get_all(CASE, {"status": WON}, pluck="name")} if projects else set()
	return [
		{**s, "station": s.name, **_position(*_of_station(s))}
		for s in projects
		# before its case is won, the money it waits for is the deposit: the case's own step
		if not s.case or s.case in won
	]


def _quotes(cases: list[str]) -> dict[str, str]:
	"""{case: its last quote}, where the user reads it: the row opens on the customer's file."""
	if not cases or not frappe.has_permission(QUOTE, "read"):
		return {}
	last = {"sp_case": ("in", cases), "sp_is_latest": 1, "docstatus": ("<", DocStatus.cancelled())}
	fields = ["name", "sp_case"]
	rows = frappe.get_list(QUOTE, last, fields, order_by="creation asc", limit_page_length=0)
	return {q.sp_case: q.name for q in rows}
