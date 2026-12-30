"""The tasks the admin gives the staff (30-12-2026): given once or repeating, finished by the person,
and ticked done by the admin only."""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import getdate, today

from smart_power.shell import get_counts
from smart_power.sp_core import inbox
from smart_power.sp_core import staff_tasks as st
from smart_power.tests.utils import make_user

TASK, RULE = "SP Task", "SP Staff Task Rule"


class TestStaffTasks(IntegrationTestCase):
	def setUp(self):
		self.aya = make_user("sp.staff.aya@example.com", ("quote_creator",))
		self.other = make_user("sp.staff.other@example.com", ("quote_creator",))
		self.admin = make_user("sp.staff.admin@example.com", ("admin",))
		frappe.set_user(self.admin)

	def tearDown(self):
		frappe.set_user("Administrator")

	def as_user(self, user, method, *args, **kwargs):
		frappe.set_user(user)
		try:
			return method(*args, **kwargs)
		finally:
			frappe.set_user(self.admin)

	def give(self, **values):
		return st.add({"users": [self.aya], "subject": "حصر الطلمبات", **values})

	def test_the_person_finishes_and_only_the_admin_ticks_it(self):
		(name,) = self.give(description="المخزن كله")["tasks"]
		mine = self.as_user(self.aya, inbox.my_tasks)["tasks"]
		self.assertIn(name, [t.name for t in mine])
		self.assertRaises(frappe.PermissionError, self.as_user, self.aya, st.approve, name)
		self.assertRaises(frappe.PermissionError, self.as_user, self.other, st.finish, name)

		def close_it_on_the_form():
			doc = frappe.get_doc(TASK, name)
			doc.status = "Done"
			doc.save()

		self.assertRaises(frappe.PermissionError, self.as_user, self.aya, close_it_on_the_form)
		waiting = st.to_check()
		before = self.as_user(self.aya, get_counts)["tasks"]
		self.as_user(self.aya, st.finish, name, "خلص الحصر")
		self.assertEqual(frappe.db.get_value(TASK, name, "status"), "Open")
		self.assertEqual(self.as_user(self.aya, get_counts)["tasks"], before - 1)
		self.assertEqual(get_counts()["staff"], waiting + 1)
		self.assertIn(name, [t.name for t in st.board(self.aya)["waiting"]])
		st.approve(name)
		self.assertEqual(frappe.db.get_value(TASK, name, ["status", "completed_by"]), ("Done", self.admin))
		self.assertIn(name, [t.name for t in st.board(self.aya)["done"]])

	def test_a_task_is_sent_back_with_what_is_missing(self):
		(name,) = self.give()["tasks"]
		self.assertRaises(frappe.ValidationError, st.send_back, name, "ناقص")  # not finished yet
		self.as_user(self.aya, st.finish, name)
		st.send_back(name, "ناقص المواتير")
		self.assertIn(name, [t.name for t in st.board(self.aya)["open"]])
		self.assertEqual(frappe.db.get_value(TASK, name, "return_reason"), "ناقص المواتير")
		self.as_user(self.aya, st.finish, name)
		self.assertIsNone(frappe.db.get_value(TASK, name, "return_reason"))

	def test_the_staff_do_not_open_the_screen_or_snooze_the_task(self):
		(name,) = self.give()["tasks"]
		self.assertRaises(frappe.PermissionError, self.as_user, self.aya, st.board)
		self.assertRaises(frappe.PermissionError, self.as_user, self.aya, self.give)
		self.assertRaises(frappe.ValidationError, self.as_user, self.aya, inbox.snooze, name, "2099-01-01")

	def test_a_late_task_shows_late_and_first(self):
		(late,) = self.give(due_date="2026-01-01")["tasks"]
		self.give(due_date="2099-01-01")
		rows = st.board(self.aya)["open"]
		self.assertEqual((rows[0].name, rows[0].late, rows[-1].late), (late, True, False))

	def test_the_days_a_task_is_due_on(self):
		def due(on, **values):
			return str(st.last_due(frappe._dict({"weekday": None, "month_day": 0, **values}), on))

		# 2027-01-01 is a Friday, the day off
		self.assertEqual(due("2027-01-01", repeat_every=st.DAILY), "2026-12-31")
		self.assertEqual(due("2027-01-02", repeat_every=st.DAILY), "2027-01-02")
		self.assertEqual(due("2027-01-06", repeat_every=st.WEEKLY, weekday="Sunday"), "2027-01-03")
		self.assertEqual(due("2027-01-03", repeat_every=st.WEEKLY, weekday="Sunday"), "2027-01-03")
		self.assertEqual(due("2027-02-28", repeat_every=st.MONTHLY, month_day=31), "2027-02-28")
		self.assertEqual(due("2027-01-04", repeat_every=st.MONTHLY, month_day=5), "2026-12-05")

	def test_a_repeating_task_is_not_given_twice(self):
		weekday = st.WEEKDAYS[getdate(today()).weekday()]
		made = self.give(repeat_every=st.WEEKLY, weekday=weekday)
		(rule,), (first,) = made["rules"], made["tasks"]
		self.assertEqual(frappe.db.get_value(TASK, first, "staff_rule"), rule)
		st.create_due()  # today's is given already
		self.assertEqual(frappe.db.count(TASK, {"staff_rule": rule}), 1)
		self.assertRaises(frappe.ValidationError, st.send_now, rule)  # not finished yet
		frappe.db.set_value(RULE, rule, "last_made", "2026-01-01")
		st.create_due()  # its day has come, with the last one not finished
		self.assertEqual(frappe.db.count(TASK, {"staff_rule": rule}), 1)
		self.as_user(self.aya, st.finish, first)
		self.assertEqual(len(st.send_now(rule)), 1)
		st.set_active(rule, 0)
		frappe.db.set_value(RULE, rule, "last_made", "2026-01-01")
		st.create_due()  # stopped
		self.assertEqual(frappe.db.count(TASK, {"staff_rule": rule}), 2)
