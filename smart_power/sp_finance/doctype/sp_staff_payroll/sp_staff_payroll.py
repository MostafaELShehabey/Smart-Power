# Copyright (c) 2026, Smart Power and contributors
# For license information, please see license.txt

"""The staff's monthly payroll (Eng. Mohamed, 20-12-2026); the rules are in
smart_power.sp_finance.staff_payroll."""

from smart_power.sp_core.dated import SPDatedDocument


class SPStaffPayroll(SPDatedDocument):  # paid on vs entry time (SP-44)
	def validate(self):
		from smart_power.sp_finance import staff_payroll

		staff_payroll.validate(self)

	def on_submit(self):
		from smart_power.sp_finance import staff_payroll

		staff_payroll.on_submit(self)

	def on_cancel(self):
		from smart_power.sp_finance import staff_payroll

		staff_payroll.on_cancel(self)
