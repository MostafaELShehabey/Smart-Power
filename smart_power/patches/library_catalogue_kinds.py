"""قاعدة بيانات سمارت باور, the catalogues (Eng. Mohamed, 22-12-2026): a picture, a video or a sheet put
under the catalogues by the folder import is a file, not a catalogue; a PDF named a datasheet is a
datasheet. What a file is for the search and the list of items with no catalogue."""

import frappe


def execute():
	from smart_power.sp_core.catalogue_links import CATALOGUE, DATASHEET, tidy_kind
	from smart_power.sp_core.library import FILE

	documents = {"kind": ("in", [CATALOGUE, DATASHEET])}
	for row in frappe.get_all(FILE, documents, ["name", "kind", "file", "title"]):
		before = row.kind
		tidy_kind(row)
		if row.kind != before:
			frappe.db.set_value(FILE, row.name, "kind", row.kind, update_modified=False)
