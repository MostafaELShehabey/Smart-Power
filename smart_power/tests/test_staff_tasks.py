"""The tasks the admin gives the staff (30-12-2026): given once or repeating, finished by the person,
commented on by both, and checked by the admin or the project manager."""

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
		self.manager = make_user("sp.staff.manager@example.com", ("project_manager",))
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

	def done(self, user):
		day = getdate(today())
		return st.done(day.year, day.month, user)

	def test_the_person_finishes_and_does_not_tick_it(self):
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
		waiting = st.waiting()
		before = self.as_user(self.aya, get_counts)["staff"]
		self.as_user(self.aya, st.finish, name, "خلص الحصر")
		self.assertEqual(frappe.db.get_value(TASK, name, "status"), "Open")
		self.assertEqual(self.as_user(self.aya, get_counts)["staff"], before - 1)
		self.assertEqual(get_counts()["staff"], waiting + 1)
		self.assertIn(name, [t.name for t in st.board(self.aya)["waiting"]])
		st.approve(name)
		self.assertEqual(frappe.db.get_value(TASK, name, ["status", "completed_by"]), ("Done", self.admin))
		(row,) = [t for t in self.done(self.aya) if t.name == name]
		self.assertEqual(row.staff_result, st.RIGHT)

	def test_a_task_is_sent_back_with_what_is_missing(self):
		(name,) = self.give()["tasks"]
		self.assertRaises(frappe.ValidationError, st.send_back, name, "ناقص")  # not finished yet
		self.as_user(self.aya, st.finish, name)
		st.send_back(name, "ناقص المواتير")
		self.assertIn(name, [t.name for t in st.board(self.aya)["open"]])
		self.assertEqual(frappe.db.get_value(TASK, name, "return_reason"), "ناقص المواتير")
		self.as_user(self.aya, st.finish, name)
		self.assertIsNone(frappe.db.get_value(TASK, name, "return_reason"))

	def test_the_person_and_the_admin_comment_on_it(self):
		(name,) = self.give()["tasks"]
		self.as_user(self.aya, st.comment, name, "بدأت بالمواتير", started=1)
		st.comment(name, "ابدئي بالطلمبات")
		self.assertRaises(frappe.ValidationError, st.comment, name, " ")
		self.assertRaises(frappe.PermissionError, self.as_user, self.other, st.comment, name, "x")
		self.as_user(self.aya, st.finish, name, "خلص الحصر")
		(row,) = [t for t in st.board(self.aya)["waiting"] if t.name == name]
		self.assertTrue(row.started_on)
		self.assertEqual(
			[(c.kind, c.note, c.said_by) for c in row.comments],
			[
				(st.STARTED, "بدأت بالمواتير", self.aya),
				(st.SAID, "ابدئي بالطلمبات", self.admin),
				(st.FINISHED, "خلص الحصر", self.aya),
			],
		)
		st.approve(name)  # the comments stay on it
		self.assertEqual(frappe.db.count(st.COMMENT, {"parent": name}), 3)

	def test_the_project_manager_sees_all_and_says_how_it_went(self):
		(name,), (other,) = self.give()["tasks"], self.give(due_date="2026-01-01")["tasks"]
		(own,) = st.add({"users": [self.manager], "subject": "مهمة المدير"})["tasks"]
		before = self.as_user(self.manager, st.waiting)
		self.as_user(self.aya, st.finish, name)
		self.assertEqual(self.as_user(self.manager, st.waiting), before + 1)
		seen = self.as_user(self.manager, st.board)
		self.assertEqual((seen["is_admin"], seen["is_reviewer"], seen["rules"]), (False, True, []))
		self.assertIn(name, [t.name for t in seen["waiting"]])
		self.assertTrue(self.as_user(self.manager, lambda: frappe.has_permission(TASK, "read", doc=name)))
		self.as_user(self.manager, st.send_back, name, "ناقص المواتير")
		self.as_user(self.aya, st.finish, name)
		self.as_user(self.manager, st.approve, name)
		self.assertEqual(
			frappe.db.get_value(TASK, name, ["status", "staff_result", "completed_by"]),
			("Done", st.RIGHT, self.manager),
		)
		# not done, as the comments say: with why
		self.assertRaises(frappe.PermissionError, self.as_user, self.aya, st.close_not_done, other, "x")
		self.assertRaises(frappe.MandatoryError, self.as_user, self.manager, st.close_not_done, other, " ")
		self.as_user(self.manager, st.close_not_done, other, "المخزن مقفول")
		(row,) = [t for t in self.done(self.aya) if t.name == other]
		self.assertEqual((row.staff_result, row.comments[-1].note), (st.NOT_DONE, "المخزن مقفول"))
		self.assertFalse(row.late)  # closed: it is not late any more
		# their own is the admin's to check, and giving tasks stays the admin's
		self.as_user(self.manager, st.finish, own)
		self.assertRaises(frappe.PermissionError, self.as_user, self.manager, st.approve, own)
		self.assertRaises(frappe.PermissionError, self.as_user, self.manager, self.give)
		self.assertRaises(frappe.PermissionError, self.as_user, self.manager, st.cancel, own)
		st.approve(own)

	def manager_has(self, name):
		seen = self.as_user(self.manager, st.board)
		done = self.as_user(self.manager, self.done, None)
		return name in [t.name for t in [*seen["open"], *seen["waiting"], *done]]

	def test_the_admin_says_whose_tasks_the_project_manager_follows(self):
		(usual,), (kept,) = self.give()["tasks"], self.give(manager_sees="No")["tasks"]
		self.assertTrue(self.manager_has(usual))
		self.assertFalse(self.manager_has(kept))  # this one is not theirs to follow
		self.as_user(self.aya, st.finish, kept)
		for method, args in ((st.approve, ()), (st.comment, ("x",)), (st.send_back, ("x",))):
			self.assertRaises(frappe.PermissionError, self.as_user, self.manager, method, kept, *args)

		def reads(name):
			return frappe.has_permission(TASK, "read", doc=name)

		self.assertFalse(self.as_user(self.manager, reads, kept))

		# none of hers in general, but one that says so for itself
		st.set_followed([self.aya], 0)
		(shown,) = self.give(manager_sees="Yes")["tasks"]
		self.assertFalse(self.manager_has(usual))
		self.assertTrue(self.manager_has(shown))
		self.assertFalse(self.as_user(self.manager, reads, usual))
		before = self.as_user(self.manager, st.waiting)
		self.as_user(self.aya, st.finish, usual)
		self.assertEqual(self.as_user(self.manager, st.waiting), before)
		(card,) = [p for p in st.board()["team"] if p["user"] == self.aya]
		self.assertFalse(card["followed"])
		st.approve(usual)
		self.assertFalse(self.manager_has(usual))
		st.set_followed([self.aya], 1)
		self.assertTrue(self.manager_has(usual))
		self.assertRaises(frappe.PermissionError, self.as_user, self.manager, st.set_followed, [self.aya], 0)

		# the choice may be changed on the task, and the project manager's own are always theirs
		st.edit_task(shown, {"subject": "حصر", "manager_sees": "No"})
		self.assertFalse(self.manager_has(shown))
		(own,) = st.add({"users": [self.manager], "subject": "مهمته", "manager_sees": "No"})["tasks"]
		self.assertTrue(self.manager_has(own))

	def told(self, name):
		return frappe.db.count("Notification Log", {"for_user": self.manager, "document_name": name})

	def test_the_project_manager_is_told_of_a_task_under_their_supervision(self):
		(theirs,) = self.give(manager_sees="Yes")["tasks"]
		(direct,) = self.give(manager_sees="No")["tasks"]
		self.assertEqual((self.told(theirs), self.told(direct)), (1, 0))
		values = {"subject": "حصر"}
		st.edit_task(direct, {**values, "manager_sees": "Yes"})
		self.assertEqual(self.told(direct), 1)
		st.edit_task(direct, {**values, "manager_sees": "Yes"})  # theirs already
		st.edit_task(direct, {**values, "manager_sees": "No"})
		self.assertEqual(self.told(direct), 1)
		self.assertFalse(self.manager_has(direct))
		(card,) = [p for p in st.board()["team"] if p["user"] == self.manager]
		self.assertTrue(card["supervises"])

	def test_a_repeating_task_keeps_who_follows_it(self):
		weekday = st.WEEKDAYS[getdate(today()).weekday()]
		(name,) = self.give(repeat_every=st.WEEKLY, weekday=weekday, manager_sees="No")["tasks"]
		self.assertEqual(frappe.db.get_value(TASK, name, "manager_sees"), "No")

	def test_the_task_is_among_the_day_s_other_tasks(self):
		(name,) = self.give()["tasks"]
		self.as_user(self.aya, st.comment, name, "المخزن مقفول", problem=1)
		(row,) = [t for t in self.as_user(self.aya, inbox.my_tasks)["tasks"] if t.name == name]
		self.assertEqual((row.task_type, row.problem, len(row.comments)), ("Staff Task", True, 1))

	def test_a_problem_shows_until_the_person_says_something_else(self):
		(name,) = self.give(due_date="2099-01-01")["tasks"]

		def problem():
			return next(t.problem for t in st.board(self.aya)["open"] if t.name == name)

		self.assertFalse(problem())
		self.assertRaises(frappe.ValidationError, self.as_user, self.aya, st.comment, name, problem=1)
		self.as_user(self.aya, st.comment, name, "المخزن مقفول", problem=1)
		st.comment(name, "المفتاح مع أمين المخزن")  # the answer does not end it
		self.assertTrue(problem())
		self.as_user(self.aya, st.comment, name, "اتفتح وشغالة")
		self.assertFalse(problem())

	def recording(self):
		return (
			frappe.get_doc(
				{
					"doctype": "File",
					"file_name": f"voice-{frappe.generate_hash(length=8)}.webm",
					"content": frappe.generate_hash(),
					"is_private": 1,
				}
			)
			.insert(ignore_permissions=True)
			.file_url
		)

	def test_a_task_said_by_voice_has_its_recording_for_each_person(self):
		url, long_text = self.recording(), "تبعتي حصر المخزن " * 20
		made = st.add({"users": [self.aya, self.other], "subject": long_text, "voice": url})["tasks"]
		self.assertEqual(len(made), 2)
		for name in made:
			task = frappe.get_doc(TASK, name)
			self.assertEqual(task.voice_note, url)
			self.assertTrue(task.subject.endswith("…"))
			self.assertEqual(task.description, long_text.strip())
			self.assertTrue(
				frappe.db.exists("File", {"file_url": url, "attached_to_name": name, "is_private": 1})
			)
		# nobody puts another's file on a task
		self.assertRaises(
			frappe.ValidationError, self.as_user, self.aya, st.comment, made[0], voice=self.recording()
		)

	def test_the_details_said_by_voice_have_their_own_recording(self):
		asked, details = self.recording(), self.recording()
		made = self.give(voice=asked, details_voice=details, repeat_every=st.DAILY)
		(rule,) = made["rules"]
		self.assertEqual(frappe.db.get_value(RULE, rule, ["voice_note", "details_voice"]), (asked, details))
		asked, details = self.recording(), self.recording()  # a recording is given once
		(name,) = self.give(voice=asked, details_voice=details)["tasks"]
		self.assertEqual(frappe.db.get_value(TASK, name, ["voice_note", "details_voice"]), (asked, details))
		self.assertTrue(frappe.db.exists("File", {"file_url": details, "attached_to_name": name}))
		st.edit_task(name, {"subject": "حصر المواتير"})  # the recordings stay
		self.assertEqual(frappe.db.get_value(TASK, name, "details_voice"), details)

	def test_a_recording_is_deleted_and_the_words_stay(self):
		url = self.recording()
		made = st.add({"users": [self.aya, self.other], "subject": "حصر الطلمبات", "voice": url})["tasks"]
		first, second = made
		self.assertRaises(frappe.PermissionError, self.as_user, self.aya, st.remove_voice, first)
		st.remove_voice(first)
		self.assertIsNone(frappe.db.get_value(TASK, first, "voice_note"))
		# the other person's task has it still, and then the file goes too
		self.assertEqual(frappe.db.get_value(TASK, second, "voice_note"), url)
		self.assertFalse(frappe.db.exists("File", {"file_url": url, "attached_to_name": first}))
		self.assertTrue(frappe.db.exists("File", {"file_url": url, "attached_to_name": second}))
		st.remove_voice(second)
		self.assertFalse(frappe.db.exists("File", {"file_url": url}))
		# a task that is in its recording only keeps it until it is written
		(said,) = self.give(subject="", voice=self.recording())["tasks"]
		self.assertRaises(frappe.ValidationError, st.remove_voice, said)

	def test_who_recorded_a_comment_deletes_it(self):
		(name,) = self.give()["tasks"]
		self.as_user(self.aya, lambda: st.comment(name, "بدأت", voice=self.recording()))
		self.as_user(self.aya, lambda: st.comment(name, voice=self.recording()))
		written, said = frappe.get_all(st.COMMENT, {"parent": name}, pluck="name", order_by="idx asc")
		self.assertRaises(
			frappe.PermissionError, self.as_user, self.other, st.remove_voice, name, comment=written
		)
		self.as_user(self.aya, st.remove_voice, name, comment=written)
		self.assertEqual(frappe.db.get_value(st.COMMENT, written, ["note", "voice_note"]), ("بدأت", None))
		st.remove_voice(name, comment=said)  # nothing else in it
		self.assertFalse(frappe.db.exists(st.COMMENT, said))

	def test_what_was_done_is_kept_by_year_and_month(self):
		old, now, others = (self.give()["tasks"][0] for _ in range(3))  # sp-allow-number: three tasks
		for name in (old, now, others):
			self.as_user(self.aya, st.finish, name)
			st.approve(name)
		frappe.db.set_value(TASK, old, "completed_on", "2026-02-28 23:30:00")
		frappe.db.set_value(TASK, others, "assigned_to", self.other)

		def names(user, *args):
			return [t.name for t in self.as_user(user, st.done, *args)]

		months = {(m["year"], m["month"]): m["count"] for m in st.board(self.aya)["done"]}
		self.assertEqual(months[(2026, 2)], 1)
		self.assertEqual(names(self.admin, 2026, 2, self.aya), [old])
		self.assertEqual(names(self.admin, 2026, 3, self.aya), [])
		day = getdate(today())
		self.assertIn(others, names(self.admin, day.year, day.month))
		# each has their own, whoever they ask for
		mine = names(self.aya, day.year, day.month, self.other)
		self.assertIn(now, mine)
		self.assertNotIn(others, mine)

	def test_the_staff_see_their_own_only_and_do_not_give_or_snooze(self):
		(name,) = self.give()["tasks"]
		(others,) = st.add({"users": [self.other], "subject": "مهمة تانية"})["tasks"]
		seen = self.as_user(self.aya, st.board, self.other)  # whoever they ask for
		names = [t.name for t in seen["open"]]
		self.assertIn(name, names)
		self.assertNotIn(others, names)
		self.assertEqual((seen["is_admin"], seen["team"], seen["rules"]), (False, [], []))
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
