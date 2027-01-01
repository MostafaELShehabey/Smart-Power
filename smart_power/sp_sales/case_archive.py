"""The customer's file in the Smart Power Database (Eng. Mohamed, 20-12-2026): every case keeps a
folder in «عروض الأسعار», won or lost, so the quotes made on the system sit with the history of
the quotes made before it, by year and month.

The folder: عروض الأسعار / <year> / <month> / <customer> - <case>, the year and month of the
case's request. A case whose deposit is confirmed is a project: its folder moves by itself to
عروض الأسعار / مشروعات (Eng. Mohamed, 24-12-2026), and back when the win is undone. It holds:
- every PDF the customer was sent, each send of each version;
- a copy of the project's photos, stage by stage, and of the receipts of the customer's payments;
- every file attached to the case, to its quote versions and to its calls: the Excel sheets,
  the price analysis, the photos, the voice notes;
- the case file (Case File): the customer and the request, the owners and their changes, every
  version with its total, cost and margin, every send, every call and the result. Each time it
  changes it is a new version of the same file; the older ones stay.

It is filled when a version is sent and when the case is won or lost; a file already in the folder
is not copied again. The folder is closed: only the roles that see cost (the price analysis is in
it) and the database managers see it. Filling it never stops a send: a failure is logged, and a file
that cannot be copied is logged and left out, the rest and the case file still go in. The folder is
the case's: when the customer's name changes it is named again, not made again.
"""

import hashlib
import os

import frappe
from frappe import _
from frappe.utils import cstr, escape_html, flt, format_datetime, get_fullname, getdate, strip_html

from smart_power.sp_core import library as lib
from smart_power.sp_core.setup.role_catalogue import COST_ROLES

CASE, QUOTE, SEND_LOG = "SP Case", "Quotation", "SP Quote Send Log"
CALL, STATION = "SP Call Log", "SP Station"
PROJECT_STAGE, PAYMENT = "SP Project Stage", "SP Customer Payment"
ROOT_FOLDER = "solar/عروض أسعار"
WON, LOST = "Won", "Lost"
CLOSED = (WON, LOST)
PROJECTS = "مشروعات"  # the won cases' folders, first in «عروض الأسعار»
QUOTE_KIND, CASE_FILE_KIND, PLAIN_KIND = "Price Quote", "Case File", "File"
MONTHS = (
	"يناير",
	"فبراير",
	"مارس",
	"أبريل",
	"مايو",
	"يونيو",
	"يوليو",
	"أغسطس",
	"سبتمبر",
	"أكتوبر",
	"نوفمبر",
	"ديسمبر",
)
STAMP = "%d-%m-%Y الساعة %I-%M"
AM_PM = {"AM": "ص", "PM": "م"}
NAVY, ORANGE = "#1f4678", "#f2a23a"
# the margins of a page on the company's paper, as its own @page rule has them: Frappe writes its own
# margins over the rule, 15 mm on every side unless told, which cut the footer off the page
# (Eng. Mohamed, 1-1-2027)
PAPER_MARGINS = {"margin-top": "0mm", "margin-right": "0mm", "margin-bottom": "27mm", "margin-left": "0mm"}


# --- when ----------------------------------------------------------------------------------------


def queue(case: str | None) -> None:
	"""The case's folder filled after this request commits (at once in tests)."""
	if not case:
		return
	frappe.enqueue(
		"smart_power.sp_sales.case_archive.archive",
		case=case,
		enqueue_after_commit=True,
		now=bool(frappe.flags.in_test),
	)


def on_case_change(doc, method=None) -> None:
	"""A case won or lost: its folder is filled, with the result in its case file."""
	if doc.status in CLOSED and doc.has_value_changed("status"):
		queue(doc.name)


def archive(case: str) -> str | None:
	"""Fill the case's folder; returns the folder (a section), or None when there is nowhere to put
	it (a site without the «عروض الأسعار» section)."""
	try:
		return _archive(frappe.get_doc(CASE, case))
	except Exception:
		frappe.log_error(
			title=_("The customer's file was not saved in the database"),
			reference_doctype=CASE,
			reference_name=case,
		)
		return None


def _archive(case) -> str | None:
	folder = folder_of(case)
	if not folder:
		return None
	quotes = _quotes(case.name)
	for log in frappe.get_all(
		SEND_LOG, {"case": case.name}, ["quotation", "sent_at", "file"], order_by="sent_at asc"
	):
		title = "{0} {1} - {2} - {3}".format(
			_("Price Quote"), _customer(case), log.quotation, _stamp(log.sent_at)
		)
		_try_copy(case, folder, log.file, QUOTE_KIND, title, getdate(log.sent_at))
	sent = set(frappe.get_all(SEND_LOG, {"case": case.name}, pluck="file"))
	calls = frappe.get_all(CALL, {"case": case.name}, pluck="name")
	for doctype, names in ((CASE, [case.name]), (QUOTE, [q.name for q in quotes]), (CALL, calls)):
		for row in frappe.get_all(
			"File",
			{"attached_to_doctype": doctype, "attached_to_name": ("in", names or [""]), "is_folder": 0},
			["name", "file_name", "creation", "attached_to_field"],
		):
			if row.name not in sent:
				title = os.path.splitext(cstr(row.file_name))[0]
				if row.attached_to_field == "voice_note":
					title = "{0} - {1}".format(_("Voice Note"), _stamp(row.creation))
				_try_copy(case, folder, row.name, PLAIN_KIND, title, getdate(row.creation))
	_project_files(case, folder)
	_case_file(case, quotes, folder)
	return folder


def queue_project_files(case: str | None) -> None:
	"""A copy of the project's photos and receipts in the customer's folder, after this request."""
	if case:
		frappe.enqueue(
			"smart_power.sp_sales.case_archive.copy_project_files",
			case=case,
			enqueue_after_commit=True,
			now=bool(frappe.flags.in_test),
		)


def copy_project_files(case: str) -> None:
	doc = frappe.get_doc(CASE, case)
	folder = folder_of(doc)
	if folder:
		_project_files(doc, folder)


def _project_files(case, folder: str) -> None:
	"""The photos of the project's stages and the receipts of its payments (Eng. Mohamed, 28-12-2026):
	they are in «المشروعات», and a copy of them here."""
	stages = {}
	stations = frappe.get_all(STATION, {"case": case.name}, pluck="name")
	for r in frappe.get_all(PROJECT_STAGE, {"station": ("in", stations or [""])}, ["name", "stage"]):
		stages[r.name] = frappe.db.get_value("SP List Value", r.stage, "value_ar") or r.stage
	among = {"attached_to_doctype": PROJECT_STAGE, "attached_to_name": ("in", list(stages) or [""])}
	for f in frappe.get_all("File", among, ["name", "file_name", "creation", "attached_to_name"]):
		title = "{0} - {1}".format(stages[f.attached_to_name], os.path.splitext(cstr(f.file_name))[0])
		_try_copy(case, folder, f.name, PLAIN_KIND, title, getdate(f.creation))
	paid = {"case": case.name, "status": "Confirmed", "receipt_photo": ("is", "set")}
	for r in frappe.get_all(PAYMENT, paid, ["name", "work_date", "receipt_photo"]):
		file = frappe.db.get_value("File", {"file_url": r.receipt_photo})
		title = "{0} {1} - {2}".format(_(lib.RECEIPT_KIND), r.work_date.strftime("%d-%m-%Y"), r.name)
		_try_copy(case, folder, file, lib.RECEIPT_KIND, title, r.work_date)


@frappe.whitelist()
def project_folder(station: str) -> str:
	"""The project's «ملف العميل» button: its case's folder, filled first when it is still empty
	(a case won before this folder existed)."""
	frappe.get_doc(STATION, station).check_permission("read")
	case = frappe.db.get_value(STATION, station, "case")
	if not case:
		frappe.throw(_("Project {0} has no case.").format(station))
	folder = folder_of(frappe.get_doc(CASE, case))
	if not folder:
		frappe.throw(_("The database has no «عروض الأسعار» section."))
	if not frappe.db.exists(lib.FILE, {"section": folder}):
		archive(case)
	if not lib.rights().get(folder, (False, False))[0]:
		frappe.throw(_("Only the roles that see cost open the customer's file."), frappe.PermissionError)
	return folder


# --- the folder ----------------------------------------------------------------------------------


def folder_of(case) -> str | None:
	"""عروض الأسعار / year / month / customer - case, or عروض الأسعار / مشروعات / customer - case for
	a won one, made as needed; the last one closed."""
	root = frappe.db.get_value(lib.SECTION, {"local_folder": ROOT_FOLDER})
	if not root:
		return None
	name = "{0} - {1}".format(_customer(case), case.name).replace("/", "-")
	folder = _case_folder(root, case, name) or _section(_above(root, case), name, 0, restricted=True)
	# who sees it and which of its files goes by the case (library.case_view, 22-12-2026)
	if frappe.db.get_value(lib.SECTION, folder, "case") != case.name:
		frappe.db.set_value(lib.SECTION, folder, "case", case.name)
	return folder


def _above(root: str, case) -> str:
	"""The folder a case's folder is in: the projects' when it is won, else its month's."""
	if case.status == WON:
		return _section(root, PROJECTS, 0)
	opened = getdate(case.creation)
	year = _section(root, str(opened.year), opened.year)
	return _section(year, MONTHS[opened.month - 1], opened.month)


def _case_folder(root: str, case, name: str) -> str | None:
	"""The folder the case has already, by its case number: named again when the customer's name
	changed since, and moved when the case was won or its win undone, so the case keeps one folder."""
	tail = " - {0}".format(case.name).replace("/", "-")
	under = "{0}/".format(frappe.db.get_value(lib.SECTION, root, "local_folder"))  # ROOT_FOLDER
	rows = frappe.get_all(
		lib.SECTION,
		{"restricted": 1, "section_name": ("like", "%" + tail), "local_folder": ("like", under + "%")},
		["name", "section_name", "local_folder", "parent_section"],
		order_by="creation asc",
	)
	found = next((r for r in rows if r.section_name.endswith(tail)), None)
	if not found:
		return None
	projects = frappe.db.get_value(lib.SECTION, {"parent_section": root, "section_name": PROJECTS})
	above = found.parent_section
	if (case.status == WON) != (above == projects):
		above = _above(root, case)
	if found.section_name != name or above != found.parent_section:
		path = "{0}/{1}".format(frappe.db.get_value(lib.SECTION, above, "local_folder"), name)
		values = {"section_name": name, "parent_section": above, "local_folder": path}
		frappe.db.set_value(lib.SECTION, found.name, values)
		# the folders made inside it follow it
		inside = {"local_folder": ("like", f"{found.local_folder}/%")}
		for row in frappe.get_all(lib.SECTION, inside, ["name", "local_folder"]):
			moved = path + row.local_folder[len(found.local_folder) :]
			frappe.db.set_value(lib.SECTION, row.name, "local_folder", moved)
	return found.name


def _section(parent: str, name: str, order: int, restricted: bool = False) -> str:
	there = frappe.db.get_value(lib.SECTION, {"parent_section": parent, "section_name": name})
	if there:
		return there
	above = frappe.db.get_value(lib.SECTION, parent, "local_folder")
	return (
		frappe.get_doc(
			{
				"doctype": lib.SECTION,
				"section_name": name,
				"parent_section": parent,
				"sort_order": order,
				"local_folder": "/".join(p for p in (above, name) if p) if above else None,
				"restricted": int(restricted),
				"roles": [{"role": role, "can_upload": 0} for role in COST_ROLES] if restricted else [],
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


# --- the files -----------------------------------------------------------------------------------


def _try_copy(case, folder: str, file_name: str | None, kind: str, title: str, doc_date) -> str | None:
	"""A file that cannot be read or stored (deleted from the disk, refused by Frappe) is logged and
	left out: the other files and the case file still go into the folder."""
	frappe.db.savepoint("sp_case_archive_file")
	try:
		return _copy(folder, file_name, kind, title, doc_date)
	except Exception:
		frappe.db.rollback(save_point="sp_case_archive_file")
		frappe.log_error(
			title=_("A file of the case was not copied to the customer's file"),
			message="{0}: {1}\n\n{2}".format(file_name, title, frappe.get_traceback()),
			reference_doctype=CASE,
			reference_name=case.name,
		)
		return None


def _copy(folder: str, file_name: str | None, kind: str, title: str, doc_date) -> str | None:
	"""A file of the case copied into its folder, unless the folder has it already."""
	if not file_name or not frappe.db.exists("File", file_name):
		return None
	source = frappe.get_doc("File", file_name)
	content = source.get_content()
	if isinstance(content, str):
		content = content.encode()
	return _put(folder, source.file_name, content, kind, title, doc_date)


def _put(folder: str, file_name: str, content: bytes, kind: str, title: str, doc_date) -> str | None:
	digest = hashlib.md5(content, usedforsecurity=False).hexdigest()  # Frappe's own content hash
	if _has(folder, digest):
		return None
	copy = frappe.get_doc(
		{"doctype": "File", "file_name": file_name, "content": content, "is_private": 1}
	).insert(ignore_permissions=True)
	# Frappe saves a JPEG again without its EXIF, so its copy is not the bytes it was given: the
	# folder may have this photo already, under the hash of what was saved
	if copy.content_hash != digest and _has(folder, copy.content_hash):
		frappe.delete_doc("File", copy.name, ignore_permissions=True)
		return None
	return (
		frappe.get_doc(
			{
				"doctype": lib.FILE,
				"section": folder,
				"title": title,
				"kind": kind,
				"doc_date": doc_date,
				"file": copy.file_url,
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


def _has(folder: str, content_hash: str | None) -> bool:
	return bool(content_hash) and bool(
		frappe.db.exists(lib.FILE, {"section": folder, "content_hash": content_hash})
	)


# --- the case file -------------------------------------------------------------------------------


def _stamp(value) -> str:
	"""dd-mm-yyyy الساعة hh-mm ص/م, as the company names its files."""
	value = frappe.utils.get_datetime(value)
	return "{0} {1}".format(value.strftime(STAMP), AM_PM[value.strftime("%p")])


def _customer(case) -> str:
	return cstr(case.customer_name or case.customer or case.name).strip()


def _quotes(case: str) -> list:
	return frappe.get_all(
		QUOTE,
		{"sp_case": case},
		[
			"name",
			"sp_version",
			"sp_option_label",
			"transaction_date",
			"docstatus",
			"status",
			"grand_total",
			"sp_total_cost",
			"sp_margin_pct",
		],
		order_by="creation asc",
	)


def paper_pdf(html: str) -> bytes:
	"""A page on the company's paper as a PDF: the header and the footer edge to edge."""
	return _pdf(html, PAPER_MARGINS)


def _pdf(html: str, options: dict | None = None) -> bytes:
	"""The page as a PDF, by Chromium as every print of the system: wkhtmltopdf is not installed,
	and does not join Arabic letters."""
	from frappe.utils.pdf import get_chrome_pdf

	from smart_power.sp_core.setup.print_setup import PDF_GENERATOR

	return get_chrome_pdf(None, html, dict(options or {}), None, pdf_generator=PDF_GENERATOR)


def _case_file(case, quotes: list, folder: str) -> str | None:
	stamp = _stamp(frappe.utils.now_datetime())
	title = "{0} {1} - {2}".format(_("Case File"), _customer(case), case.name)
	pdf = _pdf(case_file_html(case, quotes))
	return _put(folder, f"{title} - {stamp}.pdf", pdf, CASE_FILE_KIND, title, getdate())


def _table(heads: list, rows: list) -> str:
	if not rows:
		return "<p class='none'>{0}</p>".format(_("None"))
	head = "".join(f"<th>{escape_html(h)}</th>" for h in heads)
	cells = ("".join(f"<td>{escape_html(cstr(c))}</td>" for c in r) for r in rows)
	body = "".join(f"<tr>{c}</tr>" for c in cells)
	return f"<table><tr>{head}</tr>{body}</table>"


def _who(user: str | None) -> str:
	return get_fullname(user) if user else ""


def _when(value) -> str:
	return format_datetime(value, "dd-MM-yyyy HH:mm") if value else ""


def case_file_html(case, quotes: list | None = None) -> str:
	"""The case file: everything the case knows, with the cost and margin of every version."""
	quotes = _quotes(case.name) if quotes is None else quotes
	money = frappe.utils.fmt_money
	facts = [
		(_("Customer"), _customer(case)),
		(_("Mobile"), case.mobile),
		(_("Case"), case.name),
		(_("Status"), _(case.status)),
		(_("Channel"), case.channel),
		(_("Source"), case.source),
		(_("Campaign"), case.campaign),
		(_("Systems"), ", ".join(r.system_type for r in case.get("system_types") or [])),
		(_("Location"), case.location_text),
		(_("Payment Method"), case.payment_method),
		(_("Requested By"), _who(case.requested_by)),
		(_("Quote Creator"), _who(case.quote_creator)),
		(_("Follow-up Owner"), _who(case.follow_up_owner)),
		(_("Opened On"), _when(case.creation)),
		(_("Indicative Price"), money(case.indicative_price) if case.indicative_price else ""),
	]
	facts_html = _table([_("Field"), _("Value")], [f for f in facts if cstr(f[1]).strip()])
	versions = _table(
		[_("Quote"), _("Version"), _("Date"), _("Status"), _("Total"), _("Cost"), _("Margin %")],
		[
			(
				q.name + (" ✔" if q.name == case.accepted_quotation else ""),
				"{0}{1}".format(q.sp_version or "", q.sp_option_label or ""),
				frappe.utils.formatdate(q.transaction_date, "dd-MM-yyyy"),
				_(q.status),
				money(q.grand_total),
				money(q.sp_total_cost),
				"{0}%".format(flt(q.sp_margin_pct, 1)),
			)
			for q in quotes
		],
	)
	sends = _table(
		[_("Quote"), _("Sent On"), _("Sent By"), _("Channel")],
		[
			(r.quotation, _when(r.sent_at), _who(r.sent_by), _(r.channel))
			for r in frappe.get_all(
				SEND_LOG,
				{"case": case.name},
				["quotation", "sent_at", "sent_by", "channel"],
				order_by="sent_at asc",
			)
		],
	)
	calls = _table(
		[_("Call Time"), _("Result"), _("Note"), _("Logged By"), _("Next Call")],
		[
			(_when(r.call_time), r.result, strip_html(cstr(r.note)), _who(r.logged_by), _when(r.next_call_at))
			for r in frappe.get_all(
				CALL,
				{"case": case.name},
				["call_time", "result", "note", "logged_by", "next_call_at"],
				order_by="call_time asc",
			)
		],
	)
	owners = _table(
		[_("Role"), _("From"), _("To"), _("Date"), _("Reason")],
		[
			(_(r.role_kind), _who(r.from_user), _who(r.to_user), _when(r.from_date), r.reason)
			for r in case.get("owner_history") or []
		],
	)
	station = frappe.db.get_value(STATION, {"case": case.name})
	result = [
		(_("Won On"), _when(case.won_on)),
		(_("Accepted Quote"), case.accepted_quotation),
		(_("Station"), station),
		(_("Lost On"), _when(case.lost_on)),
		(_("Lost Reason"), case.lost_reason),
		(_("Lost Note"), strip_html(cstr(case.lost_note))),
	]
	result_html = _table([_("Field"), _("Value")], [r for r in result if cstr(r[1]).strip()])
	request = strip_html(cstr(case.request_notes)).strip()
	parts = [
		(_("The Customer and the Request"), facts_html + (f"<p>{escape_html(request)}</p>" * bool(request))),
		(_("Quote Versions"), versions),
		(_("Sends to the Customer"), sends),
		(_("Calls"), calls),
		(_("Owner Changes"), owners),
		(_("Result"), result_html),
	]
	heading = escape_html("{0}: {1} - {2}".format(_("Case File"), _customer(case), case.name))
	printed = escape_html("{0}: {1}".format(_("Printed On"), _stamp(frappe.utils.now_datetime())))
	sections = "".join(f"<h2>{escape_html(h)}</h2>{body}" for h, body in parts)
	return f"""<!DOCTYPE html><html dir="rtl" lang="ar"><head><meta charset="utf-8"><style>
body {{ font-family: Calibri, sans-serif; font-weight: bold; color: #222; }}
h1 {{ color: {NAVY}; border-bottom: 3px solid {ORANGE}; padding-bottom: 4px; }}
h2 {{ color: {NAVY}; margin-top: 18px; }}
table {{ width: 100%; border-collapse: collapse; }}
th {{ background: {NAVY}; color: #fff; }}
th, td {{ border: 1px solid #999; padding: 4px 6px; text-align: right; }}
.none {{ color: #777; }}
</style></head><body><h1>{heading}</h1>
<p>{printed}</p>{sections}</body></html>"""
