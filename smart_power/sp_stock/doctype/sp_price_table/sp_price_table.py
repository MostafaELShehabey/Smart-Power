# Copyright (c) 2026, Smart Power and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class SPPriceTable(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		from smart_power.sp_stock.doctype.sp_price_table_item.sp_price_table_item import SPPriceTableItem

		brand: DF.Link | None
		calc_btb: DF.Check
		calc_btc: DF.Check
		calc_p1: DF.Check
		discount_date: DF.Date | None
		discount_pct: DF.Percent
		items: DF.Table[SPPriceTableItem]
		notes: DF.SmallText | None
		pinned: DF.Check
		round_to: DF.Float
		rule_btb: DF.Float
		rule_btc: DF.Float
		rule_list: DF.Float
		rule_p1: DF.Float
		sort_order: DF.Int
		spec_columns: DF.SmallText | None
		supplier: DF.Link | None
		supplier_text: DF.Data | None
		tab: DF.Link
		title: DF.Data
	# end: auto-generated types

	def validate(self):
		from smart_power.sp_stock.price_book import validate_table

		validate_table(self)
