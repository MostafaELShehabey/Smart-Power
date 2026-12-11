"""Smart Power Price List (لستة اسعار سمارت باور): the Drive sheet's tabs and tables on the system."""

import frappe
from frappe.tests import IntegrationTestCase

from smart_power.permissions import COST_KEYS
from smart_power.sp_stock import price_book as book
from smart_power.sp_stock import prices
from smart_power.sp_stock.prices import BTB, BTC, COST
from smart_power.tests.test_prices import make_item
from smart_power.tests.utils import load_erpnext_test_data, make_user

load_erpnext_test_data()


def make_tab(name, **kw):
	if frappe.db.exists(book.TAB, name):
		for table in frappe.get_all(book.TABLE, {"tab": name}, pluck="name"):
			frappe.delete_doc(book.TABLE, table, force=True)
		frappe.delete_doc(book.TAB, name, force=True)
	return frappe.get_doc({"doctype": book.TAB, "tab_name": name, **kw}).insert()


def make_table(tab, title, items=(), **kw):
	return frappe.get_doc(
		{
			"doctype": book.TABLE,
			"tab": tab,
			"title": title,
			"items": [{"item_code": code} for code in items],
			**kw,
		}
	).insert()


class TestPriceBook(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.aya = make_user("sp.pb.aya@example.com", ("quote_creator", "catalog_manager", "pricing_manager"))
		cls.camelia = make_user("sp.pb.camelia@example.com", ("lead_intake", "customer_followup"))

	def tearDown(self):
		frappe.set_user("Administrator")

	def titles(self, tab):
		return [t["title"] for t in book.get_tab(tab)["tables"]]

	def test_a_tab_shows_its_tables_in_the_admins_order_not_by_date(self):
		tab = make_tab("_SP PB motors").name
		make_table(tab, "FERAT", sort_order=1, discount_date="2026-01-01")
		make_table(tab, "SHAKTI", sort_order=2, discount_date="2026-12-01")
		make_table(tab, "Others")  # a new table goes to the end
		self.assertEqual(self.titles(tab), ["FERAT", "SHAKTI", "Others"])

	def test_the_batteries_rule_felicity_then_dyness_then_the_newest(self):
		"""Rules v3: Felicity, Dyness Low then High on top; the rest newest first; no date last."""
		tab = make_tab("_SP PB batteries", order_rest_by_date=1).name
		make_table(tab, "SAKO", sort_order=1)
		make_table(tab, "NPP", sort_order=2, discount_date="2026-11-04")
		make_table(tab, "Felicity", sort_order=3, pinned=1, discount_date="2026-10-25")
		make_table(tab, "Newmax", sort_order=4, discount_date="2026-11-22")
		make_table(tab, "Dyness LV", sort_order=5, pinned=1, discount_date="2026-11-15")
		make_table(tab, "MUST", sort_order=6, discount_date="2026-11-04")
		self.assertEqual(self.titles(tab), ["Felicity", "Dyness LV", "Newmax", "NPP", "MUST", "SAKO"])

	def test_moving_a_table_up_swaps_it_with_the_one_above(self):
		tab = make_tab("_SP PB cables").name
		make_table(tab, "TUREN")
		until = make_table(tab, "UNTIL").name
		frappe.set_user(self.aya)
		book.move_table(until, book.UP)
		self.assertEqual(self.titles(tab), ["UNTIL", "TUREN"])
		frappe.set_user(self.camelia)
		self.assertRaises(frappe.PermissionError, book.move_table, until, book.DOWN)

	def test_rows_bring_the_four_prices_the_table_supplier_and_the_note(self):
		tab = make_tab("_SP PB scrap").name
		code = "SP-PB-" + frappe.generate_hash(length=6)
		make_item(code)
		prices.set_price(code, COST, 4700)
		prices.set_price(code, BTB, 5200)
		prices.set_price(code, BTC, 5600)
		table = make_table(tab, "Fuses", discount_pct=15, discount_date="2026-12-02")
		table.append("items", {"item_code": code, "note": "ضمان سنة"})
		table.save()
		frappe.set_user(self.aya)
		seen = book.get_tab(tab)["tables"][0]
		row = seen["rows"][0]
		self.assertEqual((row["btc"], row["btb"], row["cost"], row["note"]), (5600, 5200, 4700, "ضمان سنة"))
		self.assertEqual(seen["discount_pct"], 15)

	def test_followup_never_receives_cost_or_the_suppliers_discount(self):
		tab = make_tab("_SP PB hidden").name
		code = "SP-PB-" + frappe.generate_hash(length=6)
		make_item(code)
		prices.set_price(code, COST, 4700)
		prices.set_price(code, BTC, 5600)
		make_table(tab, "Hidden", items=[code], discount_pct=10, supplier="_Test Supplier")
		frappe.set_user(self.camelia)
		data = book.get_tab(tab)
		self.assertFalse(data["sees_cost"])
		table = data["tables"][0]
		for key in book.TABLE_COST_FIELDS:
			self.assertNotIn(key, table)
		for key in COST_KEYS:
			self.assertNotIn(key, table["rows"][0])
		self.assertEqual(table["rows"][0]["btc"], 5600)

	def test_an_item_is_once_per_supplier_in_a_table(self):
		tab = make_tab("_SP PB twice").name
		code = make_item("SP-PB-" + frappe.generate_hash(length=6)).name
		self.assertRaises(frappe.ValidationError, make_table, tab, "Twice", items=[code, code])

	def test_the_sheets_tabs_are_seeded_once_in_its_order(self):
		if frappe.db.count(book.TAB):
			self.skipTest("the price list already has tabs on this site")
		self.assertGreater(book.seed_price_book(), 0)
		data = frappe.get_file_json(book.SEED_FILE)
		names = [t["name"] for t in data["tabs"]]
		self.assertEqual([t["name"] for t in book.get_tabs()["tabs"]], names)
		self.assertTrue(frappe.db.get_value(book.TAB, "بطاريات", "order_rest_by_date"))
		self.assertEqual(book.seed_price_book(), 0)
