"""The inverters split by the station they serve, so a quote's inverter line lists only its own:
pump drives for the pump template, off-grid inverters for the off-grid one, on-grid inverters for
the on-grid one (the groups are seeded under "إنفرترات ودرايفات", sp_core/setup/defaults.json).

The price list put every pump drive and off-grid inverter straight under the parent group, so
they are moved once by brand, as the brands sell only the one kind in Smart Power's lists. A brand
not named here stays under the parent for the admin to place; an item already in a child group
is left where it is."""

import frappe

INVERTERS = "إنفرترات ودرايفات"
PUMP_DRIVES, OFFGRID, ONGRID = "درايفات طلمبات", "إنفرترات أوف جريد", "إنفرترات أون جريد"
GROUP_BY_BRAND = {
	**dict.fromkeys(
		("DELIXI", "FRECON", "HIMEL", "INVT", "SAJ", "SANCH", "SINOVA", "VACON", "VEICHI"), PUMP_DRIVES
	),
	**dict.fromkeys(("DYNESS", "FELICITY", "MAGIC", "MUST", "SAKO", "TECH SOLAR"), OFFGRID),
}


def split_inverters() -> dict[str, list[str]]:
	"""Move the parent group's own items to their child group by brand. Returns the codes moved
	to each group, and under the parent the ones left for the admin."""
	moved = {PUMP_DRIVES: [], OFFGRID: [], INVERTERS: []}
	if not all(frappe.db.exists("Item Group", g) for g in (INVERTERS, PUMP_DRIVES, OFFGRID)):
		return moved
	for item in frappe.get_all("Item", filters={"item_group": INVERTERS}, fields=["name", "brand"]):
		group = GROUP_BY_BRAND.get((item.brand or "").strip().upper())
		if not group:
			moved[INVERTERS].append(item.name)
			continue
		frappe.db.set_value("Item", item.name, "item_group", group)
		moved[group].append(item.name)
	return moved
