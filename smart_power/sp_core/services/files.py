"""One file on more than one record."""

import frappe


def hang(url: str | None, doctype: str, name: str) -> None:
	"""The file is this record's too, without another copy on the disk: whoever reads the record
	opens it."""
	here = {"file_url": url, "attached_to_doctype": doctype, "attached_to_name": name}
	if not url or frappe.db.exists("File", here):
		return
	source = frappe.db.get_value("File", {"file_url": url}, ["file_name", "is_private"], as_dict=True)
	if source:
		frappe.get_doc({"doctype": "File", **here, **source}).insert(ignore_permissions=True)
