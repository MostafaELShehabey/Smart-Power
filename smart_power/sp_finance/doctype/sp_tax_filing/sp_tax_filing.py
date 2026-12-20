# Copyright (c) 2026, Smart Power and contributors
# For license information, please see license.txt

"""A tax or insurance filing to follow (Eng. Mohamed, 20-12-2026): which tax, for which period, its
last day, and whether it was filed and paid, with the filing and the receipt attached. The rules
are in smart_power.sp_finance.tax_filing."""

from frappe.model.document import Document


class SPTaxFiling(Document):
	def validate(self):
		from smart_power.sp_finance import tax_filing

		tax_filing.validate(self)
