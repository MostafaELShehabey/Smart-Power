"""The late flag's two new limits, the contract's and the deposit's (Eng. Mohamed, 24-12-2026), from
the seed: only where the admin has set none."""

import frappe

from smart_power.constants import SETTINGS_DOCTYPE


def execute():
	from smart_power.sp_core.setup.seed import defaults

	for field in ("contract_due_days", "deposit_due_days"):
		if not frappe.db.get_single_value(SETTINGS_DOCTYPE, field):
			value = defaults()["settings"][field]["value"]
			frappe.db.set_single_value(SETTINGS_DOCTYPE, field, value)
