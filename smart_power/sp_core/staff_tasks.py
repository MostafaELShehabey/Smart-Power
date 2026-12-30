"""The tasks the admin gives the staff (Eng. Mohamed, 30-12-2026).

    the admin adds a task for one or more of the staff: once, or every day, week or month
    → it is in the person's «My Tasks», with a notification
    → the person says it is finished, with a note and a file; it stays open, waiting for the admin
    → only the admin ticks it done, or sends it back with what is missing

A task is an SP Task of the type "Staff Task"; one that repeats is made from its SP Staff Task Rule by
the daily job (create_due), or at once with "Send Now". A person who has not finished the last one is
not given it again: that one stays, with its own date, and shows late.
"""

import calendar
from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import cint, get_fullname, getdate, now_datetime, today

from smart_power.sp_core.inbox import DONE, NORMAL, OPEN, STAFF_TASK, TASK, create_task, publish

RULE, EVENT = "SP Staff Task Rule", "staff_task"
DAILY, WEEKLY, MONTHLY = "Daily", "Weekly", "Monthly"
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
DAY_OFF = WEEKDAYS.index("Friday")
MONTH_DAYS = 31  # sp-allow-number: the days of the longest month
END_OF_DAY = "23:59:00"
DONE_ROWS = 100  # sp-allow-number: the finished tasks drawn at once, a screen size
ADMIN_ROLE, ADMIN_ROLES = "SP Admin", {"SP Admin", "System Manager"}
FIELDS = (
	"name",
	"subject",
	"description",
	"priority",
	"assigned_to",
	"due_at",
	"creation",
	"submitted_on",
	"staff_note",
	"staff_file",
	"return_reason",
	"completed_on",
	"staff_rule",
)
RULE_FIELDS = (
	"name",
	"subject",
	"description",
	"priority",
	"assigned_to",
	"repeat_every",
	"weekday",
	"month_day",
	"is_active",
	"last_made",
)


def is_admin(user: str | None = None) -> bool:
	user = user or frappe.session.user
	return user == "Administrator" or bool(ADMIN_ROLES & set(frappe.get_roles(user)))


def _only_admin() -> None:
	if not is_admin():
		frappe.throw(_("Only the admin gives the staff tasks and ticks them done."), frappe.PermissionError)


def check_change(doc) -> None:
	"""SP Task's validate: the staff do not change such a task on its form, or close it themselves."""
	before = doc.get_doc_before_save()
	if STAFF_TASK in (doc.task_type, before and before.task_type):
		_only_admin()


# --- when a repeating task is due -----------------------------------------------------------------


def last_due(rule, on=None):
	"""The last day up to `on` that the rule makes a task for. Every day is without the day off."""
	on = getdate(on or today())
	if rule.repeat_every == DAILY:
		return on - timedelta(days=1) if on.weekday() == DAY_OFF else on
	if rule.repeat_every == WEEKLY:
		return on - timedelta(days=(on.weekday() - WEEKDAYS.index(rule.weekday)) % len(WEEKDAYS))
	day = _in_month(on.year, on.month, rule.month_day)
	if day <= on:
		return day
	before = on.replace(day=1) - timedelta(days=1)
	return _in_month(before.year, before.month, rule.month_day)


def _in_month(year: int, month: int, day: int):
	"""The day of the month, or the month's last one when it is shorter."""
	return getdate(f"{year}-{month}-{min(cint(day), calendar.monthrange(year, month)[1])}")


def create_due() -> list[str]:
	"""Daily: each repeating task whose day has come. A day the job missed is made up for once."""
	made = []
	for name in frappe.get_all(RULE, {"is_active": 1}, pluck="name"):
		made += _make_if_due(frappe.get_doc(RULE, name))
	return made


def _make_if_due(rule) -> list[str]:
	due = last_due(rule)
	# never for a day before the rule was written
	since = getdate(rule.last_made) + timedelta(days=1) if rule.last_made else getdate(rule.creation)
	if due < since:
		return []
	rule.db_set("last_made", due)
	return _make(rule, due)


def _make(rule, due) -> list[str]:
	if not frappe.db.get_value("User", rule.assigned_to, "enabled") or _unfinished(rule.name):
		return []
	return _give(rule.assigned_to, rule.subject, rule.description, rule.priority, due, rule.name)


def _unfinished(rule: str) -> bool:
	"""The person still has the rule's last task. One that waits for the admin is finished for them."""
	return bool(
		frappe.db.exists(TASK, {"staff_rule": rule, "status": OPEN, "submitted_on": ("is", "not set")})
	)


def _give(user: str, subject: str, description, priority, due, rule=None) -> list[str]:
	names = create_task(
		STAFF_TASK,
		None,
		None,
		user,
		subject,
		description=description,
		due_at=f"{getdate(due)} {END_OF_DAY}" if due else None,
		priority=priority or NORMAL,
	)
	for name in names:
		if rule:
			frappe.db.set_value(TASK, name, "staff_rule", rule, update_modified=False)
		_notify([user], name, lambda: _("New task: {0}").format(subject))
	return names


def _notify(users, task: str, subject) -> None:
	from smart_power.notify import send

	send(EVENT, [u for u in users if u != frappe.session.user], TASK, task, subject)


# --- the admin's screen ----------------------------------------------------------------------------


@frappe.whitelist()
def board(person: str | None = None) -> dict:
	"""The staff's tasks, of all or of one person: what waits for the admin's tick, what is not finished
	yet (the late first), the repeating ones, and the last finished ones."""
	from smart_power.sp_sales.quote_request import team

	_only_admin()
	rows = frappe.get_all(
		TASK, {"task_type": STAFF_TASK, "status": OPEN}, list(FIELDS), order_by="due_at asc, creation asc"
	)
	counts = {}
	for row in rows:
		counts[row.assigned_to] = counts.get(row.assigned_to, 0) + 1
	mine = {"assigned_to": person} if person else {}
	rows = [_row(r) for r in rows if not person or r.assigned_to == person]
	done = frappe.get_all(
		TASK,
		{"task_type": STAFF_TASK, "status": DONE, **mine},
		list(FIELDS),
		order_by="completed_on desc",
		limit=DONE_ROWS,
	)
	rules = frappe.get_all(RULE, mine, list(RULE_FIELDS), order_by="is_active desc, creation desc")
	for rule in rules:
		rule.assignee = get_fullname(rule.assigned_to)
	return {
		"team": [{"user": u.name, "name": u.full_name, "open": counts.get(u.name, 0)} for u in team()],
		"waiting": [r for r in rows if r.submitted_on],
		"open": sorted((r for r in rows if not r.submitted_on), key=lambda r: not r.late),
		"done": [_row(r) for r in done],
		"rules": rules,
	}


def _row(row):
	row.assignee = get_fullname(row.assigned_to)
	row.late = bool(row.due_at and not row.submitted_on and getdate(row.due_at) < getdate(today()))
	return row


def to_check() -> int:
	"""How many finished tasks wait for the admin's tick (the count on the screen's tab)."""
	if not is_admin():
		return 0
	waiting = {"task_type": STAFF_TASK, "status": OPEN, "submitted_on": ("is", "set")}
	return frappe.db.count(TASK, waiting)


@frappe.whitelist(methods=["POST"])
def add(values: str | dict) -> dict:
	"""A task for each of the people chosen. values: users, subject, description, priority, due_date,
	repeat_every (empty: once), weekday, month_day."""
	_only_admin()
	values = frappe._dict(frappe.parse_json(values))
	users = [u for u in frappe.parse_json(values.users or "[]") if u]
	if not users:
		frappe.throw(_("Choose who does the task."), frappe.MandatoryError)
	subject = (values.subject or "").strip()
	if not subject:
		frappe.throw(_("Write what is asked for."), frappe.MandatoryError)
	made = {"tasks": [], "rules": []}
	for user in dict.fromkeys(users):
		if not values.repeat_every:
			due = values.due_date or today()
			made["tasks"] += _give(user, subject, values.description, values.priority, due)
			continue
		rule = frappe.get_doc({"doctype": RULE, "assigned_to": user, "is_active": 1})
		rule.update(_rule_values(values, subject))
		rule.insert()
		made["rules"].append(rule.name)
		made["tasks"] += _make_if_due(rule)
	return made


def _rule_values(values, subject: str) -> dict:
	return {
		"subject": subject,
		"description": values.description,
		"priority": values.priority or NORMAL,
		"repeat_every": values.repeat_every,
		"weekday": values.weekday,
		"month_day": cint(values.month_day),
	}


@frappe.whitelist(methods=["POST"])
def edit_task(task: str, values: str | dict) -> None:
	_only_admin()
	doc = _open_task(task)
	values = frappe._dict(frappe.parse_json(values))
	doc.subject = (values.subject or "").strip()
	doc.description, doc.priority = values.description, values.priority or NORMAL
	doc.due_at = f"{getdate(values.due_date)} {END_OF_DAY}" if values.due_date else None
	doc.save()


@frappe.whitelist(methods=["POST"])
def edit_rule(rule: str, values: str | dict) -> None:
	"""From the next one on: the task the person has now stays as it was given."""
	_only_admin()
	values = frappe._dict(frappe.parse_json(values))
	doc = frappe.get_doc(RULE, rule)
	days = _days(doc)
	doc.update(_rule_values(values, (values.subject or "").strip()))
	doc.save()
	if _days(doc) != days:
		_from_today(doc)


def _days(rule) -> tuple:
	return (rule.repeat_every, rule.weekday or None, cint(rule.month_day))


def _from_today(rule) -> None:
	"""The rule starts from today: the days before are not made up for."""
	rule.db_set("last_made", getdate(today()) - timedelta(days=1))
	_make_if_due(rule)


@frappe.whitelist(methods=["POST"])
def set_active(rule: str, active: int) -> None:
	"""Stop a repeating task, or start it again from today: the days it was stopped are not made up."""
	_only_admin()
	doc = frappe.get_doc(RULE, rule)
	started = cint(active) and not doc.is_active
	doc.is_active = cint(active)
	doc.save()
	if started:
		_from_today(doc)


@frappe.whitelist(methods=["POST"])
def send_now(rule: str) -> list[str]:
	"""Give the repeating task now, without waiting for its day."""
	_only_admin()
	doc = frappe.get_doc(RULE, rule)
	if _unfinished(rule):
		frappe.throw(_("{0} has this task already, not finished yet.").format(get_fullname(doc.assigned_to)))
	made = _make(doc, today())
	if last_due(doc) == getdate(today()):
		doc.db_set("last_made", today())  # today's is given: the daily job does not repeat it
	return made


@frappe.whitelist(methods=["POST"])
def approve(task: str) -> None:
	"""The admin's tick: the task is done."""
	_only_admin()
	doc = _open_task(task)
	doc.status = DONE
	doc.save()
	_notify([doc.assigned_to], doc.name, lambda: _("Approved: {0}").format(doc.subject))


@frappe.whitelist(methods=["POST"])
def send_back(task: str, reason: str) -> None:
	"""Not as asked: it is the person's again, with what is missing."""
	_only_admin()
	doc = _open_task(task)
	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("Write what is missing."), frappe.MandatoryError)
	if not doc.submitted_on:
		frappe.throw(_("{0} has not finished this task yet.").format(get_fullname(doc.assigned_to)))
	doc.submitted_on, doc.return_reason = None, reason
	doc.save()
	_notify([doc.assigned_to], doc.name, lambda: _("Sent back: {0}: {1}").format(doc.subject, reason))


@frappe.whitelist(methods=["POST"])
def cancel(task: str) -> None:
	"""The task is not wanted any more: it leaves the person's list and stays on record, cancelled."""
	_only_admin()
	doc = _open_task(task)
	doc.status = "Cancelled"
	doc.save()


def _open_task(name: str):
	doc = frappe.get_doc(TASK, name)
	if doc.task_type != STAFF_TASK:
		frappe.throw(_("{0} is not a task given by the admin.").format(name))
	if doc.status != OPEN:
		frappe.throw(_("This task is already {0}.").format(_(doc.status)))
	return doc


# --- the person's side -----------------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
def finish(task: str, note: str | None = None, file_url: str | None = None) -> None:
	"""The person says it is finished; it stays open until the admin ticks it."""
	from smart_power.sp_sales.quote_request import _users_with

	doc = _open_task(task)
	if doc.assigned_to != frappe.session.user:
		frappe.throw(_("This task is not yours."), frappe.PermissionError)
	if doc.submitted_on:
		frappe.throw(_("This task already waits for the admin."))
	values = {"submitted_on": now_datetime(), "staff_note": (note or "").strip(), "return_reason": None}
	if file_url:
		values["staff_file"] = _attach(doc.name, file_url)
	doc.db_set(values)
	publish(doc.assigned_to)
	person = get_fullname(doc.assigned_to)
	admins = _users_with(ADMIN_ROLE)
	_notify(admins, doc.name, lambda: _("{0} finished: {1}").format(person, doc.subject))
	for admin in admins:
		publish(admin)


def _attach(task: str, file_url: str) -> str:
	"""The file the person has just uploaded becomes the task's: whoever sees the task opens it."""
	mine = {"file_url": file_url, "owner": frappe.session.user, "attached_to_name": ("is", "not set")}
	name = frappe.db.get_value("File", mine)
	if not name:
		frappe.throw(_("Upload the file again: it was not found."))
	frappe.db.set_value("File", name, {"attached_to_doctype": TASK, "attached_to_name": task})
	return file_url
