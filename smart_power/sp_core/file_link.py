"""A link to one file, for a WhatsApp message (Eng. Mohamed, 26-12-2026): a site cannot put a file in
a WhatsApp chat on a computer, so the message carries a link that opens the file without signing in.

    make(file_url | file_name, content)   the link of a file the user may open, or of a PDF just made
    open_file(f, until, key)              what the link opens, for whoever has it
    remove_copies()                       daily: the PDFs kept only for their links, once these closed

The link names the file and its last day, signed with the site's key: neither can be changed, and
nothing else opens by it. It closes by itself after DAYS days, and as soon as the file is deleted."""

import base64
import binascii
import hashlib
import hmac
import os
from urllib.parse import quote, urlencode

import frappe
from frappe import _
from frappe.utils import add_days, cstr, escape_html, formatdate, getdate, now_datetime, today

DAYS = 7  # sp-allow-number: how long a sent link opens (Eng. Mohamed, 26-12-2026)
COPY = "sp_file_link"  # File.attached_to_field of a PDF kept only for its link
METHOD = "/api/method/smart_power.sp_core.file_link.open_file"
PRIVATE = "/private/"
PDF = b"%PDF"
# shown in the browser; any other type is downloaded, so none runs as a page of this site
SHOWN = (".pdf", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".mp4")
GONE = 410  # sp-allow-number: HTTP status Gone


@frappe.whitelist(methods=["POST"])
def make(file_url: str | None = None, file_name: str | None = None, content: str | None = None) -> dict:
	"""The link's address on the site, and its last day. file_url: a file the user may open;
	file_name and content (base64): a PDF the system has just made for the user, not kept anywhere."""
	from frappe.core.doctype.file.utils import find_file_by_url

	if file_url:
		file_doc = find_file_by_url(file_url)
		if not file_doc:
			frappe.throw(_("You may not open this file."), frappe.PermissionError)
	else:
		file_doc = _copy(file_name, content)
	until = add_days(today(), DAYS)
	if file_doc.attached_to_doctype and file_doc.attached_to_name:
		said = _("A link to the file {0} was made to send it; it opens until {1}.")
		frappe.get_doc(file_doc.attached_to_doctype, file_doc.attached_to_name).add_comment(
			"Info", said.format(escape_html(file_doc.file_name), formatdate(until))
		)
	args = {"f": file_doc.name, "until": until, "key": _key(file_doc.name, until)}
	return {"path": f"{METHOD}?{urlencode(args)}", "until": until}


def _copy(file_name: str | None, content: str | None):
	try:
		pdf = base64.b64decode(content or "", validate=True)
	except binascii.Error:
		pdf = b""
	if not pdf.startswith(PDF):
		frappe.throw(_("Only a PDF is sent this way."))
	name = os.path.splitext(cstr(file_name).strip() or "file")[0]
	return frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"{name}.pdf",
			"content": pdf,
			"is_private": 1,
			"attached_to_field": COPY,
		}
	).insert(ignore_permissions=True)


def _key(name: str, until: str) -> str:
	from frappe.utils.verified_command import get_secret

	message = f"{COPY}:{name}:{until}"
	digest = hmac.new(get_secret().encode(), message.encode(), hashlib.sha256).digest()
	return base64.urlsafe_b64encode(digest).decode().rstrip("=")


# Guest: whoever was sent the link opens its one file; the signature is the permission.
@frappe.whitelist(allow_guest=True, methods=["GET"])  # nosemgrep
def open_file(f: str = "", until: str = "", key: str = ""):
	"""The link's file, until its last day; a short page when the link closed or is not right."""
	from frappe.utils.response import send_private_file

	right = hmac.compare_digest(cstr(key).encode(), _key(cstr(f), cstr(until)).encode())
	if not right or getdate(until) < getdate(today()):
		return _closed()
	file = frappe.db.get_value("File", f, ["file_url", "file_name"], as_dict=True)
	if not file or not file.file_url:
		return _closed()
	if not file.file_url.startswith(PRIVATE):  # a public file, or one kept on another site
		frappe.local.response["type"] = "redirect"
		frappe.local.response["location"] = file.file_url
		return None
	if not frappe.get_doc("File", f).exists_on_disk():
		return _closed()
	response = send_private_file(file.file_url.split("/private", 1)[1])
	shown = os.path.splitext(file.file_url)[1].lower() in SHOWN
	response.headers["Content-Disposition"] = "{0}; filename*=UTF-8''{1}".format(
		"inline" if shown else "attachment", quote(file.file_name)
	)
	response.headers["X-Content-Type-Options"] = "nosniff"
	response.headers["X-Robots-Tag"] = "noindex"
	response.headers["Cache-Control"] = "private, no-store"
	return response


def _closed() -> None:
	frappe.respond_as_web_page(
		_("The link is closed"),
		_("Ask whoever sent it to you for a new one."),
		http_status_code=GONE,
		indicator_color="orange",
		primary_action=None,
	)


def remove_copies() -> None:
	"""The PDFs kept only for their links, a day after the links closed."""
	old = {"attached_to_field": COPY, "attached_to_doctype": ("is", "not set")}
	before = add_days(now_datetime(), -DAYS - 1)
	for name in frappe.get_all("File", {**old, "creation": ("<", before)}, pluck="name"):
		frappe.delete_doc("File", name, ignore_permissions=True)
