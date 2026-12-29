"""Items added and deleted on the price list itself (Eng. Mohamed, 28-12-2026)."""

import frappe
from frappe.tests import IntegrationTestCase

from smart_power.sp_core.setup.role_catalogue import BY_KEY, PROFILES
from smart_power.sp_stock import price_book as book
from smart_power.sp_stock import price_items
from smart_power.sp_stock.prices import BTC, COST, latest_price
from smart_power.tests.test_price_book import make_tab, make_table
from smart_power.tests.test_prices import GROUP, SUPPLIER, UOM, make_item
from smart_power.tests.utils import load_erpnext_test_data, make_quotation, make_user

load_erpnext_test_data()


class TestPriceItems(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		keys = next(p.keys for p in PROFILES if p.name == "SP Projects Manager")
		cls.amira = make_user("sp.pi.amira@example.com", keys)
		cls.pricing = make_user("sp.pi.pricing@example.com", ("pricing_manager",))
		cls.camelia = make_user("sp.pi.camelia@example.com", ("followup_all",))

	def setUp(self):
		self.addCleanup(frappe.set_user, "Administrator")
		self.tab = make_tab("_SP PI tab").name
		self.table = make_table(self.tab, "Pumps", supplier=SUPPLIER).name
		# the tests of a class share the database, and a name is on the system once
		self.item_name = f"بند تجربة جديد {frappe.generate_hash(length=8)}"

	def codes(self, table=None):
		return [r.item_code for r in frappe.get_doc(book.TABLE, table or self.table).items]

	def new(self, **kw):
		values = {"item_name": self.item_name, "item_group": GROUP, "uom": UOM, "model": "PI 30/4", **kw}
		return price_items.add_item(self.table, values)

	def test_the_projects_manager_adds_and_deletes_items(self):
		self.assertIn("Item Manager", BY_KEY["catalog_manager"].erpnext_roles)
		frappe.set_user(self.amira)
		tabs = book.get_tabs()
		self.assertTrue(tabs["can_make_item"] and tabs["can_delete_item"])
		code = self.new(cost=900, btc=1000, note="تجربة")
		self.assertEqual(self.codes(), [code])
		self.assertEqual(frappe.db.get_value("Item", code, "sp_name_ar"), self.item_name)
		self.assertEqual(latest_price(code, COST, supplier=SUPPLIER).rate, 900)
		self.assertEqual(latest_price(code, BTC).rate, 1000)
		with self.assertRaises(frappe.ValidationError):
			self.new()  # the same name again
		self.assertEqual(price_items.delete_item(code), price_items.DELETED)
		self.assertFalse(
			frappe.db.exists("Item", code) or frappe.db.exists("Item Price", {"item_code": code})
		)
		self.assertEqual(self.codes(), [])

	def test_an_item_of_the_system_goes_into_a_table_once(self):
		code = make_item("_SP PI here").name
		frappe.set_user(self.pricing)
		price_items.add_item(self.table, {"item_code": code})
		self.assertEqual(self.codes(), [code])
		with self.assertRaises(frappe.ValidationError):
			price_items.add_item(self.table, {"item_code": code})

	def test_an_item_in_a_quote_is_disabled_and_comes_back_by_its_name(self):
		code = self.new()
		other = make_table(self.tab, "Others", items=[code]).name
		quote = make_quotation(save=False)
		quote.items[0].item_code = code
		quote.insert()
		frappe.set_user(self.amira)
		self.assertEqual(price_items.delete_item(code), price_items.DISABLED)
		self.assertEqual((self.codes(), self.codes(other)), ([], []))
		self.assertTrue(frappe.db.get_value("Item", code, "disabled"))
		self.assertEqual(self.new(), code)
		self.assertFalse(frappe.db.get_value("Item", code, "disabled"))

	def test_others_do_not(self):
		code = make_item("_SP PI kept").name
		for user in (self.pricing, self.camelia):
			frappe.set_user(user)
			with self.assertRaises(frappe.PermissionError):
				self.new()
			with self.assertRaises(frappe.PermissionError):
				price_items.delete_item(code)
