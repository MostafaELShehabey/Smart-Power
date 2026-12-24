"""Removing the trial customers (devtools.trial_customers): only those, only when confirmed."""

from itertools import count
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, now_datetime

from smart_power.devtools import trial_customers as trial
from smart_power.sp_sales.quotation import approve_version
from smart_power.tests.test_case import make_case
from smart_power.tests.utils import load_erpnext_test_data, make_customer, make_quotation

load_erpnext_test_data()

NUMBERS = count(1)


class TestTrialCustomers(IntegrationTestCase):
	def setUp(self):
		# its own customer in each test: the class keeps the records of the tests before, and another
		# case of the customer rightly stops the command
		mobile = f"010099908{next(NUMBERS):02d}"
		self.customer = make_customer(mobile, "عميل المسح")
		self.case = make_case(customer=self.customer)
		self.quote = make_quotation(save=False, case=self.case.name)
		self.quote.party_name = self.customer
		self.quote.insert()
		self.quote.submit()
		for patcher in (
			patch.object(trial, "CASES", (self.case.name,)),
			patch.object(trial, "CUTOFF", str(add_days(now_datetime(), 1))),
			patch.object(trial, "backup"),
		):
			patcher.start()
			self.addCleanup(patcher.stop)

	def test_the_list_deletes_nothing(self):
		result = trial.run()
		self.assertFalse(result["deleted"])
		self.assertEqual(result["found"]["Quotation"], {self.quote.name})
		self.assertEqual(result["found"]["Customer"], {self.customer})
		self.assertTrue(frappe.db.exists("Quotation", self.quote.name))

	def test_the_wrong_words_delete_nothing(self):
		with self.assertRaises(frappe.ValidationError):
			trial.run(confirm="DELETE 1")
		self.assertTrue(frappe.db.exists("SP Case", self.case.name))

	def test_confirmed_the_customer_goes_with_a_sent_quote(self):
		other = make_case(customer=make_customer("01009990772", "عميل يفضل"))
		approve_version(self.quote.name)
		result = trial.run(confirm=trial.run()["confirm"])
		self.assertTrue(result["deleted"])
		trial.backup.assert_called_once()
		for doctype, name in (
			("Quotation", self.quote.name),
			("SP Case", self.case.name),
			("Customer", self.customer),
		):
			self.assertFalse(frappe.db.exists(doctype, name), doctype)
		self.assertFalse(frappe.db.exists("Quotation Item", {"parent": self.quote.name}))
		self.assertTrue(frappe.db.exists("SP Case", other.name))
		self.assertTrue(frappe.db.exists("Customer", other.customer))

	def test_a_later_case_stops_it(self):
		with patch.object(trial, "CUTOFF", "2026-01-01 00:00:00"):
			result = trial.run()
		self.assertTrue(result["problems"])
		self.assertEqual(result["found"], {})

	def test_a_real_case_of_the_same_customer_stops_it(self):
		words = trial.run()["confirm"]
		real = make_case(customer=self.customer)
		self.assertTrue(any(real.name in p for p in trial.run()["problems"]))
		with self.assertRaises(frappe.ValidationError):
			trial.run(confirm=words)
		self.assertTrue(frappe.db.exists("Customer", self.customer))
		self.assertTrue(frappe.db.exists("SP Case", real.name))
