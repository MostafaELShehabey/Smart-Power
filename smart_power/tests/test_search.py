"""Global search (SP-41): one searchable spelling, then the permission-aware search."""

import frappe
from frappe.tests import IntegrationTestCase

from smart_power.search import global_search
from smart_power.sp_core.search_key import normalize
from smart_power.tests.utils import load_erpnext_test_data, make_customer, make_user

load_erpnext_test_data()


class TestSearchKey(IntegrationTestCase):
	def test_arabic_written_several_ways_is_one_spelling(self):
		self.assertEqual(normalize("أحمد"), normalize("احمد"))
		self.assertEqual(normalize("إسلام"), normalize("اسلام"))
		self.assertEqual(normalize("فاطمة"), normalize("فاطمه"))
		self.assertEqual(normalize("مصطفى"), normalize("مصطفي"))
		self.assertEqual(normalize("مُحَمَّد"), normalize("محمد"))  # diacritics
		self.assertEqual(normalize("محـــمد"), normalize("محمد"))  # tatweel
		self.assertEqual(normalize("  Smart   POWER "), "smart power")

	def test_a_customer_keeps_its_search_key(self):
		name = make_customer("01007770001", "أحمد عبد الرحمن")
		key = frappe.db.get_value("Customer", name, "sp_search_key")
		self.assertIn("احمد عبد الرحمن", key)
		self.assertIn("01007770001", key)

	def test_a_supplier_is_found_whatever_alef_or_spelling_is_typed(self):
		# BUG-44: «اعمار» did not find «إعمار» in a supplier field, nor did an other spelling
		from smart_power.sp_core.search_key import supplier_query

		name = "إعمار اختبار " + frappe.generate_hash(length=4)
		frappe.get_doc(
			{"doctype": "Supplier", "supplier_name": name, "sp_aliases": "Emaar Test, ايمار"}
		).insert(ignore_permissions=True)

		def found(txt):
			return [r[0] for r in supplier_query("Supplier", txt, "name", 0, 20, {})]

		self.assertIn(name, found("اعمار اختبار"))
		self.assertIn(name, found("إعمار اختبار"))
		self.assertIn(name, found("emaar test"))
		self.assertIn(name, found("ايمار"))

	def test_purchase_forms_find_a_supplier_whatever_alef_is_typed(self):
		# BUG-45: purchase and sales forms search parties with ERPNext's party query
		from smart_power.sp_core.search_key import party_query

		name = "إعمار طلب " + frappe.generate_hash(length=4)
		frappe.get_doc({"doctype": "Supplier", "supplier_name": name, "sp_aliases": "ايمار طلب"}).insert(
			ignore_permissions=True
		)

		def found(txt):
			return [r[0] for r in party_query("Supplier", txt, "name", 0, 20, {"disabled": 0})]

		self.assertIn(name, found("اعمار طلب"))
		self.assertIn(name, found("ايمار طلب"))
		self.assertIn(name, found(name))

	def test_an_item_with_a_long_name_saves_with_its_whole_key(self):
		# BUG-43: code + a 140-letter name + the Arabic name + the model went over the field's 140
		from smart_power.tests.test_prices import make_item

		code = "SP-LONG-" + frappe.generate_hash(length=6)
		name = ("Pure sine wave solar inverter 6.2kva 48V 230VAC 50HZ with inside MPPT solar charger " * 2)[
			:140
		]
		item = make_item(
			code, item_name=name, sp_name_ar="انفرتر أوف جريد 6.2 ك.و", sp_model="PV18-6248-PREM"
		)
		self.assertIn("pv18-6248-prem", frappe.db.get_value("Item", item.name, "sp_search_key"))


class TestGlobalSearch(IntegrationTestCase):
	def search_as(self, user, q):
		frappe.set_user(user)
		try:
			return {
				g["doctype"]: [r["name"] for r in g["results"]] for g in global_search(q)["groups"]
			}, global_search(q)
		finally:
			frappe.set_user("Administrator")

	def test_a_name_without_hamza_finds_the_customer_with_it(self):
		name = make_customer("01007770002", "أحمد سعيد البحيري")
		found, _ = self.search_as("Administrator", "احمد سعيد")
		self.assertIn(name, found.get("Customer", []))

	def test_an_exact_number_puts_its_kind_first(self):
		from smart_power.tests.test_quotation_case import case_for_test_customer

		case = case_for_test_customer()
		found, result = self.search_as("Administrator", case.name)
		self.assertEqual(result["groups"][0]["doctype"], "SP Case")
		self.assertEqual(found["SP Case"][0], case.name)
		self.assertEqual(result["groups"][0]["more"]["route"], ["List", "SP Case"])  # show all

	def test_a_colleagues_lead_never_appears(self):
		# كاميليا searches the mobile of مها's (not featured) lead
		maha = make_user("sp.search.maha@example.com", ("marketing_agent", "lead_intake", "quote_creator"))
		camelia = make_user(
			"sp.search.camelia@example.com", ("lead_intake", "customer_followup", "followup_all")
		)
		lead = make_customer("01007770003", "عميل تسويق خاص")
		frappe.db.set_value("Customer", lead, "sp_owner_user", maha)
		found, _ = self.search_as(camelia, "01007770003")
		self.assertNotIn(lead, found.get("Customer", []))
		found, _ = self.search_as(maha, "01007770003")
		self.assertIn(lead, found.get("Customer", []))  # her own
		frappe.db.set_value("Customer", lead, "sp_featured", 1)
		found, _ = self.search_as(camelia, "01007770003")
		self.assertIn(lead, found.get("Customer", []))  # a featured customer is everyone's

	def test_rows_the_user_may_not_read_never_appear(self):
		from smart_power.tests.test_quotation_case import case_for_test_customer

		other = make_user("sp.search.other@example.com", ("lead_intake", "customer_followup"))
		case = case_for_test_customer()  # followed up by someone else
		found, _ = self.search_as(other, case.name)
		self.assertNotIn(case.name, found.get("SP Case", []))

	def test_a_station_number_finds_the_station_first(self):
		from smart_power.sp_sales.quotation import approve_version
		from smart_power.sp_stations.contract import ensure_contract
		from smart_power.sp_stock import warehouses as wh
		from smart_power.tests.utils import make_quotation

		wh.seed_warehouses("_Test Company")
		q = make_quotation(rate=1000, valid_days=3)
		q.submit()
		approve_version(q.name)
		station = ensure_contract(q.sp_case)["station"]
		_found, result = self.search_as("Administrator", station)
		self.assertEqual(result["groups"][0]["doctype"], "SP Station")
		self.assertEqual(result["groups"][0]["results"][0]["name"], station)
