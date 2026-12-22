# Copyright (c) 2026, Smart Power and contributors
# For license information, please see license.txt

from frappe.model.document import Document

from smart_power.sp_core import library


class SPLibraryFile(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		from smart_power.sp_core.doctype.sp_library_file_item.sp_library_file_item import SPLibraryFileItem

		audience: DF.Literal["Cost", "Sale", "Media"]
		body: DF.TextEditor | None
		brand: DF.Data | None
		content_hash: DF.Data | None
		doc_date: DF.Date | None
		drive_link: DF.Data | None
		file: DF.Attach | None
		file_size: DF.Int
		is_latest: DF.Check
		item: DF.Link | None
		items: DF.Table[SPLibraryFileItem]
		kind: DF.Literal[
			"File",
			"Catalogue",
			"Datasheet",
			"Settings File",
			"Note",
			"Template",
			"Certificate",
			"Supplier Price List",
			"Report",
		]
		local_path: DF.Data | None
		model: DF.Data | None
		notes: DF.SmallText | None
		section: DF.Link
		title: DF.Data
		uploaded_by: DF.Link | None
		version: DF.Int
	# end: auto-generated types

	def before_insert(self):
		library.before_insert(self)

	def validate(self):
		library.validate_file(self)

	def after_insert(self):
		library.after_insert(self)

	def on_trash(self):
		library.on_trash(self)
