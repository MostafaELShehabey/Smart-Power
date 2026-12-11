# Copyright (c) 2026, Smart Power and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class SPPanelDatasheet(Document):
	def validate(self):
		from smart_power.sp_quotes.panel_sizes import validate_datasheet

		validate_datasheet(self)

	def on_update(self):
		from smart_power.sp_quotes.panel_sizes import fill_items

		fill_items(self)
