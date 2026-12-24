"""«سجل العروض», the quotes by year and month (Eng. Mohamed, 24-12-2026): the years, the newest first;
in a year its months, the newest first; in a month its quotes, and in a quote its files.

    register(year, search)      the years, and the months of one with their quotes; a search looks in
                                every year
    quote(name)                 a quote: its versions and its files
    add_files(name, file_urls)  files put on a quote, kept in the customer's folder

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
from frappe.utils import cint, cstr, getdate

from smart_power.sp_core import library as lib
from smart_power.sp_core.setup.role_catalogue import COST_ROLES
from smart_power.sp_sales import case_archive

QUOTATION, CASE = "Quotation", "SP Case"
CANCELLED = DocStatus.cancelled()
REQUEST, QUOTE, SENT, FOLLOW_UP = "Request", "Quote", "Sent", "Follow-up"
EVENTS = (REQUEST, QUOTE, SENT, FOLLOW_UP, case_archive.WON, case_archive.LOST)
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
]


# --- the years and the months --------------------------------------------------------------------


@frappe.whitelist()
def register(year: int | str | None = None, search: str | None = None) -> dict:
	rows = _rows(cstr(search).strip())
	years: dict = {}
	for r in rows:
		years[r.opened.year] = years.get(r.opened.year, 0) + 1
	newest = sorted(years, reverse=True)
	year = cint(year)
	if year not in years:
		year = newest[0] if newest else None
	shown = [r for r in rows if search or r.opened.year == year]
	events = _events(shown)
	months: dict = {}
	for r in shown:
		months.setdefault((r.opened.year, r.opened.month), []).append(_shown(r, events[r.name]))
	return {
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
	return sorted(one.values(), key=lambda r: r.opened, reverse=True)


def _events(rows: list) -> dict:
	"""{quote: its days in order, [{"event", "number", "date"}]} (Eng. Mohamed, 24-12-2026): the
	customer's request opened, the quote and each new version of it, each send, each follow-up call, and
	the case won or lost. On one day they are in that order."""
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
	for c in frappe.get_all(CASE, among, ["name", "creation", "won_on", "lost_on", "status"]):
		add(of_case[c.name], REQUEST, c.creation)
		add(of_case[c.name], case_archive.WON, c.status == case_archive.WON and c.won_on)
		add(of_case[c.name], case_archive.LOST, c.status == case_archive.LOST and c.lost_on)
	versions: dict = {}
	chain = {"docstatus": ("<", CANCELLED)}
	either = {"sp_root": ("in", list(roots) or [""]), "name": ("in", list(roots) or [""])}
	for v in frappe.get_all(
		QUOTATION, chain, ["name", "sp_root", "sp_version", "transaction_date"], or_filters=either
	):
		versions[v.name] = roots.get(v.sp_root) or roots[v.name]
		add([versions[v.name]], QUOTE, v.transaction_date, v.sp_version)
	sent = {"quotation": ("in", list(versions) or [""])}
	for s in frappe.get_all(case_archive.SEND_LOG, sent, ["quotation", "sent_at"]):
		add([versions[s.quotation]], SENT, s.sent_at)
	calls: dict = {}
	called = {"case": ("in", list(of_case) or [""])}
	for c in frappe.get_all(case_archive.CALL, called, ["case", "call_time"], order_by="call_time asc"):
		calls[c.case] = calls.get(c.case, 0) + 1
		add(of_case[c.case], FOLLOW_UP, c.call_time, calls[c.case])
	return {
		name: [{"event": event, "number": n, "date": str(day)} for day, _order, n, event in sorted(rows_)]
		for name, rows_ in days.items()
	}


def _shown(r, events: list) -> dict:
	return {
		"name": r.name,
		"customer": r.customer_name or r.party_name,
		"system": _system(r.sp_system_type),
		"size": r.sp_size,
		"total": r.rounded_total or r.grand_total,
		"status": r.sp_status or r.status,
		"agreed": bool(r.sp_is_approved),
		"version": r.sp_version,
		"option": r.sp_option_label,
		"opened": str(r.opened),
		"events": events,
		"creator": _name(r.sp_quote_creator),
		"owner": _name(r.sp_follow_up_owner),
	}


def _system(name: str | None) -> str:
	return cstr(name and frappe.get_cached_value("SP List Value", name, "value_ar")) or cstr(name)


def _name(user: str | None) -> str:
	return frappe.utils.get_fullname(user) if user else ""


# --- a quote -------------------------------------------------------------------------------------


@frappe.whitelist()
def quote(name: str) -> dict:
	doc = frappe.get_doc(QUOTATION, name)
	doc.check_permission("read")
	root = doc.get("sp_root") or doc.name
	versions = frappe.get_list(
		QUOTATION,
		filters={"docstatus": ("<", CANCELLED)},
		or_filters={"sp_root": root, "name": doc.name},
		fields=FIELDS,
		limit_page_length=0,
		order_by="sp_version desc, creation desc",
	)
	first = frappe.db.get_value(QUOTATION, root, "transaction_date") or doc.transaction_date
	row = next(v for v in versions if v.name == doc.name) if versions else doc
	row.opened = getdate(first)
	folder = _folder(doc.get("sp_case"))
	opens = bool(folder) and lib.rights().get(folder, (False, False))[0]
	return {
		**_shown(row, _events([row])[row.name]),
		"case": doc.get("sp_case"),
		"date": str(doc.transaction_date),
		"versions": [
			{
				"name": v.name,
				"version": v.sp_version,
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
