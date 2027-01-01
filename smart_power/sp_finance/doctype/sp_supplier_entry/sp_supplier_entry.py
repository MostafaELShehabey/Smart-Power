# Copyright (c) 2026, Smart Power and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cstr, flt, get_year_ending, get_year_start

OPENING, DEDUCTION = "Opening Balance", "Deduction"
MONEY_DIGITS = 2  # sp-allow-number: piastres


class SPSupplierEntry(Document):
	"""A line of a supplier's statement that no order and no payment makes: the year's opening balance, a
	charge, or a discount. `amount` is signed: above zero is owed to the supplier.
	The rules are in smart_power.sp_finance.supplier_file."""

	def validate(self):
		self.description = cstr(self.description).strip()
		if self.kind == OPENING:
			self.one_opening()
			self.qty, self.uom = 1, None
			self.amount = flt(self.rate, MONEY_DIGITS)
			return
		if not self.description:
			frappe.throw(_("Write what the line is for."), frappe.MandatoryError)
		self.qty = flt(self.qty) or 1
		if self.qty < 0 or flt(self.rate) <= 0:
			frappe.throw(_("The amount must be above zero."))
		amount = flt(self.qty * flt(self.rate), MONEY_DIGITS)
		self.amount = -amount if self.kind == DEDUCTION else amount

	def one_opening(self):
		year = ("between", [get_year_start(self.entry_date), get_year_ending(self.entry_date)])
		same = {
			"supplier": self.supplier,
			"kind": OPENING,
			"entry_date": year,
			"name": ("!=", self.name or ""),
		}
		if frappe.db.exists(self.doctype, same):
			frappe.throw(
				_("The supplier has an opening balance in this year already."), frappe.DuplicateEntryError
			)
