"""The pump design from Eng. Mohamed's rules (pump_design): depth, head, pump table, strings."""

import frappe
from frappe.tests import IntegrationTestCase

from smart_power.sp_quotes import pump_design as pd
from smart_power.tests.utils import load_erpnext_test_data

load_erpnext_test_data()

# Shakti SP 46/14 (30 HP) as in the rules' approved example: 134 m at 40, 122 at 45, 108 at 50, 92 at 55
SP46_14 = [{"flow_m3h": f, "head_m": h} for f, h in ((0, 160), (40, 134), (45, 122), (50, 108), (55, 92))]
PANELS = [("PNL-JA-635", 635.0), ("PNL-TONGWEI-715", 715.0)]


class TestPumpDesign(IntegrationTestCase):
	def test_the_depth_rounds_to_the_pipe_length(self):
		notes = []
		self.assertEqual(pd.install_depth({"pump_depth": 76, "pipe_type": "بلاستيك"}, notes), 75)
		self.assertEqual(pd.install_depth({"pump_depth": 77, "pipe_type": "بلاستيك"}, notes), 78)
		self.assertEqual(pd.install_depth({"pump_depth": 76, "pipe_type": "حديد"}, notes), 78)
		self.assertEqual(pd.install_depth({"pump_depth": 74, "pipe_type": "حديد"}, notes), 72)
		self.assertEqual(pd.install_depth({"pump_depth": 40, "pipe_type": "بلاستيك"}, notes), 39)

	def test_no_depth_is_the_water_level_plus_25(self):
		self.assertEqual(pd.install_depth({"water_level_m": 95, "pipe_type": "بلاستيك"}, []), 120)

	def test_a_depth_or_a_water_level_is_needed(self):
		with self.assertRaises(frappe.MandatoryError):
			pd.install_depth({"pipe_type": "بلاستيك"}, [])

	def test_the_brand_follows_the_power(self):
		self.assertEqual(pd.brand_for(5.5), pd.SHAKTI)
		self.assertEqual(pd.brand_for(40), pd.SHAKTI)
		self.assertEqual(pd.brand_for(50), pd.FERAT)
		self.assertEqual(pd.brand_for(300), pd.FERAT)
		self.assertIsNone(pd.brand_for(3))
		self.assertIsNone(pd.brand_for(350))

	def test_the_flow_is_read_on_the_table_at_the_head(self):
		flow, share = pd.flow_at(SP46_14, 115)
		self.assertAlmostEqual(flow, 47.5, places=1)
		self.assertAlmostEqual(share, 0.5, places=2)

	def test_a_head_outside_the_table_has_no_flow(self):
		self.assertEqual(pd.flow_at(SP46_14, 140), (None, -1.0))  # before the first flow
		self.assertEqual(pd.flow_at(SP46_14, 80), (None, 2.0))  # past the last flow

	def test_15_a_string_first_with_each_panel(self):
		# 30 HP = 22 kW: 30.8 to 33 kW. JA 635 gives 28.6 or 38.1; Tongwei 715 gives 32.175
		option = pd.strings_for(22, PANELS)
		self.assertTrue(option.fits)
		self.assertEqual((option.item_code, option.per_string, option.strings), ("PNL-TONGWEI-715", 15, 3))

	def test_16_a_string_when_15_misses_the_range(self):
		# 75 HP = 55 kW: 77 to 82.5 kW, only 8 x 16 x 635 = 81.28 fits
		option = pd.strings_for(55, PANELS)
		self.assertTrue(option.fits)
		self.assertEqual((option.item_code, option.per_string, option.strings), ("PNL-JA-635", 16, 8))

	def test_the_nearest_when_nothing_fits(self):
		option = pd.strings_for(4, [("PNL-BIG", 715.0)])
		self.assertFalse(option.fits)
		self.assertEqual(option.strings, 1)

	def test_another_template_is_left_alone(self):
		values = {"load_w": 1000}
		self.assertEqual(pd.derive(values), (values, {}, []))
