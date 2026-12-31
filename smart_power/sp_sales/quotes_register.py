"""«عروض الأسعار», the quotes by year and month (Eng. Mohamed, 24-12-2026): each year has its months with
every quote, open and closed together by their day, the newest first, and the customers' requests that
have no quote yet, to be taken and quoted. It opens on the last year. The years are the one division
(28-12-2026: not the open ones in a place and the year in another): each year and each closed month
says how many of it are open and late. A quote opens on the customer's file: the price analysis, the quotes, the
photos and whatever was uploaded.

    register(year, search)      a year's quotes, the last one's first; a search looks in every year
    register(waiting=1)         what waits in all the years: the dashboard's late requests
    quote(name)                 a quote: its steps, the customer's quotes and files
    finish(name)                its creator says it is done: whoever follows it up is told
    ask_change(name, note)      the customer wants the quote changed: it goes round again
    reopen(name)                the admin opens a closed one again
    add_files(name, file_urls)  files put on a quote, kept in the customer's folder

A quote goes through steps: made, sent, followed up, closed. It is closed by whoever follows it up or by
its creator: refused, with the reason (followup.mark_lost), or accepted (board.intends_to_proceed), and
then the confirmed deposit takes it to the projects. A closed quote stays in its month, and whoever could open it and its files still does, each by their own rights: closing ends
the work with the customer, not the reading.

A change goes round the same way (Eng. Mohamed, 24-12-2026): asked for after the sending, or after the
customer accepted and before the contract, it is made as a new version, sent and followed up. In the
projects the scope changes by change orders (sp_stations.change_order), shown with the quote.

A quote is in the month it was opened in, its first version's date, and stays there when a new version
is made: one row, with the last version's total and status (Eng. Mohamed: the last quote's).

Its files are the customer's folder in the database («عروض الأسعار», case_archive), under the folder's
own rules: a sheet, which holds the cost, is shown only to whoever sees the cost of the quote. A file
attached to the quote or its case that has not reached the folder yet is shown with them, by the same
rules.
"""

import json
import os

import frappe
from frappe import _
from frappe.model.docstatus import DocStatus
from frappe.utils import cint, cstr, get_datetime, getdate, now_datetime

from smart_power.sp_core import library as lib
from smart_power.sp_core.setup.role_catalogue import COST_ROLES
from smart_power.sp_finance.customer_payment import PAYMENT, PENDING, can_record
from smart_power.sp_sales import case_archive
from smart_power.sp_sales.followers import cases_of
from smart_power.sp_sales.followup import RESULTS, VOICE, WANTS_REVISION, entries, last_entries, may_log
from smart_power.sp_sales.late import changing_since, positions
from smart_power.sp_sales.quotation import NEEDS_REPRICING
from smart_power.sp_sales.quote_queue import OPEN_STATUSES, OVERDUE, get_queue

QUOTATION, CASE = "Quotation", "SP Case"
CANCELLED = DocStatus.cancelled()
REQUEST, QUOTE, READY, SENT, FOLLOW_UP = "Request", "Quote", "Ready", "Sent", "Follow-up"
REVISION, CHANGE = "Revision", "Change"
ACCEPTED, WON, LOST = "Accepted", case_archive.WON, case_archive.LOST
EVENTS = (REQUEST, QUOTE, READY, SENT, FOLLOW_UP, REVISION, ACCEPTED, WON, LOST, CHANGE)
LAST = float("inf")  # after every version's own days
MAKING, TO_SEND, TO_FOLLOW, FOLLOWED = "Making", "To Send", "To Follow", "Followed"
REVISING = "Revising"
STATION, CHANGE_ORDER = "SP Station", "SP Change Order"
READY_EVENT = "quote_ready"
FIELDS = [
	"name",
	"sp_root",
	"sp_case",
	"sp_version",
	"sp_option_label",
	"transaction_date",
	"customer_name",
	"party_name",
	"sp_system_type",
	"sp_size",
	"grand_total",
	"rounded_total",
	"sp_status",
	"sp_repricing_note",
	"status",
	"sp_is_approved",
	"sp_quote_creator",
	"sp_follow_up_owner",
	"docstatus",
	"creation",
	"sp_ready_on",
]


# --- the years and the months --------------------------------------------------------------------


@frappe.whitelist()
def register(year: int | str | None = None, search: str | None = None, waiting: int = 0) -> dict:
	search = cstr(search).strip()
	rows, requests = _rows(search), _requests(search)
	years = sorted(
		{r.opened.year for r in rows} | {getdate(r["opened"]).year for r in requests}, reverse=True
	)
	year = cint(year) if cint(year) in years else (years[0] if years else None)
	if search or cint(waiting):
		year = None

	def in_view(day) -> bool:
		return year is None or day.year == year

	shown = [r for r in rows if in_view(r.opened) and not (cint(waiting) and r.closing)]
	# what is not finished of the other years is counted on their buttons
	unfinished = [r for r in rows if r not in shown and r.closing not in (WON, LOST)]
	_progress(shown + unfinished)
	said = last_entries([r.sp_case for r in shown if r.sp_case])
	months: dict = {}

	def month_of(day) -> dict:
		return months.setdefault((day.year, day.month), {"requests": [], "quotes": []})

	for r in requests:
		if in_view(getdate(r["opened"])):
			month_of(getdate(r["opened"]))["requests"].append(r)
	for r in shown:  # open and closed together, by their day, the newest first
		r.said = said.get(r.sp_case)
		month_of(r.opened)["quotes"].append(_shown(r))
	return {
		"years": years,
		"counts": _counts(rows, requests),
		"year": year,
		"months": [{"year": y, "month": m, **months[(y, m)]} for y, m in sorted(months, reverse=True)],
	}


def _counts(rows: list, requests: list) -> dict:
	"""{year: {"quotes", "open", "late", "requests"}}: what a year holds, seen without opening it."""
	counts: dict = {}

	def add(year: int, *keys) -> None:
		of_year = counts.setdefault(year, {"quotes": 0, "open": 0, "late": 0, "requests": 0})
		for key in keys:
			of_year[key] += 1

	for r in rows:
		late = (r.now or {}).get("late")
		add(r.opened.year, "quotes", *(["open"] if not r.closing else []), *(["late"] if late else []))
	for r in requests:
		add(getdate(r["opened"]).year, "requests", *(["late"] if r["state"] == OVERDUE else []))
	return counts


def _requests(search: str) -> list:
	"""The open requests with no quote this user sees below, the oldest first: once a quote is made its
	row is the quote's. A quote creator sees a colleague's request too, marked with who took it."""
	if not frappe.has_permission(CASE, "read"):
		return []
	rows = get_queue()
	quoted = {"sp_case": ("in", [r.name for r in rows] or [""]), "docstatus": ("<", CANCELLED)}
	made = set()
	if frappe.has_permission(QUOTATION, "read"):
		made = set(frappe.get_list(QUOTATION, quoted, pluck="sp_case", limit_page_length=0))
	among = [r for r in rows if r.name not in made]
	if not search:
		return among
	look = search.casefold()
	return [
		r for r in among if any(look in cstr(r[f]).casefold() for f in ("name", "customer_name", "mobile"))
	]


def _rows(search: str) -> list:
	"""One row for each quote the user sees, the last opened first, each with the day it was opened."""
	or_filters = None
	if search:
		like = ("like", f"%{search}%")
		customers = frappe.get_all("Customer", {"sp_mobile": like}, pluck="name")
		or_filters = {"name": like, "customer_name": like, "sp_case": like}
		if customers:
			or_filters["party_name"] = ("in", customers)
	rows = frappe.get_list(
		QUOTATION,
		filters={"sp_is_latest": 1, "docstatus": ("<", CANCELLED)},
		or_filters=or_filters,
		fields=FIELDS,
		limit_page_length=0,
		order_by="creation desc",
	)
	one: dict = {}
	for r in rows:
		root = r.sp_root or r.name
		# an agreed version and a newer one are both marked the latest (quote_list): the newer shows
		if root not in one or cint(r.sp_version) > cint(one[root].sp_version):
			one[root] = r
	opened = dict(
		frappe.get_all(
			QUOTATION, {"name": ("in", list(one) or [""])}, ["name", "transaction_date"], as_list=True
		)
	)
	for root, r in one.items():
		r.opened = getdate(opened.get(root) or r.transaction_date)
	_closing(list(one.values()))
	return sorted(one.values(), key=lambda r: r.opened, reverse=True)


def _closing(rows: list) -> None:
	"""r.closing: how the quote was closed: accepted, won (its deposit is confirmed) or refused; None
	while it is open. The customer's request is closed with all its quotes."""
	cases = {}
	among = {"name": ("in", [r.sp_case for r in rows if r.sp_case] or [""])}
	for c in frappe.get_all(CASE, among, ["name", "status", "intends_to_proceed_on"]):
		accepted = ACCEPTED if c.intends_to_proceed_on else None
		cases[c.name] = c.status if c.status in (WON, LOST) else accepted
	for r in rows:
		if r.sp_case:
			r.closing = cases.get(r.sp_case)
		else:
			r.closing = {"Lost": LOST, "Ordered": WON}.get(r.status)


def _progress(rows: list) -> None:
	"""r.opener, r.mobile: who opened the customer's request, and the customer's mobile.
	r.events: the quote's days in order, [{"event", "number", "date"}] (Eng. Mohamed, 24-12-2026): the
	customer's request opened, the quote and each new version of it, its creator's «done», each send,
	each follow-up call, each change the customer asked for, how it was closed, and the change orders of
	its project. On one day they are in that order, one version after the other.
	r.step: where the last version is now; r.done: the steps it passed."""
	roots = {r.sp_root or r.name: r.name for r in rows}
	of_case: dict = {}
	for r in rows:
		if r.sp_case:
			of_case.setdefault(r.sp_case, []).append(r.name)
	days: dict = {r.name: [] for r in rows}

	def add(quotes, event, when, number=None, version=0):
		if when:
			for name in quotes:
				days[name].append((getdate(when), version, EVENTS.index(event), number or 0, event))

	among = {"name": ("in", list(of_case) or [""])}
	fields = ["name", "creation", "won_on", "lost_on", "status", "intends_to_proceed_on"]
	fields += ["requested_by", "owner", "mobile", "quote_creator", "accepted_quotation"]
	asked_by: dict = {}
	for c in frappe.get_all(CASE, among, fields):
		asked_by[c.name] = c
		add(of_case[c.name], REQUEST, c.creation)
		add(of_case[c.name], ACCEPTED, c.intends_to_proceed_on, version=LAST)
		add(of_case[c.name], WON, c.status == WON and c.won_on, version=LAST)
		add(of_case[c.name], LOST, c.status == LOST and c.lost_on, version=LAST)
	for order in _change_orders(list(of_case)):
		add(of_case[order.case], CHANGE, order.posting_date, order.number, LAST)
	versions: dict = {}
	chain = {"docstatus": ("<", CANCELLED)}
	either = {"sp_root": ("in", list(roots) or [""]), "name": ("in", list(roots) or [""])}
	fields = ["name", "sp_root", "sp_version", "transaction_date", "sp_ready_on"]
	for v in frappe.get_all(QUOTATION, chain, fields, or_filters=either):
		v.row = roots.get(v.sp_root) or roots[v.name]
		versions[v.name] = v
		number = cint(v.sp_version)
		add([v.row], QUOTE, v.transaction_date, number, number)
		add([v.row], READY, v.sp_ready_on, number, number)
	sent_at: dict = {}
	sends: dict = {}  # {case: [(when, version)]}
	sent = {"quotation": ("in", list(versions) or [""])}
	fields = ["quotation", "case", "sent_at"]
	for s in frappe.get_all(case_archive.SEND_LOG, sent, fields, order_by="sent_at asc"):
		number = cint(versions[s.quotation].sp_version)
		add([versions[s.quotation].row], SENT, s.sent_at, number, number)
		sent_at.setdefault(s.quotation, s.sent_at)
		sends.setdefault(s.case, []).append((s.sent_at, number))
	calls: dict = {}
	asked: dict = {}
	change = {"list_name": RESULTS, "code": WANTS_REVISION}
	revision = frappe.db.get_value("SP List Value", change)
	called = {"case": ("in", list(of_case) or [""]), "station": ("is", "not set")}
	fields = ["case", "call_time", "result"]
	for c in frappe.get_all(case_archive.CALL, called, fields, order_by="call_time asc"):
		# the version the customer had then
		version = max((v for when, v in sends.get(c.case, []) if when <= c.call_time), default=1)
		if revision and c.result == revision:
			asked[c.case] = c.call_time
			add(of_case[c.case], REVISION, c.call_time, version=version)
			continue
		calls.setdefault(c.case, []).append(c.call_time)
		add(of_case[c.case], FOLLOW_UP, c.call_time, len(calls[c.case]), version)
	at = positions(list(of_case))
	user, admin = frappe.session.user, lib.is_admin()
	followed_up = set() if admin else set(cases_of(user))
	records = can_record()
	waiting = {"case": ("in", list(of_case) or [""]), "is_deposit": 1, "status": PENDING}
	pending = dict(frappe.get_all(PAYMENT, waiting, ["case", "name"], as_list=True))
	for r in rows:
		request = asked_by.get(r.sp_case) or frappe._dict()
		r.opener, r.mobile = request.requested_by or request.owner, request.mobile
		r.events = [
			{"event": event, "number": n, "date": str(day)}
			for day, _version, _order, n, event in sorted(days[r.name])
		]
		# a submitted version with no send in the log was given to the customer outside the system
		since = sent_at.get(r.name) or (cint(r.docstatus) == 1 and r.transaction_date)
		followed = bool(since) and any(
			get_datetime(c) >= get_datetime(since) for c in calls.get(r.sp_case, [])
		)
		last_sent = sends[r.sp_case][-1][0] if r.sp_case in sends else None
		r.changing = not r.closing and bool(changing_since(r, asked.get(r.sp_case), last_sent))
		if r.changing and cint(r.docstatus) == 1:
			since, followed = None, False  # asked for, its new version not made yet: round again
		r.now = at.get(r.sp_case)  # the step it waits at, on whom, and whether it is late
		r.done = {
			"made": bool((r.sp_ready_on and not cint(r.docstatus)) or since),
			"sent": bool(since),
			"followed": followed,
			"closed": bool(r.closing),
		}
		if r.closing:
			r.step = r.closing
		elif since:
			r.step = FOLLOWED if followed else TO_FOLLOW
		elif r.done["made"]:
			r.step = TO_SEND
		else:
			r.step = REVISING if r.changing else MAKING
		# made, and waiting to go to the customer: for whom quote_send lets send it (quotation.can_send)
		sends_it = admin or user in (r.sp_quote_creator, request.quote_creator) or r.sp_case in followed_up
		open_draft = (
			r.sp_case and sends_it and not cint(r.docstatus) and r.step in (MAKING, REVISING, TO_SEND)
		)
		r.can_send = bool(open_draft and r.step == TO_SEND)
		# the customer may have it before it is marked done here: the same people say so at any time
		# (Eng. Mohamed, 26-12-2026)
		r.can_mark_sent = bool(open_draft)
		# accepted: its deposit is recorded from here (Eng. Mohamed, 28-12-2026), once; the admin then
		# opens it to confirm it, and the project is made
		paid = pending.get(r.sp_case)
		r.can_deposit = bool(r.closing == ACCEPTED and request.accepted_quotation and records and not paid)
		r.deposit_waits = bool(paid and r.closing == ACCEPTED)
		r.deposit = paid if admin and r.deposit_waits else None
		r.receipt_missing = bool(r.deposit) and _without_receipt(r.deposit)


def _without_receipt(payment: str) -> bool:
	from smart_power.sp_finance.customer_payment import receipt_missing

	fields = ["receipt_photo", "cheque", "receiving_account"]
	return receipt_missing(frappe.db.get_value(PAYMENT, payment, fields, as_dict=True))


def _change_orders(cases: list[str]) -> list:
	"""The submitted change orders of the cases' projects, numbered in each."""
	among = {"case": ("in", cases or [""])}
	stations = dict(frappe.get_all(STATION, among, ["name", "case"], as_list=True))
	orders = frappe.get_all(
		CHANGE_ORDER,
		{"station": ("in", list(stations) or [""]), "docstatus": DocStatus.submitted()},
		["station", "posting_date"],
		order_by="posting_date asc, creation asc",
	)
	counts: dict = {}
	for order in orders:
		order.case = stations[order.station]
		order.number = counts[order.case] = counts.get(order.case, 0) + 1
	return orders


def _shown(r) -> dict:
	return {
		"name": r.name,
		"customer": r.customer_name or r.party_name,
		"system": _system(r.sp_system_type),
		"size": r.sp_size,
		"total": r.rounded_total or r.grand_total,
		"status": r.sp_status or r.status,
		# «منتهي الصلاحية»: the main items whose prices changed
		"ended": r.sp_repricing_note if r.sp_status == NEEDS_REPRICING else None,
		"agreed": bool(r.sp_is_approved),
		"opened": str(r.opened),
		"events": r.events,
		"version": r.sp_version,
		"changing": r.changing,
		"step": r.step,
		"now": r.now,
		"said": r.get("said"),  # the last follow-up
		"done": r.done,
		"closing": r.closing,
		"can_send": r.can_send,
		"can_mark_sent": r.can_mark_sent,
		"case": r.sp_case,
		"can_deposit": r.can_deposit,
		"deposit": r.deposit,  # recorded, and waiting for the admin
		"deposit_waits": r.deposit_waits,
		"receipt_missing": r.receipt_missing,  # the admin attaches it later
		"mobile": r.mobile,
		"opener": _name(r.opener),
		"creator": _name(r.sp_quote_creator),
		"owner": _name(r.sp_follow_up_owner),
	}


def _system(name: str | None) -> str:
	"""The kind of station in the company's words (Eng. Mohamed, 24-12-2026); another kind by its name."""
	if not name:
		return ""
	value = frappe.get_cached_value("SP List Value", name, ["code", "value_ar"], as_dict=True) or {}
	stations = {
		"PUMP": _("Solar Power with a Pump"),
		"ONGRID": _("On-Grid Station"),
		"OFFGRID": _("Off-Grid Station"),
		"HYBRID": _("Hybrid Station"),
	}
	return stations.get(value.get("code")) or cstr(value.get("value_ar")) or cstr(name)


def _name(user: str | None) -> str:
	return frappe.utils.get_fullname(user) if user else ""


# --- a quote -------------------------------------------------------------------------------------


@frappe.whitelist()
def quote(name: str) -> dict:
	doc = frappe.get_doc(QUOTATION, name)
	doc.check_permission("read")
	root = doc.get("sp_root") or doc.name
	# every quote of the customer's request: the versions and the other options
	among = {"sp_case": doc.sp_case} if doc.get("sp_case") else {"name": doc.name}
	versions = frappe.get_list(
		QUOTATION,
		filters={**among, "docstatus": ("<", CANCELLED)},
		fields=FIELDS,
		limit_page_length=0,
		order_by="creation desc",
	)
	first = frappe.db.get_value(QUOTATION, root, "transaction_date") or doc.transaction_date
	row = next((v for v in versions if v.name == doc.name), None) or frappe._dict(doc.as_dict())
	row.opened = getdate(first)
	_closing([row])
	_progress([row])
	folder = _folder(doc.get("sp_case"))
	opens = bool(folder) and lib.rights().get(folder, (False, False))[0]
	return {
		**_shown(row),
		**_closed_by(doc, row, versions),
		"project": _project(doc, row),
		"case": doc.get("sp_case"),
		"date": str(doc.transaction_date),
		"versions": [
			{
				"name": v.name,
				"version": v.sp_version,
				"option": v.sp_option_label,
				"date": str(v.transaction_date),
				"total": v.rounded_total or v.grand_total,
				"status": v.sp_status or v.status,
				"agreed": bool(v.sp_is_approved),
			}
			for v in versions
		],
		"folder": folder if opens else None,
		"files": (_folder_files(folder) if opens else [])
		+ _attached(doc.get("sp_case"), [v.name for v in versions] or [doc.name], folder),
		"can_add": _can_add(doc),
		"followups": entries(doc.sp_case) if doc.get("sp_case") else [],
	}


def _closed_by(doc, row, versions) -> dict:
	"""What this user may do on the quote now, and why it was refused."""
	from smart_power.sp_sales.quotation import _can_approve
	from smart_power.sp_sales.request_file import of_case

	if not doc.get("sp_case"):
		return {}
	case = frappe.get_doc(CASE, doc.sp_case)
	of_quote = [cint(v.sp_version) for v in versions if (v.sp_root or v.name) == (row.sp_root or row.name)]
	newest = cint(row.docstatus) == 1 and cint(row.sp_version) >= max(of_quote, default=0)
	handles, admin, logs = _can_add(doc), lib.is_admin(), may_log(case)
	creates = admin or case.quote_creator == frappe.session.user
	reason = case.lost_reason and frappe.get_cached_value("SP List Value", case.lost_reason, "value_ar")
	return {
		**of_case(case),  # its request's data, and who changes them
		"can_finish": row.step in (MAKING, REVISING) and not cint(row.docstatus) and creates,
		# what the request still needs: its data or a site survey (quote_queue)
		"can_ask": creates and case.status in OPEN_STATUSES and not case.quote_sent_at,
		# the next version of a quote the customer has
		"can_version": newest and not row.closing and creates and frappe.has_permission(QUOTATION, "create"),
		"can_change": newest and handles and logs and row.closing in (None, ACCEPTED) and not row.changing,
		"can_follow": logs and not row.closing and row.done["sent"],
		"can_close": handles and not row.closing,
		# the agreed quote is marked by the admin and whoever follows it up (Eng. Mohamed, 24-12-2026):
		# its creator closes it as accepted once it is marked
		"can_accept": _can_approve(case) or bool(case.accepted_quotation),
		"can_reopen": admin and row.closing in (ACCEPTED, LOST),
		"refused": {"reason": reason or "", "note": case.lost_note or ""} if row.closing == LOST else None,
	}


def _project(doc, row) -> dict | None:
	"""The project of a won quote: its contract now, and the changes made to it while it is executed."""
	from smart_power.sp_stations.change_order import CLOSED, of_station

	if row.closing != WON or not doc.get("sp_case"):
		return None
	fields = ["name", "status", "sales_order", "agreed_amount"]
	station = frappe.db.get_value(STATION, {"case": doc.sp_case}, fields, as_dict=True)
	if not station or not frappe.has_permission(STATION, "read", doc=station.name):
		return None
	return {
		"station": station.name,
		"agreed": station.agreed_amount,
		"can_pay": can_record() and station.status != "Cancelled",
		"can_change": bool(station.sales_order)
		and station.status not in CLOSED
		and frappe.has_permission(CHANGE_ORDER, "create"),
		"changes": [
			{
				"name": o.name,
				"date": str(o.posting_date),
				"draft": not o.docstatus,
				"amount": o.delta_amount,
				"reason": o.reason,
				"lines": [{"item": i.item_name or i.item_code, "qty": i.qty} for i in o.lines],
			}
			for o in of_station(station.name)
		],
	}


def _folder(case: str | None) -> str | None:
	"""The customer's folder, when it was made already."""
	return case and frappe.db.get_value(lib.SECTION, {"case": case}, order_by="creation asc")


def _folder_files(folder: str) -> list[dict]:
	return [
		{
			"title": r["title"],
			"url": r["file"] or r["drive_link"],
			"type": _type(r["file"] or r["title"]),
			"kind": r["kind"],
			"date": r["doc_date"] or r["creation"],
			"thumb": r["thumb"],
			"agreed": r["agreed"],
		}
		for r in lib.files(folder)
	]


def _attached(case: str | None, quotes: list[str], folder: str | None) -> list[dict]:
	"""The files attached to the quote and its case that are not in the folder yet."""
	there = set(frappe.get_all(lib.FILE, {"section": folder}, pluck="content_hash")) if folder else set()
	sees = _sees(case)
	out = []
	for doctype, names in ((QUOTATION, quotes), (CASE, [case] if case else [])):
		attached = {"attached_to_doctype": doctype, "attached_to_name": ("in", names or [""]), "is_folder": 0}
		if doctype == CASE and names and not frappe.has_permission(CASE, "read", doc=case):
			continue
		for f in frappe.get_all(
			"File",
			attached,
			[
				"file_name",
				"file_url",
				"content_hash",
				"creation",
				"owner",
				"thumbnail_url",
				"attached_to_field",
			],
		):
			if f.attached_to_field == VOICE:  # it plays beside its follow-up
				continue
			if f.content_hash and f.content_hash in there:
				continue
			audience = lib.audience_of({"file": f.file_url, "title": f.file_name})
			if audience not in sees and f.owner != frappe.session.user:
				continue
			there.add(f.content_hash)
			out.append(
				{
					"title": os.path.splitext(cstr(f.file_name))[0],
					"url": f.file_url,
					"type": _type(f.file_name),
					"kind": lib.KINDS[0],
					"date": str(getdate(f.creation)),
					"thumb": f.thumbnail_url,
					"agreed": False,
				}
			)
	return out


def _sees(case: str | None) -> frozenset:
	"""The audiences of a quote's files the user sees, as in its folder."""
	if lib.is_manager():
		return lib.EVERY_AUDIENCE
	if case:
		cases = lib.case_view()[0]
		return cases.get(case, cases[None])
	# a quote with no case: whoever reads it sees its files, the sheets only with the cost
	seen = set(lib.EVERY_AUDIENCE)
	if not set(COST_ROLES) & set(frappe.get_roles()):
		seen.discard(lib.COST)
	return frozenset(seen)


def _type(name: str | None) -> str:
	return os.path.splitext(cstr(name))[1].lstrip(".").lower()


# --- the steps -----------------------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
def finish(name: str) -> str:
	"""«تم»: the quote's creator has done it. Whoever follows the customer up is told."""
	doc = frappe.get_doc(QUOTATION, name)
	doc.check_permission("read")
	case = doc.get("sp_case") and frappe.get_doc(CASE, doc.sp_case)
	if not case or not (lib.is_admin() or case.quote_creator == frappe.session.user):
		frappe.throw(_("Only the quote's creator and the admin say it is done."), frappe.PermissionError)
	if case.status in case_archive.CLOSED:
		frappe.throw(_("Case {0} is {1}.").format(case.name, _(case.status)))
	mark_ready(doc, case)
	return doc.name


def mark_ready(doc, case) -> None:
	"""The quote is made, and waits for its sending. One made outside the system is made when it is
	uploaded (Eng. Mohamed, 26-12-2026; outside_quote)."""
	from smart_power.notify import send
	from smart_power.sp_sales.followers import followers

	if doc.get("sp_ready_on"):
		return
	doc.db_set("sp_ready_on", now_datetime(), update_modified=False)
	doc.add_comment("Info", _("The quote is done."))
	send(
		READY_EVENT,
		[u for u in followers(case) if u and u != frappe.session.user],
		CASE,
		case.name,
		lambda: _("The quote of {0} is done: {1}").format(case.customer_name or case.customer, doc.name),
		from_user=frappe.session.user,
	)


@frappe.whitelist(methods=["POST"])
def ask_change(name: str, note: str) -> str:
	"""The customer wants the quote changed: a call with that result, which tells its creator. The new
	version goes round like the first: made, sent, followed up. An accepted quote is open again and no
	longer the agreed one, as long as its contract is not made."""
	from smart_power.sp_sales.followup import log_call
	from smart_power.sp_sales.quotation import refresh_status, show_agreed
	from smart_power.sp_stations.contract import contract_of

	doc = frappe.get_doc(QUOTATION, name)
	doc.check_permission("read")
	if not _can_add(doc):
		frappe.throw(_("Only whoever works on the quote asks for a change to it."), frappe.PermissionError)
	if not cstr(note).strip():
		frappe.throw(_("Write what the customer wants changed."), frappe.MandatoryError)
	case = frappe.get_doc(CASE, doc.sp_case)
	if case.status in case_archive.CLOSED:
		frappe.throw(_("Case {0} is {1}.").format(case.name, _(case.status)))
	if case.intends_to_proceed_on:
		if contract_of(case.name):
			frappe.throw(_("The contract is made already: the change is made on the contract."))
		case.db_set({"intends_to_proceed_on": None, "accepted_quotation": None})
		agreed = {"sp_case": case.name, "sp_is_approved": 1}
		for quotation in frappe.get_all(QUOTATION, agreed, pluck="name"):
			frappe.db.set_value(QUOTATION, quotation, "sp_is_approved", 0)
			refresh_status(quotation)
		show_agreed(case.name)
	result = frappe.db.get_value("SP List Value", {"list_name": RESULTS, "code": WANTS_REVISION})
	return log_call(case.name, result, note)["name"]


@frappe.whitelist(methods=["POST"])
def reopen(name: str) -> str:
	"""The admin opens a closed quote again, refused or accepted, before its deposit."""
	from frappe.model.workflow import apply_workflow

	if not lib.is_admin():
		frappe.throw(_("Only the admin opens a closed quote again."), frappe.PermissionError)
	case = frappe.get_doc(CASE, frappe.db.get_value(QUOTATION, name, "sp_case"))
	if case.status == WON:
		frappe.throw(_("Case {0} is {1}.").format(case.name, _(case.status)))
	if case.status == LOST:
		case = apply_workflow(case, "Reopen")
	case.db_set("intends_to_proceed_on", None)
	case.add_comment("Info", _("The quote was opened again."))
	return case.name


# --- files put on a quote ------------------------------------------------------------------------


def _can_add(doc) -> bool:
	from smart_power.sp_sales.quotation import can_handle

	if not doc.get("sp_case"):
		return False
	return can_handle(frappe.get_doc(CASE, doc.sp_case))


@frappe.whitelist(methods=["POST"])
def add_files(name: str, file_urls: str, doc_date: str | None = None) -> list[str]:
	"""The files the user has just uploaded, in the customer's folder: a photo, a price analysis sheet, a
	PDF. The same file is not kept twice, and another of the same name is its next version.
	`doc_date`: the files' day, today when it is not given (a customer's folder of the device, each file
	of its own day; Eng. Mohamed, 26-12-2026)."""
	doc = frappe.get_doc(QUOTATION, name)
	doc.check_permission("read")
	# whoever made the quote too: a quote uploaded on a colleague's request comes with its folder
	if not _can_add(doc) and doc.get("sp_quote_creator") != frappe.session.user:
		frappe.throw(
			_("Only the quote's creator, whoever follows it up and the admin add files to it."),
			frappe.PermissionError,
		)
	folder = case_archive.folder_of(frappe.get_doc(CASE, doc.sp_case))
	if not folder:
		frappe.throw(_("The database has no «عروض الأسعار» section."))
	return keep_files(folder, file_urls, doc_date)


def keep_files(folder: str, file_urls: str, doc_date: str | None = None) -> list[str]:
	"""The files the user has just uploaded, in the customer's folder. Whoever calls it checks who adds."""
	kept = []
	for url in json.loads(file_urls or "[]"):
		mine = {"file_url": url, "owner": frappe.session.user, "attached_to_name": ("is", "not set")}
		file_name = frappe.db.get_value("File", mine)
		if not file_name:
			frappe.throw(_("Upload the file again: it was not found."))
		kept.append(_keep(folder, frappe.get_doc("File", file_name), getdate(doc_date or None)))
	return kept


def _keep(folder: str, file_doc, doc_date) -> str:
	there = {"section": folder, "content_hash": file_doc.content_hash}
	found = file_doc.content_hash and frappe.db.get_value(lib.FILE, there)
	if found:
		frappe.delete_doc("File", file_doc.name, ignore_permissions=True)
		return found
	title, type_ = os.path.splitext(cstr(file_doc.file_name))[0], _type(file_doc.file_name)
	# a sheet and a PDF of one name are two files, not two versions of one
	same = frappe.get_all(lib.FILE, {"section": folder, "title": title, "is_latest": 1}, pluck="file")
	if same and _type(same[0]) != type_:
		title = f"{title} ({type_.upper()})"
	# the folder is closed to uploads by hand: who adds to it is decided here, by the quote
	record = {
		"doctype": lib.FILE,
		"section": folder,
		"title": title,
		"kind": lib.KINDS[0],
		"doc_date": doc_date,
		"file": file_doc.file_url,
	}
	return frappe.get_doc(record).insert(ignore_permissions=True).name
