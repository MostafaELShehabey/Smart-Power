"""Panel sizes from the catalogues (10-12-2026): pick the panel, its size comes with it."""

import frappe
from frappe.tests import IntegrationTestCase

from smart_power.sp_quotes.panel_sizes import PANELS, panel_query, panel_size, seed_datasheets, size_for
from smart_power.sp_stock.item import seed_item_groups

BRAND = "SP-T-PANEL-BRAND"


def brand():
	if not frappe.db.exists("Brand", BRAND):
		frappe.get_doc({"doctype": "Brand", "brand": BRAND}).insert()
	return BRAND


def datasheet(watt_from, watt_to, length, width):
	return frappe.get_doc(
		{
			"doctype": "SP Panel Datasheet",
			"brand": brand(),
			"series": f"T{watt_from}",
			"watt_from": watt_from,
			"watt_to": watt_to,
			"length_m": length,
			"width_m": width,
		}
	).insert()


def panel(code, watt, group=PANELS, **kw):
	if frappe.db.exists("Item", code):
		frappe.delete_doc("Item", code, force=True)
	return frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": code,
			"item_name": code,
			"item_group": group,
			"stock_uom": "_Test UOM",
			"brand": brand(),
			"sp_watt": watt,
			**kw,
		}
	).insert()


class TestPanelSizes(IntegrationTestCase):
	def setUp(self):
		seed_item_groups()
		frappe.db.delete("SP Panel Datasheet", {"brand": brand()})

	def test_a_new_panel_takes_its_catalogues_size(self):
		datasheet(630, 655, 2.382, 1.134)
		item = panel("PNL-T-SIZE-635", 635)
		self.assertEqual((item.sp_panel_length_m, item.sp_panel_width_m), (2.382, 1.134))
		self.assertIsNone(size_for(brand(), 700))  # no catalogue covers 700 W

	def test_a_typed_size_is_kept(self):
		datasheet(630, 655, 2.382, 1.134)
		item = panel("PNL-T-SIZE-640", 640, sp_panel_length_m=2.4, sp_panel_width_m=1.1)
		self.assertEqual((item.sp_panel_length_m, item.sp_panel_width_m), (2.4, 1.1))

	def test_a_new_catalogue_fills_the_panels_without_a_size(self):
		panel("PNL-T-SIZE-720", 720)
		datasheet(700, 725, 2.384, 1.303)
		self.assertEqual(panel_size("PNL-T-SIZE-720"), {"watt": 720, "length_m": 2.384, "width_m": 1.303})

	def test_the_watts_run_upwards(self):
		with self.assertRaises(frappe.ValidationError):
			datasheet(655, 630, 2.382, 1.134)

	def test_the_picker_shows_panels_only(self):
		panel("PNL-T-PICK-635", 635)
		panel("INV-T-PICK", 0, group="إنفرترات ودرايفات")
		names = [r[0] for r in panel_query("Item", "T-PICK", "name", 0, 20, {})]
		self.assertIn("PNL-T-PICK-635", names)
		self.assertNotIn("INV-T-PICK", names)

	def test_the_folders_catalogues_are_seeded_once(self):
		seed_datasheets()
		self.assertEqual(seed_datasheets(), [])
		ja = frappe.db.get_value("Brand", {"name": ("like", "ja")}, "name")
		self.assertEqual(
			{k: v for k, v in size_for(ja, 635).items() if k != "datasheet"},
			{"length_m": 2.382, "width_m": 1.134},
		)
