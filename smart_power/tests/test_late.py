"""The red flag: where a customer stands, who it waits on, and the day it was due (Eng. Mohamed,
24-12-2026)."""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_to_date, now_datetime, today

from smart_power.sp_sales import late, quotes_register
from smart_power.tests.test_quotation_case import case_for_test_customer, quote_for
from smart_power.tests.utils import make_user, set_setting

STATION_FIELDS = {"doctype": "SP Station", "status": "Installing", "docstatus": 0}


class TestLate(IntegrationTestCase):
	def setUp(self):
		set_setting(
			quote_due_hours=24,
			followup_delay_days=1,
			case_inactivity_days=5,
			contract_due_days=2,
			deposit_due_days=3,
		)
		self.creator = make_user("sp.late.creator@example.com", ("quote_creator",))
		self.owner = make_user("sp.late.owner@example.com", ("lead_intake", "customer_followup"))

	def tearDown(self):
		frappe.set_user("Administrator")

	def case(self, **values):
		case = case_for_test_customer(follow_up_owner=self.owner, quote_creator=self.creator)
		if values:
			frappe.db.set_value("SP Case", case.name, values, update_modified=False)
		return case.name

	def at(self, case) -> tuple:
		found = late.positions([case])[case]
		return found["stage"], found["who"], found["late"]

	def name(self, user) -> str:
		return frappe.utils.get_fullname(user)

	def test_the_quote_is_late_on_its_creator_then_on_whoever_sends_it(self):
		fresh = self.case(status="Draft", quote_due_at=add_to_date(now_datetime(), hours=1))
		self.assertEqual(self.at(fresh), ("Quote", self.name(self.creator), False))
		old = self.case(status="Draft", quote_due_at=add_to_date(now_datetime(), hours=-1))
		self.assertEqual(self.at(old), ("Quote", self.name(self.creator), True))
		quote = quote_for(frappe.get_doc("SP Case", old))
		frappe.db.set_value("Quotation", quote.name, {"sp_ready_on": now_datetime(), "sp_is_latest": 1})
		self.assertEqual(self.at(old), ("Send", self.name(self.owner), True))

	def test_a_call_is_late_from_the_day_after_it_was_due(self):
		case = self.case(status="Follow-up", quote_sent_at=add_days(now_datetime(), -9))
		task = {
			"doctype": "SP Task",
			"subject": "call",
			"task_type": "Follow-up Call",
			"assigned_to": self.owner,
			"due_at": f"{today()} 00:00:01",
			"reference_doctype": "SP Case",
			"reference_name": case,
		}
		task = frappe.get_doc(task).insert(ignore_permissions=True)
		self.assertEqual(self.at(case), ("Follow-up", self.name(self.owner), False))
		frappe.db.set_value("SP Task", task.name, "due_at", add_days(now_datetime(), -1))
		self.assertEqual(self.at(case), ("Follow-up", self.name(self.owner), True))

	def test_the_contract_and_the_collection(self):
		accepted = {"status": "Follow-up", "quote_sent_at": now_datetime()}
		case = self.case(**accepted, intends_to_proceed_on=add_days(now_datetime(), -2))
		self.assertEqual(self.at(case)[::2], ("Contract", False))
		frappe.db.set_value("SP Case", case, "intends_to_proceed_on", add_days(now_datetime(), -3))
		self.assertEqual(self.at(case)[::2], ("Contract", True))
		set_setting(contract_due_days=0)  # a step with no limit is never late
		self.assertEqual(self.at(case)[::2], ("Contract", False))

		won = self.case(status="Won")
		self.assertNotIn(won, late.positions([won]))
		money = {"remaining_amount": 500, "next_due_date": add_days(today(), -1)}
		station = {**STATION_FIELDS, **money, "case": won, "collection_owner": self.owner}
		frappe.get_doc({**station, "name": f"{won}-st", "customer": "_Test Customer"}).db_insert()
		self.assertEqual(self.at(won), ("Collection", self.name(self.owner), True))
		self.assertIn(won, [r["case"] for r in late.late_customers()])

	def test_a_refused_customer_is_never_late(self):
		case = self.case(status="Lost", quote_due_at=add_days(now_datetime(), -9))
		self.assertNotIn(case, late.positions([case]))

	def test_the_home_page_lists_the_late_customers_the_user_may_see(self):
		case = self.case(status="Draft", quote_due_at=add_days(now_datetime(), -9))
		quote = quote_for(frappe.get_doc("SP Case", case))
		other = make_user("sp.late.other@example.com", ("lead_intake", "customer_followup"))
		for user, sees in ((self.creator, True), (self.owner, True), (other, False)):
			with self.subTest(user=user):
				frappe.set_user(user)
				rows = {r["case"]: r for r in late.late_customers()}
				self.assertEqual(case in rows, sees)
				if sees:
					self.assertEqual(rows[case]["quote"], quote.name)
		frappe.set_user("Administrator")
		days = [r["due"] for r in late.late_customers()]
		self.assertEqual(days, sorted(days))  # the longest late first
		self.assertTrue(quotes_register.quote(quote.name)["now"]["late"])
