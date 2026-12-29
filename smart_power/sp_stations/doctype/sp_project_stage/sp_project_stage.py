# Copyright (c) 2026, Smart Power and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class SPProjectStage(Document):
	"""A stage of a project's work, with its photos attached (smart_power.sp_stations.project_board)."""

	def validate(self):
		same = {"station": self.station, "stage": self.stage, "name": ("!=", self.name)}
		if frappe.db.exists("SP Project Stage", same):
			frappe.throw(_("The project has this stage already."), frappe.DuplicateEntryError)
