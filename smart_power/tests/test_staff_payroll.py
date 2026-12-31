"""The staff's monthly payroll and the taxes' file (Eng. Mohamed, 20-12-2026)."""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, get_first_day, today

from smart_power.sp_finance import staff_payroll as sp
from smart_power.sp_finance import tax_filing as tf
from smart_power.sp_finance.accounts import seed_accounts
from smart_power.sp_finance.centers import SHOWROOM, center, seed_centers
from smart_power.sp_finance.posting import postings
from smart_power.sp_stock import warehouses as wh
from smart_power.tests.test_customer_payment import account
from smart_power.tests.test_field_entry import balance
from smart_power.tests.utils import load_erpnext_test_data, make_user, set_setting

load_erpnext_test_data()

COMPANY = "_Test Company"
SALARY, BONUS, PENALTY = 8000, 500, 200


def employee(name, salary=0):
	"""An office employee with a monthly salary (not the winch's crew)."""
	found = frappe.db.get_value("Employee", {"first_name": name})
	if found:
		return found
	return (
		frappe.get_doc(
			{
				"doctype": "Employee",
				"first_name": name,
				"gender": "Male",
				"date_of_birth": "1990-01-01",
				"date_of_joining": "2020-01-01",
				"company": COMPANY,
				"status": "Active",
				"sp_monthly_salary": salary,
			}
		)
		.insert()
		.name
	)


class TestStaffPayroll(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		wh.seed_warehouses(COMPANY)
		seed_accounts(COMPANY)
		seed_centers(COMPANY)
		cls.official = frappe.db.get_value(
			"Account", {"company": COMPANY, "sp_account_kind": "Official", "is_group": 0}
		)
		cls.clerk = employee("SP Payroll Clerk", salary=SALARY)
		cls.seller = employee("SP Payroll Seller", salary=SALARY)

	def setUp(self):
		set_setting(account_map=[])
		sp.seed_account_map(COMPANY)
		frappe.db.delete(sp.PAYROLL)
		frappe.db.delete("SP Staff Payroll Line")

	def payroll(self, lines, submit=True, paid_from=None):
		doc = frappe.get_doc(
			{
				"doctype": sp.PAYROLL,
				"company": COMPANY,
				"month": today(),
				"work_date": today(),
				"paid_from": paid_from or self.official,
				"lines": lines,
			}
		).insert()
		if submit:
			doc.submit()
		return doc

	def test_each_line_is_paid_on_its_center(self):
		salaries = frappe.db.get_value("Account", {"company": COMPANY, "account_name": sp.ACCOUNT})
		doc = self.payroll(
			[
				{"employee": self.clerk, "incentives": BONUS, "deductions": PENALTY},
				{"employee": self.seller, "center": "Showroom"},
			]
		)
		self.assertEqual(doc.month, get_first_day(today()))
		self.assertEqual(doc.lines[0].basic_salary, SALARY)  # the monthly salary when left empty
		self.assertEqual(doc.lines[0].net_amount, SALARY + BONUS - PENALTY)
		self.assertEqual(doc.total_net, SALARY + BONUS - PENALTY + SALARY)
		self.assertEqual(len(postings(doc)), len(doc.lines))
		self.assertEqual(
			balance(salaries, voucher_no=("in", postings(doc)), cost_center=center(SHOWROOM, COMPANY)), SALARY
		)
		doc.cancel()  # its entries go with it
		self.assertFalse(postings(doc))

	def test_the_projects_incentives_due_are_paid_with_the_salary(self):
		with patch("smart_power.sp_stations.project_incentive.due_for", return_value=BONUS):
			doc = self.payroll([{"employee": self.clerk, "incentives": BONUS}], submit=False)
		self.assertEqual(doc.lines[0].net_amount, SALARY + BONUS + BONUS)
		self.assertEqual(doc.total_incentives, BONUS + BONUS)

	def test_an_employee_is_paid_once_a_month(self):
		self.payroll([{"employee": self.clerk}])
		with self.assertRaises(frappe.ValidationError):
			self.payroll([{"employee": self.clerk}], submit=False)
		with self.assertRaises(frappe.ValidationError):
			self.payroll([{"employee": self.seller}, {"employee": self.seller}], submit=False)

	def test_the_deductions_are_never_more_than_the_salary(self):
		with self.assertRaises(frappe.ValidationError):
			self.payroll([{"employee": self.clerk, "deductions": SALARY + BONUS}], submit=False)

	def test_a_typed_zero_basic_salary_stays_zero(self):
		doc = self.payroll([{"employee": self.clerk, "basic_salary": 0, "incentives": BONUS}], submit=False)
		self.assertEqual((doc.lines[0].basic_salary, doc.lines[0].net_amount), (0, BONUS))
		doc.save()  # a saved line is not filled again
		self.assertEqual(doc.lines[0].basic_salary, 0)
		doc.append("lines", {"employee": self.seller})  # a new line left empty takes the salary
		doc.save()
		self.assertEqual(doc.lines[1].basic_salary, SALARY)
		self.assertEqual(sp.monthly_salary(self.clerk), SALARY)

	def test_another_user_saves_a_draft_paid_from_its_owners_custody(self):
		hr = make_user("sp.payroll.hr@example.com", ("hr_payroll",))
		custody = account("SP Payroll HR Custody", "Cash", "Custody", hr, account_type="Cash")
		frappe.set_user(hr)
		try:
			doc = self.payroll([{"employee": self.clerk}], submit=False, paid_from=custody)
		finally:
			frappe.set_user("Administrator")
		doc.reload()
		doc.note = "corrected by the admin"
		doc.save()  # the account is the owner's, not the admin's
		with self.assertRaises(frappe.ValidationError):  # the admin's own draft: not his custody
			self.payroll([{"employee": self.seller}], submit=False, paid_from=custody)


class TestTaxFiling(IntegrationTestCase):
	def filing(self, due, **kw):
		return frappe.get_doc(
			{
				"doctype": tf.FILING,
				"tax_type": "VAT",
				"period_from": get_first_day(today()),
				"period_to": today(),
				"due_date": due,
				**kw,
			}
		).insert()

	def test_filed_and_paid_get_their_dates(self):
		doc = self.filing(today(), status=tf.PAID)
		self.assertEqual((str(doc.filed_on), str(doc.paid_on)), (today(), today()))
		with self.assertRaises(frappe.ValidationError):
			self.filing(today(), period_from=add_days(today(), 1))

	def test_a_due_filing_is_reminded_a_week_before_and_when_late(self):
		week = self.filing(add_days(today(), tf.WEEK))
		late = self.filing(add_days(today(), tf.LATE))
		later = self.filing(add_days(today(), tf.WEEK + 1))
		filed = self.filing(add_days(today(), tf.WEEK), status=tf.FILED)
		with patch("smart_power.notify.send") as sent:
			reminded = tf.remind()
		self.assertIn(week.name, reminded)
		self.assertIn(late.name, reminded)
		self.assertNotIn(later.name, reminded)
		self.assertNotIn(filed.name, reminded)
		self.assertEqual(sent.call_count, len(reminded))

	def test_a_missed_day_is_made_up_and_a_late_filing_is_reminded_every_day(self):
		missed = self.filing(add_days(today(), tf.WEEK - 2))  # the week's day passed without the job
		late = self.filing(add_days(today(), tf.LATE - 3))
		with patch("smart_power.notify.send"):
			self.assertTrue({missed.name, late.name} <= set(tf.remind()))
			again = tf.remind()  # the same day: nothing twice
			self.assertFalse({missed.name, late.name} & set(again))
			frappe.db.set_value(tf.FILING, late.name, "last_reminded_on", add_days(today(), -1))
			frappe.db.set_value(tf.FILING, missed.name, "last_reminded_on", add_days(today(), -1))
			tomorrow = tf.remind()
		self.assertIn(late.name, tomorrow)  # still late: again the next day
		self.assertNotIn(missed.name, tomorrow)  # reminded for the week; the next is the day before
		self.assertTrue(tf.owed(tf.DAY, tf.WEEK))
		self.assertTrue(tf.owed(tf.ON_THE_DAY, tf.DAY))
		self.assertFalse(tf.owed(tf.DAY, tf.DAY))
		self.assertTrue(tf.owed(tf.LATE, tf.ON_THE_DAY))
