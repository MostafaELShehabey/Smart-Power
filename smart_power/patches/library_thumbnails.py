"""قاعدة بيانات سمارت باور: the small copy of every picture already in it, shown beside its title
(Eng. Mohamed, 21-12-2026). A picture uploaded from now on gets its own when it is added."""

import frappe

from smart_power.sp_core.library import FILE, is_image, make_thumbnail


def execute():
	for url in set(frappe.get_all(FILE, {"file": ("is", "set")}, pluck="file")):
		if not is_image(url):
			continue
		name = frappe.db.get_value("File", {"file_url": url, "attached_to_doctype": FILE}, "name")
		if name:
			make_thumbnail(frappe.get_doc("File", name))
