"""Each template's inverter line lists only its own inverters: pump drives, off-grid or on-grid.
The child groups are seeded, the price list's pump drives and off-grid inverters are moved to
them by brand, then each template gets a new version that picks from its group."""

import frappe

from smart_power.sp_core.setup.seed import defaults
from smart_power.sp_quotes.calc_templates import use_inverter_groups
from smart_power.sp_stock.inverter_groups import INVERTERS, split_inverters
from smart_power.sp_stock.item import seed_child_groups
from smart_power.sp_stock.item_codes import seed_group_codes


def execute():
	if not frappe.db.exists("Item Group", INVERTERS):
		return
	seed_child_groups({INVERTERS: defaults()["item_groups"]["children"][INVERTERS]})
	seed_group_codes()  # the new groups' code prefix and required specs (SP-165)
	left = split_inverters()[INVERTERS]
	if left:
		print(f"inverter_groups: {len(left)} item(s) left under {INVERTERS}: {', '.join(left[:20])}")
	use_inverter_groups()
