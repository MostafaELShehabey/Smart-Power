# Copyright (c) 2026, Smart Power and contributors
# For license information, please see license.txt

from frappe.model.document import Document

from smart_power.sp_core import library


class SPLibrarySection(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		from smart_power.sp_core.doctype.sp_library_section_role.sp_library_section_role import (
			SPLibrarySectionRole,
		)
		from smart_power.sp_core.doctype.sp_library_section_user.sp_library_section_user import (
			SPLibrarySectionUser,
		)

		admin_only: DF.Check
		case: DF.Link | None
		description: DF.SmallText | None
		local_folder: DF.Data | None
		parent_section: DF.Link | None
		restricted: DF.Check
		roles: DF.Table[SPLibrarySectionRole]
		section_name: DF.Data
		sort_order: DF.Int
		users: DF.Table[SPLibrarySectionUser]
	# end: auto-generated types

	def validate(self):
		library.validate_section(self)

	def on_trash(self):
		library.section_on_trash(self)
