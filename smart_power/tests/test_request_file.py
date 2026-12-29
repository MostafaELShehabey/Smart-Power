"""The customer's request read and changed from «عروض الأسعار» (Eng. Mohamed, 28-12-2026)."""

import json

import frappe
from frappe.tests import IntegrationTestCase

from smart_power.sp_sales import quotes_register, request_file
from smart_power.tests.test_quotation_case import case_for_test_customer, quote_for
from smart_power.tests.utils import make_user

PUMP = "System Type-PUMP"
PUMP_REQUEST = {"hp": 20, "well_depth_m": 120, "water_level_m": 40}  # what a pump request must have


class TestRequestFile(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.creator = make_user("sp.rf.creator@example.com", ("quote_creator",))
		cls.owner = make_user("sp.rf.owner@example.com", ("lead_intake", "customer_followup"))
		cls.other = make_user("sp.rf.other@example.com", ("lead_intake", "customer_followup"))

	def tearDown(self):
		frappe.set_user("Administrator")

	def request(self, **kw):
		values = {"follow_up_owner": self.owner, "quote_creator": self.creator}
		values.update(system_types=[{"system_type": PUMP}], request_details=PUMP_REQUEST, **kw)
		return case_for_test_customer(**values)

	def test_a_request_has_its_file_until_its_quote_is_made(self):
		case = self.request(location_text="Minya")
		frappe.set_user(self.creator)
		data = request_file.case_file(case.name)
		self.assertNotIn("quote", data)
		self.assertTrue(data["can_act"])
		self.assertEqual(data["request"]["location"], "Minya")
		self.assertTrue(data["request"]["missing_fields"])
		frappe.set_user("Administrator")
		quote = quote_for(case)
		self.assertEqual(request_file.case_file(case.name), {"quote": quote.name})
		self.assertEqual(quotes_register.quote(quote.name)["request"]["location"], "Minya")

	def test_who_could_not_open_the_request_cannot_here(self):
		case = self.request()
		frappe.set_user(self.other)
		for method in (request_file.case_file, request_file.request_form, request_file.co_followers):
			with self.assertRaises(frappe.PermissionError):
				method(case.name)
		with self.assertRaises(frappe.PermissionError):
			request_file.save_request(case.name, "{}")

	def test_the_data_is_changed_from_the_file(self):
		case = self.request()
		form = request_file.request_form(case.name)
		self.assertEqual(form["details"]["hp"], 20)
		self.assertIn("hp", {f["fieldname"] for f in form["fields"]})
		request = {
			"details": {"hp": 30, "well_depth_m": 90, "water_level_m": 40},
			"location_text": "Assiut",
			"site_visit_needed": 1,
		}
		request_file.save_request(case.name, json.dumps(request))
		data = request_file.request_form(case.name)
		self.assertEqual((data["details"]["hp"], data["details"]["well_depth_m"]), (30, 90))
		self.assertEqual((data["location_text"], data["site_visit_needed"]), ("Assiut", 1))
		with self.assertRaises(frappe.MandatoryError):  # a pump request keeps its well depth
			request_file.save_request(case.name, json.dumps({**request, "details": {"hp": 30}}))
		frappe.db.set_value("SP Case", case.name, "status", "Lost")
		with self.assertRaises(frappe.ValidationError):  # no longer open
			request_file.save_request(case.name, json.dumps(request))

	def test_the_admin_picks_who_follows_up_with_the_owner(self):
		case = self.request()
		request_file.set_co_followers(case.name, json.dumps([self.other]))
		self.assertEqual(request_file.co_followers(case.name)["users"], [self.other])
		frappe.set_user(self.owner)
		with self.assertRaises(frappe.PermissionError):
			request_file.set_co_followers(case.name, "[]")

	def test_the_contract_is_made_from_the_file_of_an_agreed_quote(self):
		case = self.request()
		quote = quote_for(case)
		self.assertIsNone(quotes_register.quote(quote.name)["to_contract"])
		frappe.db.set_value("SP Case", case.name, "accepted_quotation", quote.name)
		self.assertEqual(quotes_register.quote(quote.name)["to_contract"], quote.name)
		frappe.set_user(self.owner)
		self.assertIsNone(quotes_register.quote(quote.name)["to_contract"])
