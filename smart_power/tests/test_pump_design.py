"""The pump design from Eng. Mohamed's rules (pump_design): depth, head, pump table, strings."""

import frappe
from frappe.tests import IntegrationTestCase

from smart_power.sp_quotes import pump_design as pd
from smart_power.sp_stock import prices
from smart_power.sp_stock.item import seed_item_groups
from smart_power.sp_stock.prices import COST
from smart_power.tests.test_prices import make_item
from smart_power.tests.utils import load_erpnext_test_data

load_erpnext_test_data()

# Shakti SP 46/14 (30 HP) as in the rules' approved example: 134 m at 40, 122 at 45, 108 at 50, 92 at 55
SP46_14 = [{"flow_m3h": f, "head_m": h} for f, h in ((0, 160), (40, 134), (45, 122), (50, 108), (55, 92))]
PANELS = [("PNL-JA-635", 635.0), ("PNL-TONGWEI-715", 715.0)]
# a 30 HP pump giving 53.8 m³/h at a 104 m head from 69 m: 4 inch pipes, 94 m of cable
WELL = {"required_flow_m3h": 53.8, "required_head_m": 104, "pump_depth": 69, "cable_allowance": 25}
FITTINGS = {
	# code: (group, P1 price); the cheapest priced one of a kind wins, an unpriced one never does
	"PIP-TSTA-4IN-16BAR": ("مواسير", 2),
	"PIP-TSTB-4IN-17BAR": ("مواسير", 1),
	"PIP-TSTB-4IN-27BAR-HEAVY": ("مواسير", 3),
	"PIP-TSTC-4IN-16BAR": ("مواسير", None),
	"PIP-GEN-IRON-4IN-5MM": ("مواسير", 4),
	"WFT-GEN-START-4X4-IRON": ("مشتملات البئر", 1),
	"WFT-GEN-START-4X4-26BAR-IRON-HV": ("مشتملات البئر", 2),
	"WFT-GEN-END-4-IRON": ("مشتملات البئر", 1),
	"WFT-GEN-ELBOW-4": ("مشتملات البئر", 1),
	pd.FLANGE: ("مشتملات البئر", 1),
	"CBL-TSTA-3X16MM": ("كابلات", 1),
	"CBL-TSTA-3X10MM": ("كابلات", 1),
	"ACC-GEN-ROPE-16MM": ("إكسسوارات", 1),
}


class TestPumpDesign(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		seed_item_groups()
		for code, (group, rate) in FITTINGS.items():
			make_item(code, item_group=group)
			if rate:
				prices.set_price(code, COST, rate, reason="test")  # below any real price, so it wins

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

	def test_the_pipe_size_follows_the_flow(self):
		# the most each pipe carries at 2.5 m/s: 2 inch 18 m³/h, 3 inch 41, 4 inch 73 … 8 inch 292
		self.assertEqual(pd.pipe_size(18), 2)
		self.assertEqual(pd.pipe_size(18.1), 3)
		self.assertEqual(pd.pipe_size(53.8), 4)
		self.assertIsNone(pd.pipe_size(300))
		self.assertIsNone(pd.pipe_size(0))

	def test_the_cable_follows_the_power_and_the_run(self):
		self.assertEqual(pd.cable_section(30, 90), 10)  # 3x10 carries 30 HP up to 90 m
		self.assertEqual(pd.cable_section(30, 94), 16)
		self.assertEqual(pd.cable_section(12, 100), 6)  # 12 HP reads the 12.5 HP row
		self.assertIsNone(pd.cable_section(30, 900))
		self.assertIsNone(pd.cable_section(200, 50))  # no single cable on the table

	def test_the_well_fittings_are_the_cheapest_priced_of_their_size(self):
		notes = []
		picks = pd.well_fittings({**WELL, "pipe_type": "بلاستيك"}, 30, notes)
		self.assertEqual(
			picks,
			{
				"column_pipes": "PIP-TSTB-4IN-17BAR",
				"well_start": "WFT-GEN-START-4X4-IRON",
				"well_end": "WFT-GEN-END-4-IRON",
				"elbow": "WFT-GEN-ELBOW-4",
				"flange": pd.FLANGE,
				"cable": "CBL-TSTA-3X16MM",
				"rope": "ACC-GEN-ROPE-16MM",
			},
		)
		self.assertIn("column_pipes", {n["line_key"] for n in notes})

	def test_steel_and_heavy_pipes(self):
		steel = pd.well_fittings({**WELL, "pipe_type": "حديد"}, 30, [])
		self.assertEqual(steel["column_pipes"], "PIP-GEN-IRON-4IN-5MM")
		# a 200 m head is 20 bar, above 17: heavy pipes and the heavy start
		heavy = pd.well_fittings({**WELL, "required_head_m": 200, "pipe_type": "بلاستيك"}, 30, [])
		self.assertEqual(heavy["column_pipes"], "PIP-TSTB-4IN-27BAR-HEAVY")
		self.assertEqual(heavy["well_start"], "WFT-GEN-START-4X4-26BAR-IRON-HV")

	def test_no_priced_item_leaves_the_line_to_the_user(self):
		notes = []
		picks = pd.well_fittings({**WELL, "required_flow_m3h": 150, "pipe_type": "بلاستيك"}, 30, notes)
		self.assertNotIn("column_pipes", picks)  # 6 inch: none priced here
		self.assertIn(("column_pipes", "warn"), {(n["line_key"], n["level"]) for n in notes})
