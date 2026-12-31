# Copyright (c) 2026, Smart Power and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class SPStaffTaskPerson(Document):
	"""Whether the project manager follows an employee's tasks. No record: yes. A task may say
	otherwise for itself (smart_power.sp_core.staff_tasks)."""
