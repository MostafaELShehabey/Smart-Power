"""The staff's order in a folder's permissions (Eng. Mohamed, 24-12-2026), from the seed: only where the
admin has set none."""

import frappe

from smart_power.constants import SETTINGS_DOCTYPE


def execute():
	from smart_power.sp_core.setup.seed import defaults

	if not frappe.db.get_single_value(SETTINGS_DOCTYPE, "staff_order"):
		order = defaults()["settings"]["staff_order"]["value"]
		frappe.db.set_single_value(SETTINGS_DOCTYPE, "staff_order", order)
