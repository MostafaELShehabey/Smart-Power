"""The customer's file inside the project (Eng. Mohamed, 30-12-2026): once the customer has a project, all
that is known of him is read there, and «عروض الأسعار» is not opened again for him.

    customer_file(station)          his request, the quote agreed and the ones before it, the follow-ups,
                                    and every file of his folder: the price analysis, the PDF, the photos
    add_files(station, file_urls)   files put in his folder from the project
    agreed_quote(doc)               the quote agreed with him, as he was sent it, for «المتفق عليه»

It is the same file as in «عروض الأسعار» (quotes_register), under the same rights: the sheet of the price
analysis only for whoever sees the cost of it, the money only for whoever sees the project's.
"""

from urllib.parse import urlencode

import frappe
from frappe import _

from smart_power.sp_core import library as lib
from smart_power.sp_sales import case_archive
from smart_power.sp_sales import quotes_register as register
from smart_power.sp_stations import project_board as pb

CASE, QUOTATION = "SP Case", "Quotation"
SHEET, PDF = "sp_outside_sheet", "sp_outside_pdf"
KEPT = (
	"name",
	"customer",
	"opener",
	"creator",
	"owner",
	"events",
	"versions",
	"folder",
	"files",
	"followups",
)


@frappe.whitelist()
def customer_file(station: str) -> dict:
	doc = pb._station(station)
	if not doc.case:
		return {}
	case = frappe.get_doc(CASE, doc.case)
	_fill(case.name)
	out = _of_case(case)
	if not pb._rights()["contract"]:  # who does not see the project's money does not see the quotes' here
		out["versions"] = []
		if out["request"]:
			out["request"]["indicative"] = None
	return {**out, "can_add": _can_add(out["folder"], case)}


def _fill(case: str) -> None:
	"""A folder not made yet, or empty (a case won before it was): filled after this request, and what is
	attached to the case and its quotes shows meanwhile."""
	folder = register._folder(case)
	if not folder or not frappe.db.exists(lib.FILE, {"section": folder}):
		case_archive.queue(case)


def _of_case(case) -> dict:
	from smart_power.sp_sales.followup import entries
	from smart_power.sp_sales.request_file import _quote_of, of_case

	quote = _quote_of(case)
	if quote:
		data = register.quote(quote)
		return {**{key: data.get(key) for key in KEPT}, "request": data.get("request")}
	folder = register._folder(case.name)
	opens = bool(folder) and lib.rights().get(folder, (False, False))[0]
	reads = frappe.has_permission(CASE, "read", doc=case)
	return {
		"name": None,
		"customer": case.customer_name or case.customer,
		"opener": register._name(case.requested_by),
		"creator": register._name(case.quote_creator),
		"owner": register._name(case.follow_up_owner),
		"events": [],
		"versions": [],
		"folder": folder if opens else None,
		"files": (register._folder_files(folder) if opens else [])
		+ register._attached(case.name, [], folder),
		"followups": entries(case.name) if reads else [],
		"request": of_case(case).get("request"),
	}


def _can_add(folder: str | None, case) -> bool:
	from smart_power.sp_sales.quotation import can_handle

	return lib.can_upload(folder) or can_handle(case)


@frappe.whitelist(methods=["POST"])
def add_files(station: str, file_urls: str) -> list[str]:
	doc = pb._station(station)
	if not doc.case:
		frappe.throw(_("Project {0} has no case.").format(doc.name))
	case = frappe.get_doc(CASE, doc.case)
	folder = case_archive.folder_of(case)
	if not folder:
		frappe.throw(_("The database has no «عروض الأسعار» section."))
	if not _can_add(folder, case):
		frappe.throw(_("You do not add files to this customer's file."), frappe.PermissionError)
	return register.keep_files(folder, file_urls)


# --- the agreed quote ----------------------------------------------------------------------------


def agreed_quote(doc) -> dict | None:
	"""{"name", "pdf", "sheet"}: the accepted quote as the customer was sent it, and its price analysis,
	each for who may open it. A quote made outside the system is its own PDF, with his sheet's words and
	not the names of the price list; one made here is the copy sent, or its print."""
	quote = doc.quotation_accepted
	if not quote:
		return None
	files = frappe.db.get_value(QUOTATION, quote, [SHEET, PDF], as_dict=True) or {}
	out = {"name": quote, "pdf": _url(files.get(PDF)), "sheet": _url(files.get(SHEET))}
	if not files.get(PDF):
		out["pdf"] = _sent(doc.case, quote) or _print(quote)
	return out


def _url(name: str | None) -> str | None:
	if name and frappe.db.exists(lib.FILE, name) and frappe.has_permission(lib.FILE, "read", doc=name):
		return frappe.db.get_value(lib.FILE, name, "file")
	return None


def _sent(case: str | None, quote: str) -> str | None:
	"""The copy of the quote in the customer's folder, the last one sent (case_archive)."""
	folder = register._folder(case)
	if not folder:
		return None
	copies = {"section": folder, "kind": case_archive.QUOTE_KIND, "title": ("like", f"%{quote}%")}
	return _url(frappe.db.get_value(lib.FILE, copies, order_by="creation desc"))


def _print(quote: str) -> str | None:
	from smart_power.sp_quotes.quote_send import default_print_format

	if not frappe.has_permission(QUOTATION, "read", doc=quote):
		return None
	query = urlencode({"doctype": QUOTATION, "name": quote, "format": default_print_format() or ""})
	return f"/api/method/frappe.utils.print_format.download_pdf?{query}"
