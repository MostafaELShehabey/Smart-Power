"""The pump station offer print (pump_offer): panels counted in panels, the curve drawing."""

import frappe
from frappe.tests import IntegrationTestCase

from smart_power.sp_quotes import pump_offer as po
from smart_power.tests.utils import load_erpnext_test_data

load_erpnext_test_data()


class TestPumpOffer(IntegrationTestCase):
	def test_the_panel_watt_comes_from_the_code(self):
		self.assertEqual(po._panel_watt({"item_code": "PNL-JA-635"}, {"panel_watt": 625}), 635)
		self.assertEqual(po._panel_watt({"item_code": "PNL-OTHER"}, {"panel_watt": 625}), 625)

	def test_the_panels_line_counts_panels(self):
		row = frappe._dict(item_code="PNL-JA-635", qty=47625, uom="Watt", rate=12, amount=571500)
		line = po._as_panels(row, 635)
		self.assertEqual((line.qty, line.uom, line.rate), (75, po.PANEL_UOM, 7620))
		self.assertEqual(row.qty, 47625)  # the quote's own row is left alone

	def test_a_quote_without_a_pump_is_not_a_pump_offer(self):
		self.assertIsNone(po.pump_offer(frappe._dict(), [{"sp_line_key": "panels"}], {}))

	def test_the_curve_marks_the_two_points_in_red(self):
		svg = po.curve_svg([(40, 134), (50, 108), (55, 92)], {47.5: ("design", 115)})
		self.assertIn("<svg", svg)
		self.assertIn("#e03131", svg)
