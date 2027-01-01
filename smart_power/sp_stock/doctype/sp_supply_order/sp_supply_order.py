# Copyright (c) 2026, Smart Power and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cstr, flt, getdate

SUPPLIED = "Supplied"
MONEY_DIGITS = 2  # sp-allow-number: piastres


class SPSupplyOrder(Document):
	"""An order to a supplier, made on the computer and uploaded. It has a number of its own in the
	supplier's year, and enters their statement once its goods are confirmed as supplied.
	The rules are in smart_power.sp_stock.supply_orders."""

	def before_insert(self):
		self.year = getdate(self.order_date).year
		# one at a time for each supplier, so that no two orders take the same number
		frappe.db.get_value("Supplier", self.supplier, "name", for_update=True)
		last = frappe.get_all(
			self.doctype,
			{"supplier": self.supplier, "year": self.year},
			pluck="number",
			order_by="number desc",
			limit=1,
		)
		self.number = (last[0] if last else 0) + 1

	def validate(self):
		before = self.get_doc_before_save()
		if before and before.status == SUPPLIED and self.status == SUPPLIED and not self.flags.sp_files:
			frappe.throw(_("The order is in the supplier's statement already: undo its confirmation first."))
		if before and (before.supplier != self.supplier or getdate(self.order_date).year != self.year):
			frappe.throw(_("The order keeps its supplier and its year: its number is one of theirs."))
		self.total = 0
		for row in self.items:
			row.item_name = cstr(row.item_name).strip()
			if not row.item_name:
				frappe.throw(_("Row {0}: write the item.").format(row.idx), frappe.MandatoryError)
			row.amount = flt(flt(row.qty) * flt(row.rate), MONEY_DIGITS)
			self.total += row.amount

	def on_trash(self):
		if self.status == SUPPLIED:
			frappe.throw(_("The order is in the supplier's statement already: undo its confirmation first."))
