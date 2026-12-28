"""Following a case up after its quote is sent (SP-67, F2 / F3).

A logged call (SP Call Log):
- closes the case's open call task, and a next call date becomes a new call task for the
  follow-up owner (the first one comes from sending the quote, SP-61);
- moves a "Sent to customer" case to "Follow-up" and marks the case touched;
- "Wants revision" tells the quote creator, with the note;
- "Lost" is followed by the lost dialog on the form (mark_lost), with the case's lost reason.

It is logged by whoever follows the customer up, the admin and the quote's maker (Eng. Mohamed,
27-12-2026): a call, a meeting, a time the customer asked for. What was said is typed or spoken: the
recording is kept (upload_voice) beside the words. The customer's file lists them all (entries) for
everyone who may open it.

case_view(case) gives the F2 screen its call timeline and the quote at sale prices only.
"""

import frappe
from frappe import _
from frappe.model.docstatus import DocStatus
from frappe.utils import get_fullname, now_datetime

from smart_power.sp_core.services.audit import audited
from smart_power.sp_sales.case import touch

CASE, TASK, CALL, STATION = "SP Case", "SP Task", "SP Call Log", "SP Station"
CALL_TASK, TASK_OPEN, TASK_DONE, TASK_CANCELLED = "Follow-up Call", "Open", "Done", "Cancelled"
RESULTS = "Call Result"
WANTS_REVISION, LOST = "WANTS_REVISION", "LOST"
SENT, FOLLOW_UP, CLOSED = "Sent to customer", "Follow-up", ("Won", "Lost")
VOICE = "voice_note"


def _code(result: str | None) -> str | None:
	return frappe.db.get_value("SP List Value", result, "code") if result else None


def validate_call(doc) -> None:
	if frappe.db.get_value("SP List Value", doc.result, "list_name") != RESULTS:
		frappe.throw(_("{0} is not a call result.").format(frappe.bold(doc.result)))
	if doc.get("station"):
		# a collection call on a station (SP-81): its case is won already
		station = frappe.db.get_value(STATION, doc.station, ["case", "customer_name"], as_dict=True)
		if station:
			doc.case = doc.case or station.case
			doc.customer_name = doc.customer_name or station.customer_name
	elif frappe.db.get_value(CASE, doc.case, "status") in CLOSED and doc.is_new():
		frappe.throw(_("Case {0} is closed; reopen it before logging calls.").format(doc.case))
	if doc.next_call_at and frappe.utils.get_datetime(doc.next_call_at) < frappe.utils.get_datetime(
		doc.call_time
	):
		frappe.throw(_("The next call cannot be before this call."))
	doc.logged_by = doc.logged_by or frappe.session.user


def _said(doc) -> str:
	"""What was said, or where to hear it."""
	return doc.note or (_("A voice note is in the customer's file.") if doc.get(VOICE) else "")


def after_call(doc) -> None:
	if doc.get("station"):
		_after_station_call(doc)
		return
	case = frappe.get_doc(CASE, doc.case)
	# a word added by the quote's maker, with no next date, leaves the follower's own date as it is
	if doc.next_call_at or not _only_made_the_quote(case):
		_close_call_tasks(case.name)
	if doc.next_call_at and case.follow_up_owner:
		frappe.get_doc(
			{
				"doctype": TASK,
				"subject": _("Call {0}").format(case.customer_name or case.customer),
				"task_type": CALL_TASK,
				"assigned_to": case.follow_up_owner,
				"due_at": doc.next_call_at,
				"reference_doctype": CASE,
				"reference_name": case.name,
				"description": _said(doc),
			}
		).insert(ignore_permissions=True)
	if case.status == SENT:
		from smart_power.sp_sales.case_workflow import move

		move(case, "Start Follow-up", FOLLOW_UP)
	touch(case.name)
	from smart_power.sp_sales.board import publish_update

	publish_update(case)  # the card's last call changes on the board (SP-66)
	if _code(doc.result) == WANTS_REVISION and case.quote_creator:
		_notify(
			case,
			case.quote_creator,
			_("{0} wants the quote revised: {1}").format(case.customer_name or case.customer, _said(doc)),
			"revision_requested",
		)


def _after_station_call(doc) -> None:
	"""A collection call: the station's open call task closes; a next call date makes a new one
	for the collection owner."""
	for name in frappe.get_all(
		TASK,
		{
			"reference_doctype": STATION,
			"reference_name": doc.station,
			"task_type": CALL_TASK,
			"status": TASK_OPEN,
		},
		pluck="name",
	):
		frappe.db.set_value(
			TASK,
			name,
			{"status": TASK_DONE, "completed_by": frappe.session.user, "completed_on": now_datetime()},
		)
	owner = frappe.db.get_value(STATION, doc.station, "collection_owner")
	if doc.next_call_at and owner:
		frappe.get_doc(
			{
				"doctype": TASK,
				"subject": _("Collection call: {0}").format(doc.customer_name or doc.station),
				"task_type": CALL_TASK,
				"assigned_to": owner,
				"due_at": doc.next_call_at,
				"reference_doctype": STATION,
				"reference_name": doc.station,
				"description": doc.note,
			}
		).insert(ignore_permissions=True)


def _close_call_tasks(case: str) -> None:
	for name in frappe.get_all(
		TASK,
		{"reference_doctype": CASE, "reference_name": case, "task_type": CALL_TASK, "status": TASK_OPEN},
		pluck="name",
	):
		frappe.db.set_value(
			TASK,
			name,
			{"status": TASK_DONE, "completed_by": frappe.session.user, "completed_on": now_datetime()},
		)


def _notify(case, user: str, subject: str, event: str) -> None:
	from smart_power.notify import send

	send(
		event,
		[user],
		CASE,
		case.name,
		subject,
		from_user=frappe.session.user,
	)


@frappe.whitelist(methods=["POST"])
def log_call(
	case: str,
	result: str,
	note: str | None = None,
	next_call_at: str | None = None,
	voice: str | None = None,
) -> dict:
	"""F3: log a call on a case (the follow-up owner, the admin, the follow-up lead or the quote's maker).
	voice: what upload_voice gave. `lost` tells the form to open the lost dialog."""
	doc = frappe.get_doc(CASE, case)
	doc.check_permission("write")
	if voice and not frappe.db.exists("File", {**_voice_of(case), "file_url": voice}):
		frappe.throw(_("Record the voice note first."))
	call = frappe.get_doc(
		{
			"doctype": CALL,
			"case": case,
			"result": result,
			"note": note,
			"next_call_at": next_call_at,
			VOICE: voice,
		}
	).insert(ignore_permissions=_made_the_quote(doc))
	return {"name": call.name, "lost": _code(result) == LOST}


def _voice_of(case: str) -> dict:
	"""How a voice note hangs on its case: whoever reads the case hears it."""
	return {"attached_to_doctype": CASE, "attached_to_name": case, "attached_to_field": VOICE}


@frappe.whitelist(methods=["POST"])
def upload_voice(case: str) -> str:
	"""What was said, recorded (the request's `file`), for the follow-up saved after it. Private."""
	from smart_power.sp_winch.field_page import save_voice

	if not may_log(frappe.get_doc(CASE, case)):
		frappe.throw(_("Only who follows the customer up writes a follow-up."), frappe.PermissionError)
	upload = frappe.request.files.get("file") if frappe.request else None
	if not upload:
		frappe.throw(_("Record the voice note first."))
	url = save_voice(upload.filename, upload.mimetype, upload.stream.read())
	hang_voice(case, url)
	return url


def hang_voice(case: str, url: str) -> None:
	name = frappe.db.get_value("File", {"file_url": url, "attached_to_name": ("is", "not set")})
	frappe.db.set_value("File", name, _voice_of(case), update_modified=False)


def _made_the_quote(case) -> bool:
	"""The case's quote creator, or whoever made one of its quotes."""
	user = frappe.session.user
	made = {"sp_case": case.name, "sp_quote_creator": user, "docstatus": ("<", DocStatus.cancelled())}
	return user == case.quote_creator or bool(frappe.db.exists("Quotation", made))


def _only_made_the_quote(case) -> bool:
	from smart_power.sp_sales.quotation import _can_approve

	return _made_the_quote(case) and not _can_approve(case)


def may_log(case) -> bool:
	"""Whether this user logs a follow-up on the case, as log_call lets them."""
	if not frappe.has_permission(CASE, "write", doc=case):
		return False
	return _made_the_quote(case) or bool(frappe.has_permission(CALL, "create"))


def entries(case: str) -> list[dict]:
	"""Every follow-up of the customer's quote, the newest first: when, who wrote it, how it ended, what
	was said and the next date. Whoever calls it checks that the user may open the case or its quote."""
	calls = frappe.get_all(
		CALL,
		filters={"case": case, "station": ("is", "not set")},
		fields=["name", "call_time", "result", "note", VOICE, "next_call_at", "logged_by"],
		order_by="call_time desc",
	)
	among = {"name": ("in", [c.result for c in calls] or [""])}
	labels = dict(frappe.get_all("SP List Value", among, ["name", "value_ar"], as_list=True))
	return [
		{
			"name": c.name,
			"when": str(c.call_time),
			"by": get_fullname(c.logged_by) if c.logged_by else "",
			"result": labels.get(c.result) or c.result,
			"note": c.note or "",
			"voice": c.get(VOICE),
			"next": str(c.next_call_at) if c.next_call_at else None,
		}
		for c in calls
	]


def last_entries(cases: list[str]) -> dict[str, dict]:
	"""{case: its last follow-up}, for the list of the quotes: its day, how it ended and what was said."""
	calls = frappe.get_all(
		CALL,
		filters={"case": ("in", cases or [""]), "station": ("is", "not set")},
		fields=["case", "call_time", "result", "note", VOICE],
		order_by="call_time asc",
	)
	last = {c.case: c for c in calls}
	among = {"name": ("in", [c.result for c in last.values()] or [""])}
	labels = dict(frappe.get_all("SP List Value", among, ["name", "value_ar"], as_list=True))
	return {
		case: {
			"when": str(c.call_time),
			"result": labels.get(c.result) or c.result,
			"note": c.note or "",
			"voice": bool(c.get(VOICE)),
		}
		for case, c in last.items()
	}


@frappe.whitelist(methods=["POST"])
def mark_lost(case: str, lost_reason: str, lost_note: str | None = None) -> str:
	"""The lost dialog after a "Lost" call: the reason, then the case's Mark Lost."""
	from frappe.model.workflow import apply_workflow

	doc = frappe.get_doc(CASE, case)
	doc.check_permission("write")
	if not lost_reason:
		frappe.throw(_("A lost case needs a lost reason."), frappe.MandatoryError)
	# the workflow reloads the case, so the reason is saved first
	doc.db_set({"lost_reason": lost_reason, "lost_note": lost_note})
	_close_call_tasks(case)
	# nothing else is left to do on a lost case
	for name in frappe.get_all(
		TASK, {"reference_doctype": CASE, "reference_name": case, "status": TASK_OPEN}, pluck="name"
	):
		frappe.db.set_value(TASK, name, "status", TASK_CANCELLED)
	return apply_workflow(frappe.get_doc(CASE, case), "Mark Lost").name


@frappe.whitelist()
def case_view(case: str) -> dict:
	"""F2: the call timeline and the case's quote at sale prices only (no cost, ever)."""
	from smart_power.sp_quotes.quote_print import print_lines

	doc = frappe.get_doc(CASE, case)
	doc.check_permission("read")
	calls = frappe.get_all(
		CALL,
		filters={"case": case},
		fields=["name", "call_time", "result", "note", VOICE, "next_call_at", "logged_by"],
		order_by="call_time desc",
	)
	labels = dict(
		frappe.get_all(
			"SP List Value",
			filters={"name": ("in", [c.result for c in calls] or [""])},
			fields=["name", "value_ar"],
			as_list=True,
		)
	)
	for call in calls:
		call.result_label = labels.get(call.result) or call.result
		call.logged_by_name = get_fullname(call.logged_by)
	quote_name = doc.accepted_quotation or frappe.db.get_value(
		"Quotation", {"sp_case": case, "docstatus": 1}, "name", order_by="sp_version desc"
	)
	quote = None
	if quote_name:
		q = frappe.get_doc("Quotation", quote_name)
		quote = {
			"name": q.name,
			"option": q.sp_option_label,
			"version": q.sp_version,
			"status": q.sp_status,
			"valid_till": q.valid_till,
			"currency": q.currency,
			"total": q.rounded_total or q.grand_total,
			"lines": print_lines(q.items),
			"schedule": [
				{"due_date": r.due_date, "amount": r.payment_amount, "description": r.description}
				for r in q.get("payment_schedule") or []
			],
		}
	return {"calls": calls, "quote": quote, "status": doc.status}


# --- F5 hand over and S4 reassign (SP-69) ------------------------------------------------------

FOLLOWUP_ROLE = "SP Customer Followup"
OWNER_FIELD = "follow_up_owner"


def can_hand_over(case, user: str | None = None) -> bool:
	"""F5 is for the case's own follow-up owner, who holds the follow-up role (not marketing)."""
	user = user or frappe.session.user
	return (
		case.get(OWNER_FIELD) == user
		and FOLLOWUP_ROLE in frappe.get_roles(user)
		and case.get("status") not in CLOSED
	)


@frappe.whitelist(methods=["POST"])
@audited("Handed over", "SP Case")  # X13 (SP-137)
def hand_over(case: str, to_user: str, note: str | None = None) -> str:
	"""F5: give my case to a colleague at once, with no approval. The history keeps the date,
	from and to; the open call tasks and the board card move with the case."""
	doc = frappe.get_doc(CASE, case)
	if not can_hand_over(doc):
		frappe.throw(
			_("Only the case's follow-up owner can hand it over. Ask the admin to reassign it."),
			frappe.PermissionError,
		)
	if to_user == frappe.session.user:
		frappe.throw(_("The case is already yours."))
	if not frappe.db.get_value("User", to_user, "enabled") or FOLLOWUP_ROLE not in frappe.get_roles(to_user):
		frappe.throw(
			_("{0} does not follow customers up; hand the case to a colleague who does.").format(
				frappe.bold(get_fullname(to_user))
			)
		)
	doc.set(OWNER_FIELD, to_user)
	doc.flags.sp_owner_change_reasons = {OWNER_FIELD: (note or "").strip() or _("Hand over")}
	doc.flags.sp_hand_over = True
	# after the hand over the case is the colleague's: the giver may no longer write it
	doc.save(ignore_permissions=True)
	return doc.name


def owner_changed(case, old_owner: str | None) -> None:
	"""SP Case on_update, when the follow-up owner changed (hand over or admin reassign): the
	open call tasks move, the customer follows (unless featured), both owners are told, and an
	admin reassign is listed for review."""
	new_owner = case.get(OWNER_FIELD)
	touch(case.name)  # a hand-over is an action on the case (SP-71)
	for name in frappe.get_all(
		TASK,
		{"reference_doctype": CASE, "reference_name": case.name, "task_type": CALL_TASK, "status": TASK_OPEN},
		pluck="name",
	):
		frappe.db.set_value(TASK, name, "assigned_to", new_owner)
	if case.customer and not frappe.db.get_value("Customer", case.customer, "sp_featured"):
		frappe.db.set_value("Customer", case.customer, "sp_owner_user", new_owner)
	reason = (case.flags.sp_owner_change_reasons or {}).get(OWNER_FIELD) or ""
	by = get_fullname(frappe.session.user)
	customer = case.customer_name or case.customer
	if new_owner:
		_notify(
			case,
			new_owner,
			_("{0} gave you the case of {1}: {2}").format(by, customer, reason),
			"case_handed_over",
		)
	if old_owner and old_owner != frappe.session.user:
		_notify(
			case,
			old_owner,
			_("{0} moved the case of {1} to {2}: {3}").format(by, customer, get_fullname(new_owner), reason),
			"case_handed_over",
		)
	if not case.flags.sp_hand_over:  # the admin's reassign is listed for review (RV2)
		from smart_power.sp_core.services.review import open_review_item

		open_review_item(
			category="Reassignment",
			reference_doctype=CASE,
			reference_name=case.name,
			summary=_("Case of {0} reassigned from {1} to {2}").format(
				customer, get_fullname(old_owner), get_fullname(new_owner)
			),
			reason=reason,
		)


@frappe.whitelist()
def hand_over_options(case: str) -> dict:
	"""F5: whether this user may hand the case over, and to whom (the other follow-up people)."""
	doc = frappe.get_doc(CASE, case)
	doc.check_permission("read")
	if not can_hand_over(doc):
		return {"allowed": False, "users": []}
	users = frappe.get_all(
		"Has Role", {"role": FOLLOWUP_ROLE, "parenttype": "User"}, pluck="parent", distinct=True
	)
	enabled = frappe.get_all(
		"User", {"name": ("in", users or [""]), "enabled": 1, "user_type": "System User"}, pluck="name"
	)
	return {
		"allowed": True,
		"users": [
			{"value": u, "label": get_fullname(u)} for u in sorted(enabled) if u != frappe.session.user
		],
	}


# --- the case-inactivity rule (SP-71) -------------------------------------------------------------

INACTIVE_EVENT = "case_inactive"
CLOSED_STATUSES = ("Won", "Lost")
ADMIN_ROLE = "SP Admin"


def check_inactivity(only: list[str] | None = None) -> list[str]:
	"""Daily: an open case with no action for Case Inactivity Alert days alerts its owner and the
	admin once, and again every that many days while it stays untouched (owner: 5 days).
	only: these cases, not every open one."""
	from frappe.utils import add_days, cint, date_diff

	from smart_power.notify import send
	from smart_power.rules import OFF, effective_level, evaluate, get_rule_setting, record_warning, registry
	from smart_power.sp_core.services.settings import get_value
	from smart_power.sp_sales.quote_request import _users_with

	limit = cint(get_value("case_inactivity_days"))
	spec = registry().get(INACTIVE_EVENT)
	if not limit or (spec and effective_level(spec, get_rule_setting(INACTIVE_EVENT)) == OFF):
		return []
	cutoff = add_days(now_datetime(), -limit)
	cases = frappe.get_all(
		CASE,
		filters={
			"status": ("not in", CLOSED_STATUSES),
			"last_action_at": ("<", cutoff),
			**({"name": ("in", only)} if only else {}),
		},
		or_filters=[["last_inactive_alert", "is", "not set"], ["last_inactive_alert", "<", cutoff]],
		fields=["name"],
		order_by="last_action_at asc",
	)
	admins = _users_with(ADMIN_ROLE)
	alerted = []
	for row in cases:
		doc = frappe.get_doc(CASE, row.name)
		doc.flags.sp_idle_days = date_diff(now_datetime(), doc.last_action_at)
		doc.flags.sp_idle_limit = limit
		hits = evaluate(doc, "inactivity")
		if not hits:
			continue
		for hit in hits:
			record_warning(doc, hit)
		users = sorted({u for u in [doc.get(OWNER_FIELD), *admins] if u})
		if users:
			send(
				INACTIVE_EVENT,
				users,
				CASE,
				doc.name,
				# the rule's message in each reader's language (BUG-22)
				lambda doc=doc, hits=hits: (evaluate(doc, "inactivity") or hits)[0].finding.message,
				from_user="Administrator",
			)
		frappe.db.set_value(CASE, doc.name, "last_inactive_alert", now_datetime(), update_modified=False)
		alerted.append(doc.name)
	return alerted
