"""Co-followers on a case (9-12-2026): they do what the follow-up owner does; the sale splits."""

import frappe
from frappe.tests import IntegrationTestCase

from smart_power.permissions import case_has_permission
from smart_power.sp_sales.followers import cases_of, followers, is_follower
from smart_power.tests.test_case import make_case
from smart_power.tests.test_case_workflow import act, actions
from smart_power.tests.utils import make_user


class TestCaseCoFollowers(IntegrationTestCase):
	def setUp(self):
		self.owner = make_user("sp.cof.owner@example.com", ("lead_intake", "customer_followup"))
		self.second = make_user("sp.cof.second@example.com", ("lead_intake", "customer_followup"))
		self.third = make_user("sp.cof.third@example.com", ("lead_intake", "customer_followup"))
		self.outsider = make_user("sp.cof.out@example.com", ("lead_intake", "customer_followup"))
		self.aya = make_user("sp.cof.aya@example.com", ("quote_creator",))
		self.driver = make_user("sp.cof.driver@example.com", ("quote_creator",))

	def _case(self, *co, **kw):
		return make_case(follow_up_owner=self.owner, co_followers=[{"user": u} for u in co], **kw)

	def test_equal_split_by_default(self):
		case = self._case(self.second, self.third)
		self.assertEqual([r.share_pct for r in case.co_followers], [33.33, 33.33])
		self.assertEqual(case.follow_up_share, 33.34)
		self.assertEqual(case.co_followers_index, f"|{self.second}|{self.third}|")
		self.assertEqual(followers(case.name), [self.owner, self.second, self.third])

	def test_no_co_followers_owner_takes_all(self):
		case = self._case()
		self.assertEqual(case.follow_up_share, 100)
		self.assertFalse(case.co_followers_index)

	def test_typed_shares_and_limits(self):
		case = make_case(follow_up_owner=self.owner, co_followers=[{"user": self.second, "share_pct": 30}])
		self.assertEqual(case.follow_up_share, 70)
		with self.assertRaises(frappe.ValidationError):
			make_case(follow_up_owner=self.owner, co_followers=[{"user": self.second, "share_pct": 120}])

	def test_owner_and_repeats_are_dropped(self):
		case = self._case(self.owner, self.second, self.second)
		self.assertEqual([r.user for r in case.co_followers], [self.second])

	def test_any_colleague_gets_the_follow_up_role(self):
		# 10-12-2026: picked from the whole team; one without the role gets it
		frappe.get_doc("User", self.driver).remove_roles("SP Customer Followup")
		case = self._case(self.driver)
		self.assertEqual([r.user for r in case.co_followers], [self.driver])
		self.assertIn("SP Customer Followup", frappe.get_roles(self.driver))
		frappe.db.set_value("User", self.driver, "enabled", 0)
		try:
			with self.assertRaises(frappe.ValidationError):
				self._case(self.driver)
		finally:
			frappe.db.set_value("User", self.driver, "enabled", 1)

	def test_co_follower_sees_and_moves_the_case(self):
		case = self._case(self.second)
		self.assertTrue(case_has_permission(case, "read", self.second))
		self.assertFalse(case_has_permission(case, "read", self.outsider))
		self.assertIn(case.name, cases_of(self.second))
		self.assertTrue(is_follower(case.name, self.second))
		act(case, self.aya, "Take Request")
		act(case, self.aya, "Send to Customer")
		self.assertNotIn("Start Follow-up", actions(case, self.outsider))
		self.assertEqual(act(case, self.second, "Start Follow-up").status, "Follow-up")

	def test_only_admin_changes_them_later(self):
		case = self._case(self.second)
		frappe.set_user(self.owner)
		try:
			doc = frappe.get_doc("SP Case", case.name)
			doc.append("co_followers", {"user": self.third})
			with self.assertRaises(frappe.PermissionError):
				doc.save()
		finally:
			frappe.set_user("Administrator")
