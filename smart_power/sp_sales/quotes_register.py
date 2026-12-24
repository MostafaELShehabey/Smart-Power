"""«سجل العروض», the quotes by year and month (Eng. Mohamed, 24-12-2026): the open ones first, of every
year; in a year its months with every quote, open and closed together by their day, the newest first; a quote opens on the
customer's file: the price analysis, the quotes, the photos and whatever was uploaded.

    register(year, search)      the open quotes, or a year's; a search looks in every year
    quote(name)                 a quote: its steps, the customer's quotes and files
    finish(name)                its creator says it is done: whoever follows it up is told
    reopen(name)                the admin opens a closed one again
    add_files(name, file_urls)  files put on a quote, kept in the customer's folder

A quote goes through steps: made, sent, followed up, closed. It is closed by whoever follows it up or by
its creator: refused, with the reason (followup.mark_lost), or accepted (board.intends_to_proceed), and
then the confirmed deposit takes it to the projects. A closed quote leaves the open ones and stays in
its month, and whoever could open it and its files still does, each by their own rights: closing ends
the work with the customer, not the reading.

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
from smart_power.sp_sales import case_archive
from smart_power.sp_sales.late import positions

QUOTATION, CASE = "Quotation", "SP Case"
CANCELLED = DocStatus.cancelled()
REQUEST, QUOTE, READY, SENT, FOLLOW_UP = "Request", "Quote", "Ready", "Sent", "Follow-up"
ACCEPTED, WON, LOST = "Accepted", case_archive.WON, case_archive.LOST
EVENTS = (REQUEST, QUOTE, READY, SENT, FOLLOW_UP, ACCEPTED, WON, LOST)
MAKING, TO_SEND, TO_FOLLOW, FOLLOWED = "Making", "To Send", "To Follow", "Followed"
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
	"status",
	"sp_is_approved",
	"sp_quote_creator",
	"sp_follow_up_owner",
	"docstatus",
	"sp_ready_on",
]


# --- the years and the months --------------------------------------------------------------------


@frappe.whitelist()
def register(year: int | str | None = None, search: str | None = None) -> dict:
	rows = _rows(cstr(search).strip())
	years: dict = {}
	for r in rows:
		years[r.opened.year] = years.get(r.opened.year, 0) + 1
	newest = sorted(years, reverse=True)
	still_open = [r for r in rows if not r.closing]
	year = cint(year) if cint(year) in years else None
	shown = rows if search else [r for r in rows if r.opened.year == year] if year else still_open
	_progress(shown)
	months: dict = {}
	for r in shown:  # open and closed together, by their day, the newest first
		months.setdefault((r.opened.year, r.opened.month), []).append(_shown(r))
	return {
		"open": len(still_open),
		"years": [{"year": y, "count": years[y]} for y in newest],
		"year": year,
		"months": [
			{"year": y, "month": m, "quotes": months[(y, m)]} for y, m in sorted(months, reverse=True)
		],
	}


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
	"""r.events: the quote's days in order, [{"event", "number", "date"}] (Eng. Mohamed, 24-12-2026): the
	customer's request opened, the quote and each new version of it, its creator's «done», each send,
	each follow-up call, and how it was closed. On one day they are in that order.
	r.step: where the last version is now; r.done: the steps it passed."""
	roots = {r.sp_root or r.name: r.name for r in rows}
	of_case: dict = {}
	for r in rows:
		if r.sp_case:
			of_case.setdefault(r.sp_case, []).append(r.name)
	days: dict = {r.name: [] for r in rows}

	def add(quotes, event, when, number=None):
		if when:
			for name in quotes:
				days[name].append((getdate(when), EVENTS.index(event), number or 0, event))

	among = {"name": ("in", list(of_case) or [""])}
	fields = ["name", "creation", "won_on", "lost_on", "status", "intends_to_proceed_on"]
	for c in frappe.get_all(CASE, among, fields):
		add(of_case[c.name], REQUEST, c.creation)
		add(of_case[c.name], ACCEPTED, c.intends_to_proceed_on)
		add(of_case[c.name], WON, c.status == WON and c.won_on)
		add(of_case[c.name], LOST, c.status == LOST and c.lost_on)
	versions: dict = {}
	chain = {"docstatus": ("<", CANCELLED)}
	either = {"sp_root": ("in", list(roots) or [""]), "name": ("in", list(roots) or [""])}
	fields = ["name", "sp_root", "sp_version", "transaction_date", "sp_ready_on"]
	for v in frappe.get_all(QUOTATION, chain, fields, or_filters=either):
		versions[v.name] = roots.get(v.sp_root) or roots[v.name]
		add([versions[v.name]], QUOTE, v.transaction_date, v.sp_version)
		add([versions[v.name]], READY, v.sp_ready_on)
	sent_at: dict = {}
	sent = {"quotation": ("in", list(versions) or [""])}
	logs = frappe.get_all(case_archive.SEND_LOG, sent, ["quotation", "sent_at"], order_by="sent_at asc")
	for s in logs:
		add([versions[s.quotation]], SENT, s.sent_at)
		sent_at.setdefault(s.quotation, s.sent_at)
	calls: dict = {}
	called = {"case": ("in", list(of_case) or [""])}
	for c in frappe.get_all(case_archive.CALL, called, ["case", "call_time"], order_by="call_time asc"):
		calls.setdefault(c.case, []).append(c.call_time)
		add(of_case[c.case], FOLLOW_UP, c.call_time, len(calls[c.case]))
	at = positions(list(of_case))
	for r in rows:
		r.events = [
			{"event": event, "number": n, "date": str(day)} for day, _order, n, event in sorted(days[r.name])
		]
		# a submitted version with no send in the log was given to the customer outside the system
		since = sent_at.get(r.name) or (cint(r.docstatus) == 1 and r.transaction_date)
		followed = bool(since) and any(
			get_datetime(c) >= get_datetime(since) for c in calls.get(r.sp_case, [])
		)
		r.now = at.get(r.sp_case)  # the step it waits at, on whom, and whether it is late
		r.done = {
			"made": bool(r.sp_ready_on or since),
			"sent": bool(since),
			"followed": followed,
			"closed": bool(r.closing),
		}
		if r.closing:
			r.step = r.closing
		elif since:
			r.step = FOLLOWED if followed else TO_FOLLOW
		else:
			r.step = TO_SEND if r.sp_ready_on else MAKING


def _shown(r) -> dict:
	return {
		"name": r.name,
		"customer": r.customer_name or r.party_name,
		"system": _system(r.sp_system_type),
		"size": r.sp_size,
		"total": r.rounded_total or r.grand_total,
		"status": r.sp_status or r.status,
		"agreed": bool(r.sp_is_approved),
		"opened": str(r.opened),
		"events": r.events,
		"step": r.step,
		"now": r.now,
		"done": r.done,
		"closing": r.closing,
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
		**_closed_by(doc, row),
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
	}


def _closed_by(doc, row) -> dict:
	"""What this user may do on the quote now, and why it was refused."""
	from smart_power.sp_sales.quotation import _can_approve

	if not doc.get("sp_case"):
		return {}
	case = frappe.get_doc(CASE, doc.sp_case)
	handles, admin = _can_add(doc), lib.is_admin()
	reason = case.lost_reason and frappe.get_cached_value("SP List Value", case.lost_reason, "value_ar")
	return {
		"can_finish": row.step == MAKING and (admin or case.quote_creator == frappe.session.user),
		"can_follow": handles and not row.closing and row.done["sent"],
		"can_close": handles and not row.closing,
		# the agreed quote is marked by the admin and whoever follows it up (Eng. Mohamed, 24-12-2026):
		# its creator closes it as accepted once it is marked
		"can_accept": _can_approve(case) or bool(case.accepted_quotation),
		"can_reopen": admin and row.closing in (ACCEPTED, LOST),
		"refused": {"reason": reason or "", "note": case.lost_note or ""} if row.closing == LOST else None,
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
			"File", attached, ["file_name", "file_url", "content_hash", "creation", "owner", "thumbnail_url"]
		):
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
	from smart_power.notify import send
	from smart_power.sp_sales.followers import followers

	doc = frappe.get_doc(QUOTATION, name)
	doc.check_permission("read")
	case = doc.get("sp_case") and frappe.get_doc(CASE, doc.sp_case)
	if not case or not (lib.is_admin() or case.quote_creator == frappe.session.user):
		frappe.throw(_("Only the quote's creator and the admin say it is done."), frappe.PermissionError)
	if case.status in case_archive.CLOSED:
		frappe.throw(_("Case {0} is {1}.").format(case.name, _(case.status)))
	if doc.get("sp_ready_on"):
		return doc.name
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
	return doc.name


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
def add_files(name: str, file_urls: str) -> list[str]:
	"""The files the user has just uploaded, in the customer's folder: a photo, a price analysis sheet, a
	PDF. The same file is not kept twice, and another of the same name is its next version."""
	doc = frappe.get_doc(QUOTATION, name)
	doc.check_permission("read")
	if not _can_add(doc):
		frappe.throw(
			_("Only the quote's creator, whoever follows it up and the admin add files to it."),
			frappe.PermissionError,
		)
	folder = case_archive.folder_of(frappe.get_doc(CASE, doc.sp_case))
	if not folder:
		frappe.throw(_("The database has no «عروض الأسعار» section."))
	kept = []
	for url in json.loads(file_urls or "[]"):
		mine = {"file_url": url, "owner": frappe.session.user, "attached_to_name": ("is", "not set")}
		file_name = frappe.db.get_value("File", mine)
		if not file_name:
			frappe.throw(_("Upload the file again: it was not found."))
		kept.append(_keep(folder, frappe.get_doc("File", file_name)))
	return kept


def _keep(folder: str, file_doc) -> str:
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
		"doc_date": getdate(),
		"file": file_doc.file_url,
	}
	return frappe.get_doc(record).insert(ignore_permissions=True).name
