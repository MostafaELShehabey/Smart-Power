# Copyright (c) 2026, Smart Power and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, today


class SPProjectCost(Document):
	"""What a line of a project's estimate really cost, or a cost that was not in it (no line key).
	The rules are in smart_power.sp_stations.project_board."""

	def validate(self):
		self.item_name = (self.item_name or "").strip()
		if not self.line_key and not self.item_name:
			frappe.throw(_("Write what the added cost is for."), frappe.MandatoryError)
		if flt(self.supplier_paid) < 0:
			frappe.throw(_("What was paid cannot be below zero."))
		if flt(self.actual_amount) and not self.done_on:
			self.done_on = today()
		if flt(self.supplier_paid) and not self.paid_on:
			self.paid_on = today()
