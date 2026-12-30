# Copyright (c) 2026, Smart Power and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint


class SPStaffTaskRule(Document):
	"""A task the admin gives a person every day, week or month. The rules are in
	smart_power.sp_core.staff_tasks."""

	def validate(self):
		from smart_power.sp_core.staff_tasks import MONTH_DAYS, MONTHLY, WEEKLY

		self.subject = (self.subject or "").strip()
		if self.repeat_every == WEEKLY:
			if not self.weekday:
				frappe.throw(_("Choose the day of the week."), frappe.MandatoryError)
		else:
			self.weekday = None
		if self.repeat_every == MONTHLY:
			if not 1 <= cint(self.month_day) <= MONTH_DAYS:
				frappe.throw(_("The day of the month is from 1 to {0}.").format(MONTH_DAYS))
		else:
			self.month_day = 0
