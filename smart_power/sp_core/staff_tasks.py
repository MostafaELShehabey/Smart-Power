"""The tasks the admin gives the staff (Eng. Mohamed, 30-12-2026).

    the admin adds a task for one or more of the staff: once, or every day, week or month
    → it is on the person's own «Staff Tasks» screen (and in «My Tasks»), with a notification
    → the person says it is in progress, and comments on it as they go; the admin answers there
    → the person says it is finished, with a note and a file; it stays open, waiting for the admin
    → the admin or the project manager says how it went: done right, not done, or back to the person
      with what is missing. Nobody but the admin says it of the project manager's own tasks.

A task is an SP Task of the type "Staff Task"; one that repeats is made from its SP Staff Task Rule by
the daily job (create_due), or at once with "Send Now". A person who has not finished the last one is
not given it again: that one stays, with its own date, and shows late.

Whether the project manager supervises a task is the admin's to say as it is written (its manager_sees;
Eng. Mohamed, 1-1-2027): they are told of it, follow it and check it. Else they do not see it, and the admin
follows it himself. The employee's own setting (SP Staff Task Person) is what the choice starts from.

The task, its details and the comments may be said by voice: the words are written, and the recording is
kept. What was done is kept by the year and the month it was closed in (done; Eng. Mohamed, 1-1-2027).
"""

import calendar
from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import add_months, cint, get_fullname, getdate, now_datetime, today

from smart_power.sp_core.inbox import DONE, NORMAL, OPEN, STAFF_TASK, TASK, create_task, publish
from smart_power.sp_core.services.files import hang

RULE, EVENT = "SP Staff Task Rule", "staff_task"
COMMENT, PERSON = "SP Staff Task Comment", "SP Staff Task Person"
YES, NO = "Yes", "No"  # a task's own manager_sees; empty: as its person's
SAID, STARTED, FINISHED, SENT_BACK = "Comment", "In Progress", "Finished", "Sent Back"
PROBLEM = "Problem"  # what stops the person; and how a closed task went:
RIGHT, NOT_DONE = "Done Right", "Not Done"
TITLE = 119  # sp-allow-number: the letters of a task's title; a longer text goes whole in its details
DAILY, WEEKLY, MONTHLY = "Daily", "Weekly", "Monthly"
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
DAY_OFF = WEEKDAYS.index("Friday")
MONTH_DAYS = 31  # sp-allow-number: the days of the longest month
END_OF_DAY = "23:59:00"
ONLY_SAID = "Said by voice: play the recording"  # the title of a task with no written words
ADMIN_ROLE, ADMIN_ROLES = "SP Admin", {"SP Admin", "System Manager"}
MANAGER_ROLE = "SP Project Manager"
FIELDS = (
	"name",
	"subject",
	"description",
	"priority",
	"assigned_to",
	"due_at",
	"creation",
	"voice_note",
	"details_voice",
	"started_on",
	"submitted_on",
	"return_reason",
	"completed_on",
	"completed_by",
	"staff_result",
	"staff_rule",
	"manager_sees",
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
	"creation",
	"voice_note",
	"details_voice",
	"manager_sees",
)
VOICES = ("voice_note", "details_voice")  # of what is asked for, and of its details


def is_admin(user: str | None = None) -> bool:
	user = user or frappe.session.user
	return user == "Administrator" or bool(ADMIN_ROLES & set(frappe.get_roles(user)))


def _only_admin() -> None:
	if not is_admin():
		frappe.throw(_("Only the admin gives the staff tasks and ticks them done."), frappe.PermissionError)


def is_reviewer(user: str | None = None) -> bool:
	"""Sees the whole staff's tasks and says how they went: the admin and the project manager."""
	user = user or frappe.session.user
	return is_admin(user) or MANAGER_ROLE in frappe.get_roles(user)


def _not_followed() -> set[str]:
	"""The employees whose tasks the project manager does not follow, as the admin set."""
	return set(frappe.get_all(PERSON, {"manager_sees": 0}, pluck="user"))


def _followed(task, hidden: set[str]) -> bool:
	"""The project manager follows the task (or the repeating one): what it says itself comes first.
	Their own is always before them."""
	if MANAGER_ROLE in frappe.get_roles(task.assigned_to):
		return True
	if task.manager_sees:
		return task.manager_sees == YES
	return task.assigned_to not in hidden


def follows(task, user: str | None = None, hidden: set[str] | None = None) -> bool:
	"""The task is before this reviewer: the admin has all, the project manager what is not kept from
	them, and their own always."""
	user = user or frappe.session.user
	if is_admin(user):
		return True
	if not is_reviewer(user):
		return False
	return task.assigned_to == user or _followed(task, _not_followed() if hidden is None else hidden)


def _to_review(name: str):
	"""The open task, for one who may say how it went."""
	if not is_reviewer():
		frappe.throw(_("Only the admin or the project manager says how a task went."), frappe.PermissionError)
	doc = _open_task(name)
	if doc.assigned_to == frappe.session.user or not follows(doc):
		_only_admin()
	return doc


def _save_reviewed(doc) -> None:
	doc.flags.staff_reviewed = True  # _to_review let them: the task's form stays closed to them
	doc.save(ignore_permissions=True)


def check_change(doc) -> None:
	"""SP Task's validate: the staff do not change such a task on its form, or close it themselves."""
	if doc.flags.staff_reviewed:
		return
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
	return _give(rule.assigned_to, due, rule, rule.name)


def _unfinished(rule: str) -> bool:
	"""The person still has the rule's last task. One that waits for the admin is finished for them."""
	return bool(
		frappe.db.exists(TASK, {"staff_rule": rule, "status": OPEN, "submitted_on": ("is", "not set")})
	)


def _give(user: str, due, what, rule=None) -> list[str]:
	"""what: its subject, description, priority, manager_sees and VOICES."""
	subject = what.subject
	names = create_task(
		STAFF_TASK,
		None,
		None,
		user,
		subject,
		description=what.description,
		due_at=f"{getdate(due)} {END_OF_DAY}" if due else None,
		priority=what.priority or NORMAL,
	)
	for name in names:
		own = {"staff_rule": rule, "manager_sees": what.manager_sees}
		frappe.db.set_value(TASK, name, own, update_modified=False)
		for field in VOICES:
			if what.get(field):
				frappe.db.set_value(TASK, name, field, what.get(field), update_modified=False)
				hang(what.get(field), TASK, name)
		_notify([user], name, lambda: _("New task: {0}").format(subject))
	return names


def _notify(users, task: str, subject) -> None:
	from smart_power.notify import send

	send(EVENT, [u for u in users if u != frappe.session.user], TASK, task, subject)


# --- the screen: the reviewers', and each person's own ---------------------------------------------


@frappe.whitelist()
def board(person: str | None = None) -> dict:
	"""The staff's tasks, of all or of one person: what waits to be checked, what is not finished yet
	(one with a problem first, then the late), the repeating ones (the admin's), and how many were
	closed in each month (done has them). Whoever is not a reviewer has their own."""
	from smart_power.sp_sales.quote_request import team

	admin, reviewer = is_admin(), is_reviewer()
	if not reviewer:
		person = frappe.session.user
	rows = frappe.get_all(
		TASK, {"task_type": STAFF_TASK, "status": OPEN}, list(FIELDS), order_by="due_at asc, creation asc"
	)
	counts, hidden = {}, _not_followed()
	if reviewer:
		rows = [r for r in rows if follows(r, hidden=hidden)]
	rows = [_row(r, hidden) for r in rows]
	for row in rows:
		has = counts.setdefault(row.assigned_to, {"open": 0, "late": 0, "waiting": 0})
		has["waiting" if row.submitted_on else "open"] += 1
		has["late"] += row.late
	mine = {"assigned_to": person} if person else {}
	rows = [r for r in rows if not person or r.assigned_to == person]
	_with_comments(rows)
	rules = []
	if admin:
		rules = frappe.get_all(RULE, mine, list(RULE_FIELDS), order_by="is_active desc, creation desc")
	for rule in rules:
		rule.assignee = get_fullname(rule.assigned_to)
		rule.followed = _followed(rule, hidden)
	return {
		"is_admin": admin,
		"is_reviewer": reviewer,
		"team": [_person(u, counts, hidden) for u in team() if admin or _is_before(u.name, counts, hidden)]
		if reviewer
		else [],
		"waiting": [r for r in rows if r.submitted_on],
		"open": sorted((r for r in rows if not r.submitted_on), key=lambda r: (not r.problem, not r.late)),
		"done": _done_months(mine, hidden if reviewer else None),
		"rules": rules,
	}


def _done_months(mine: dict, hidden: set[str] | None) -> list[dict]:
	"""The months something was closed in, the oldest first. hidden: the reader is a reviewer, and has
	only what they follow."""
	closed = frappe.get_all(
		TASK,
		{"task_type": STAFF_TASK, "status": DONE, "completed_on": ("is", "set"), **mine},
		["assigned_to", "manager_sees", "completed_on"],
		order_by="completed_on asc",
	)
	months = {}
	for r in closed:
		if hidden is None or follows(r, hidden=hidden):
			month = (r.completed_on.year, r.completed_on.month)
			months[month] = months.get(month, 0) + 1
	return [{"year": year, "month": month, "count": n} for (year, month), n in months.items()]


@frappe.whitelist()
def done(year: int, month: int, person: str | None = None) -> list:
	"""What was closed in a month, the last day first, of all or of one person. Whoever is not a
	reviewer has their own."""
	reviewer, hidden = is_reviewer(), _not_followed()
	if not reviewer:
		person = frappe.session.user
	first = getdate(f"{cint(year)}-{cint(month)}-01")
	filters = [
		["task_type", "=", STAFF_TASK],
		["status", "=", DONE],
		["completed_on", ">=", first],
		["completed_on", "<", add_months(first, 1)],
	]
	if person:
		filters.append(["assigned_to", "=", person])
	rows = frappe.get_all(TASK, filters, list(FIELDS), order_by="completed_on desc")
	rows = [_row(r, hidden) for r in rows if not reviewer or follows(r, hidden=hidden)]
	_with_comments(rows)
	return rows


def _person(user, counts: dict, hidden: set[str]) -> dict:
	"""An employee's card. followed: the project manager follows their tasks in general."""
	card = {"user": user.name, "name": user.full_name, "followed": user.name not in hidden}
	card["is_manager"] = MANAGER_ROLE in frappe.get_roles(user.name)
	card["supervises"] = card["is_manager"] and not is_admin(user.name)
	return {**card, **counts.get(user.name, {})}


def _is_before(user: str, counts: dict, hidden: set[str]) -> bool:
	"""The project manager has the employee's card: followed, or with a task they are to follow."""
	return user not in hidden or user in counts or user == frappe.session.user


def _row(row, hidden: set[str]):
	row.assignee = get_fullname(row.assigned_to)
	row.checked_by = get_fullname(row.completed_by) if row.completed_by else None
	row.followed = _followed(row, hidden)
	at_work = row.due_at and not row.submitted_on and not row.completed_on
	row.late = bool(at_work and getdate(row.due_at) < getdate(today()))
	return row


def _with_comments(rows: list) -> None:
	said = {}
	for c in frappe.get_all(
		COMMENT,
		{"parenttype": TASK, "parent": ("in", [r.name for r in rows] or [""])},
		["name", "parent", "kind", "note", "voice_note", "file", "said_by", "said_at"],
		order_by="idx asc",
	):
		c.by = get_fullname(c.said_by)
		said.setdefault(c.parent, []).append(c)
	for row in rows:
		row.comments = said.get(row.name, [])
		theirs = [c.kind for c in row.comments if c.said_by == row.assigned_to]
		row.problem = bool(theirs) and theirs[-1] == PROBLEM and not row.submitted_on


def waiting() -> int:
	"""The count beside the screen in the menu: for the admin, the finished tasks that wait to be
	checked; for anyone else, their own not finished yet; for the project manager, both."""
	me, among = frappe.session.user, {"task_type": STAFF_TASK, "status": OPEN}
	to_check = {**among, "submitted_on": ("is", "set")}
	if is_admin():
		return frappe.db.count(TASK, to_check)
	mine = frappe.db.count(TASK, {**among, "assigned_to": me, "submitted_on": ("is", "not set")})
	if not is_reviewer():
		return mine
	theirs = frappe.get_all(TASK, {**to_check, "assigned_to": ("!=", me)}, ["assigned_to", "manager_sees"])
	hidden = _not_followed()
	return mine + len([t for t in theirs if follows(t, hidden=hidden)])


def for_inbox(names: list[str]) -> dict:
	"""How the person's own tasks stand, by name, for their inbox: as on this screen."""
	hidden = _not_followed()
	rows = frappe.get_all(TASK, {"name": ("in", names or [""])}, list(FIELDS))
	rows = [_row(r, hidden) for r in rows]
	_with_comments(rows)
	return {r.name: r for r in rows}


@frappe.whitelist(methods=["POST"])
def set_followed(users: str | list, followed: int) -> None:
	"""The project manager follows these employees' tasks in general, or does not. A task that says
	otherwise for itself stays as it says."""
	_only_admin()
	for user in frappe.parse_json(users):
		name = frappe.db.exists(PERSON, {"user": user})
		doc = frappe.get_doc(PERSON, name) if name else frappe.new_doc(PERSON, user=user)
		doc.manager_sees = cint(followed)
		doc.save()
	for manager in _managers():
		publish(manager)


def _managers() -> list[str]:
	from smart_power.sp_sales.quote_request import _users_with

	return _users_with(MANAGER_ROLE)


def _tell_supervisors(name: str) -> None:
	"""The project manager hears of a task put under their supervision, to begin to follow it."""
	task = frappe.db.get_value(TASK, name, ["subject", "assigned_to", "manager_sees"], as_dict=True)
	users = [u for u in _managers() if u != task.assigned_to and not is_admin(u) and follows(task, u)]
	person = get_fullname(task.assigned_to)
	_notify(users, name, lambda: _("Under your supervision: {0} ({1})").format(task.subject, person))
	for user in users:
		publish(user)


@frappe.whitelist(methods=["POST"])
def add(values: str | dict) -> dict:
	"""A task for each of the people chosen. values: users, subject, description, priority, due_date,
	repeat_every (empty: once), weekday, month_day, voice and details_voice (what upload_voice gave),
	manager_sees (Yes, No, or empty: as each person's own setting)."""
	_only_admin()
	values = frappe._dict(frappe.parse_json(values))
	users = [u for u in frappe.parse_json(values.users or "[]") if u]
	if not users:
		frappe.throw(_("Choose who does the task."), frappe.MandatoryError)
	for url in (values.voice, values.details_voice):
		if url:
			_own_file(url)
	what = _what(values)
	made = {"tasks": [], "rules": []}
	for user in dict.fromkeys(users):
		if not values.repeat_every:
			made["tasks"] += _give(user, values.due_date or today(), what)
			continue
		rule = frappe.get_doc({"doctype": RULE, "assigned_to": user, "is_active": 1})
		rule.update({**what, **_repeat(values)})
		rule.insert()
		for field in VOICES:
			hang(what.get(field), RULE, rule.name)
		made["rules"].append(rule.name)
		made["tasks"] += _make_if_due(rule)
	for name in made["tasks"]:
		_tell_supervisors(name)
	return made


def _what(values) -> frappe._dict:
	"""What is asked for: a long text (one said by voice) is the task's details, with its beginning as
	the title."""
	text = (values.subject or "").strip()
	if not text and values.voice:
		text = _(ONLY_SAID)
	if not text:
		frappe.throw(_("Write what is asked for."), frappe.MandatoryError)
	details = (values.description or "").strip()
	title = " ".join(text.split())
	if len(title) > TITLE:
		title = title[:TITLE].rsplit(" ", 1)[0] + "…"
		details = "\n".join(part for part in (text, details) if part)
	return frappe._dict(
		subject=title,
		description=details,
		priority=values.priority or NORMAL,
		voice_note=values.voice,
		details_voice=values.details_voice,
		manager_sees=values.manager_sees if values.manager_sees in (YES, NO) else None,
	)


def _changed(values) -> dict:
	"""What an edit changes of it: the recordings stay."""
	what = _what(values)
	for field in VOICES:
		what.pop(field)
	return what


def _repeat(values) -> dict:
	return {
		"repeat_every": values.repeat_every,
		"weekday": values.weekday,
		"month_day": cint(values.month_day),
	}


@frappe.whitelist(methods=["POST"])
def edit_task(task: str, values: str | dict) -> None:
	_only_admin()
	doc = _open_task(task)
	values = frappe._dict(frappe.parse_json(values))
	followed = _followed(doc, _not_followed())
	doc.update(_changed(values))
	doc.due_at = f"{getdate(values.due_date)} {END_OF_DAY}" if values.due_date else None
	doc.save()
	if followed == _followed(doc, _not_followed()):
		return
	if not followed:
		return _tell_supervisors(doc.name)
	for user in _managers():
		publish(user)  # it leaves their screen


@frappe.whitelist(methods=["POST"])
def edit_rule(rule: str, values: str | dict) -> None:
	"""From the next one on: the task the person has now stays as it was given."""
	_only_admin()
	values = frappe._dict(frappe.parse_json(values))
	doc = frappe.get_doc(RULE, rule)
	days = _days(doc)
	doc.update({**_changed(values), **_repeat(values)})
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
	"""The tick: the task is done, and done right."""
	doc = _to_review(task)
	doc.status, doc.staff_result = DONE, RIGHT
	_save_reviewed(doc)
	_notify([doc.assigned_to], doc.name, lambda: _("Approved: {0}").format(doc.subject))


@frappe.whitelist(methods=["POST"])
def close_not_done(task: str, reason: str) -> None:
	"""Closed without being done, as the person's comments say: why stays on it."""
	doc = _to_review(task)
	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("Write why it was not done."), frappe.MandatoryError)
	doc.status, doc.staff_result = DONE, NOT_DONE
	_save_reviewed(doc)
	_say(doc, NOT_DONE, reason)
	_notify([doc.assigned_to], doc.name, lambda: _("Closed, not done: {0}: {1}").format(doc.subject, reason))


@frappe.whitelist(methods=["POST"])
def send_back(task: str, reason: str) -> None:
	"""Not as asked: it is the person's again, with what is missing."""
	doc = _to_review(task)
	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("Write what is missing."), frappe.MandatoryError)
	if not doc.submitted_on:
		frappe.throw(_("{0} has not finished this task yet.").format(get_fullname(doc.assigned_to)))
	doc.submitted_on, doc.return_reason = None, reason
	_save_reviewed(doc)
	_say(doc, SENT_BACK, reason)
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


# --- what is said on it, and the person's side -----------------------------------------------------


@frappe.whitelist(methods=["POST"])
def upload_voice() -> str:
	"""What was said, recorded (the request's `file`), for the task or the comment saved after it."""
	from smart_power.sp_winch.field_page import save_voice

	has_one = {"task_type": STAFF_TASK, "status": OPEN, "assigned_to": frappe.session.user}
	if not (is_reviewer() or frappe.db.exists(TASK, has_one)):
		_only_admin()
	upload = frappe.request.files.get("file") if frappe.request else None
	if not upload:
		frappe.throw(_("Record the voice note first."))
	return save_voice(upload.filename, upload.mimetype, upload.stream.read())


@frappe.whitelist(methods=["POST"])
def remove_voice(name: str, field: str = "voice_note", comment: str | None = None, rule: int = 0) -> None:
	"""Delete a recording, and keep what was written of it (Eng. Mohamed, 1-1-2027): the admin any of
	them, and anyone else what they said themselves in a comment, while the task is open."""
	doctype = RULE if cint(rule) else TASK
	doc = frappe.get_doc(doctype, name)
	if not comment:
		_only_admin()
		if field not in VOICES:
			frappe.throw(_("The recording was not found."))
		if field == "voice_note" and doc.subject == _(ONLY_SAID):
			frappe.throw(_("What is asked for is in the recording only. Write it first, from Edit."))
		url = doc.get(field)
		doc.db_set(field, None)
	else:
		row = next((c for c in doc.get("staff_comments") or [] if c.name == comment), None)
		if not row:
			frappe.throw(_("The recording was not found."))
		if not is_admin() and not (row.said_by == frappe.session.user and doc.status == OPEN):
			frappe.throw(_("Only the admin, or who recorded it, deletes it."), frappe.PermissionError)
		url = row.voice_note
		if row.kind == SAID and not row.note and not row.file:
			frappe.db.delete(COMMENT, {"name": row.name})  # nothing else was said in it
		else:
			frappe.db.set_value(COMMENT, row.name, "voice_note", None)
	_delete_recording(url, doctype, name)
	publish(doc.assigned_to)


def _delete_recording(url: str | None, doctype: str, name: str) -> None:
	"""The file leaves this record; and the disk, once no other task has it."""
	if not url:
		return
	files = {"file_url": url}
	fields = [(d, f) for d in (TASK, RULE) for f in VOICES] + [(COMMENT, "voice_note")]
	if any(frappe.db.exists(d, {f: url}) for d, f in fields):
		if any(frappe.db.exists(doctype, {"name": name, f: url}) for f in VOICES):
			return
		files.update(attached_to_doctype=doctype, attached_to_name=name)
	for file in frappe.get_all("File", files, pluck="name"):
		frappe.delete_doc("File", file, ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def comment(
	task: str,
	note: str | None = None,
	file_url: str | None = None,
	voice: str | None = None,
	started: int = 0,
	problem: int = 0,
) -> None:
	"""What the person or a reviewer says on a task not closed yet. started: the person is on it now;
	problem: something stops them, and it shows on the task until they say something else."""
	doc = _open_task(task)
	mine = doc.assigned_to == frappe.session.user
	if not (mine or follows(doc)):
		frappe.throw(_("This task is not yours."), frappe.PermissionError)
	starts = bool(cint(started) and mine and not doc.started_on)
	if not (starts or (note or "").strip() or voice or file_url):
		frappe.throw(_("Write the comment, or say it by voice."), frappe.MandatoryError)
	stuck = bool(cint(problem) and mine)
	_say(doc, STARTED if starts else PROBLEM if stuck else SAID, note, voice, file_url)
	if starts:
		doc.db_set("started_on", now_datetime())
	person = get_fullname(frappe.session.user)
	if starts:
		_tell(doc, lambda: _("{0} is on it: {1}").format(person, doc.subject))
	elif stuck:
		_tell(doc, lambda: _("{0} has a problem with: {1}").format(person, doc.subject))
	else:
		_tell(doc, lambda: _("{0} commented on: {1}").format(person, doc.subject))


def _say(doc, kind: str, note=None, voice=None, file_url=None) -> None:
	for url in (voice, file_url):
		if not url:
			continue
		# whoever sees the task opens it
		frappe.db.set_value(
			"File", _own_file(url), {"attached_to_doctype": TASK, "attached_to_name": doc.name}
		)
	row = {"kind": kind, "note": (note or "").strip(), "voice_note": voice, "file": file_url}
	row.update(said_by=frappe.session.user, said_at=now_datetime())
	doc.append("staff_comments", row).db_insert()  # the task itself is the admin's to change


def _own_file(url: str) -> str:
	"""The file this user has just uploaded, on no record yet."""
	mine = {"file_url": url, "owner": frappe.session.user, "attached_to_name": ("is", "not set")}
	name = frappe.db.get_value("File", mine)
	if not name:
		frappe.throw(_("Upload the file again: it was not found."))
	return name


def _tell(doc, subject) -> None:
	"""The other side hears of it, and every open screen follows."""
	from smart_power.sp_sales.quote_request import _users_with

	managers = [u for u in _managers() if follows(doc, u)]
	everyone = dict.fromkeys([doc.assigned_to, *_users_with(ADMIN_ROLE), *managers])
	_notify(list(everyone), doc.name, subject)
	for user in everyone:
		publish(user)


@frappe.whitelist(methods=["POST"])
def finish(task: str, note: str | None = None, file_url: str | None = None, voice: str | None = None) -> None:
	"""The person says it is finished; it stays open until it is checked."""
	doc = _open_task(task)
	if doc.assigned_to != frappe.session.user:
		frappe.throw(_("This task is not yours."), frappe.PermissionError)
	if doc.submitted_on:
		frappe.throw(_("This task already waits for the admin."))
	_say(doc, FINISHED, note, voice, file_url)
	doc.db_set({"submitted_on": now_datetime(), "return_reason": None})
	person = get_fullname(doc.assigned_to)
	_tell(doc, lambda: _("{0} finished: {1}").format(person, doc.subject))
