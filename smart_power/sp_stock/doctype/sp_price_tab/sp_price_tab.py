# Copyright (c) 2026, Smart Power and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class SPPriceTab(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		description: DF.SmallText | None
		order_rest_by_date: DF.Check
		sort_order: DF.Int
		tab_name: DF.Data
	# end: auto-generated types

	def validate(self):
		from smart_power.sp_stock.price_book import next_order

		if not self.sort_order:
			self.sort_order = next_order("SP Price Tab")
