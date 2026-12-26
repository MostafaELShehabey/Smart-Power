"""The executed projects, with their execution and their money (Eng. Mohamed, 26-12-2026)."""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import getdate, today

from smart_power.sp_sales.quotation import approve_version
from smart_power.sp_stations.contract import make_contract
from smart_power.sp_stations.report.sp_executed_projects.sp_executed_projects import execute
from smart_power.sp_stock import warehouses as wh
from smart_power.tests.test_purchase_orders import COMPANY
from smart_power.tests.test_station import receive
from smart_power.tests.utils import load_erpnext_test_data, make_quotation, make_user, sign_contract

load_erpnext_test_data()

STATION = "SP Station"


class TestExecutedProjects(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		wh.seed_warehouses(COMPANY)
		cls.admin = make_user("sp.done.admin@example.com", ("admin",))
		cls.manager = make_user("sp.done.manager@example.com", ("project_manager",))

	def setUp(self):
		self.addCleanup(frappe.set_user, "Administrator")

	def station(self, rate, paid=0, executed=True):
		quote = make_quotation(rate=rate, valid_days=3)
		quote.submit()
		approve_version(quote.name)
		made = make_contract(quote.sp_case)
		sign_contract(made["sales_order"])
		doc = frappe.get_doc(STATION, made["station"])
		if paid:
			receive(doc, paid)
		if executed:
			closed = {"status": "Technically closed", "tech_closed_on": today()}
			frappe.db.set_value(STATION, doc.name, closed)
		return doc.name

	def report(self, user=None, **filters):
		frappe.set_user(user or self.admin)
		try:
			_columns, data = execute(filters)
		finally:
			frappe.set_user("Administrator")
		return {row["station"]: row for row in data}

	def test_the_finished_ones_with_what_was_collected_and_what_remains(self):
		paid, owing, under_way = (
			self.station(20000, paid=20000),
			self.station(30000, paid=10000),
			self.station(40000, executed=False),
		)
		rows = self.report()
		self.assertNotIn(under_way, rows)
		self.assertEqual(rows[paid]["money_key"], "Paid in Full")
		got = [rows[owing][key] for key in ("agreed", "collected", "remaining")]
		self.assertEqual(got, [30000, 10000, 20000])
		self.assertIn(rows[owing]["money_key"], ("Still Owing", "Overdue"))
		self.assertIn(under_way, self.report(under_way=1))
		self.assertNotIn(owing, self.report(money="Paid in Full"))
		self.assertIn(paid, self.report(year=getdate(today()).year))
		self.assertNotIn(paid, self.report(year=getdate(today()).year - 1))

	def test_the_cost_and_the_profit_are_the_admins(self):
		name = self.station(20000)
		self.assertIn("profit", self.report()[name])
		self.assertNotIn("profit", self.report(self.manager)[name])
