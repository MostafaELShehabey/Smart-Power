"""Who sees which projects and what of each (Eng. Mohamed, 30-12-2026), in the admin's table of the station
tabs: the new columns for the roles it has, and a row for a role it does not have yet."""

import frappe


def execute():
	from smart_power.sp_core.setup.seed import defaults
	from smart_power.sp_stations.project_rights import seed_row
	from smart_power.sp_stations.station_tabs import ACCESS_TABLE, SETTINGS

	seed = defaults()["station_tab_access"]
	settings = frappe.get_single(SETTINGS)
	there = {row.role: row for row in settings.get(ACCESS_TABLE) or []}
	for role in dict.fromkeys((*there, *seed["roles"])):
		if role in there:
			there[role].update(seed_row(role))
		elif role in (*seed["projects_screen"]["all"], *seed["projects_screen"]["own"]) and frappe.db.exists(
			"Role", role
		):
			settings.append(ACCESS_TABLE, {"role": role, **seed_row(role)})
	settings.flags.ignore_permissions = True
	settings.save()
