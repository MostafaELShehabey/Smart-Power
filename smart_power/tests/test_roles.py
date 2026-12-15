"""Role catalogue, person profiles and the light-entry redirect (SP-34)."""

from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from werkzeug.routing import RequestRedirect

from smart_power.sp_core.setup.role_catalogue import BY_KEY, PROFILES, ROLES, role
from smart_power.sp_core.web import redirect_light_users
from smart_power.tests.utils import make_user


class TestRoles(IntegrationTestCase):
	def test_catalogue_has_38_keys_and_all_roles_exist(self):
		# 36 keys from the Miro board, plus followup_all (SP-35) and database_manager (15-12-2026)
		self.assertEqual(len(ROLES), 38)
		for r in ROLES:
			self.assertTrue(frappe.db.exists("Role", r.role_name), r.role_name)
			self.assertEqual(frappe.db.get_value("Role", r.role_name, "desk_access"), int(r.desk_access))

	def test_only_drivers_have_no_desk(self):
		no_desk = {r.key for r in ROLES if not r.desk_access}
		self.assertEqual(no_desk, {"driver", "winch_operator"})

	def test_technical_office_profile_has_exactly_its_roles(self):
		"""Given the profile, then Aya has exactly her SP roles (Miro team table, 8-11)."""
		profile = frappe.get_doc("Role Profile", "SP Technical Office")
		sp_roles = {r.role for r in profile.roles if r.role.startswith("SP ")}
		expected = {
			role(k)
			for k in (
				"quote_creator",
				"receipt_confirmer",
				"catalog_manager",
				"pricing_manager",
				"regulatory_compliance",
				"custody_holder",
			)
		}
		self.assertEqual(sp_roles, expected)
		self.assertIn("Sales User", {r.role for r in profile.roles})

	def test_every_profile_matches_the_catalogue(self):
		for p in PROFILES:
			doc = frappe.get_doc("Role Profile", p.name)
			self.assertEqual({r.role for r in doc.roles}, set(p.roles()), p.name)

	def test_new_hire_gets_followup_by_roles_not_by_person(self):
		user = make_user("sp.newhire@example.com", ("customer_followup", "lead_intake"))
		roles = set(frappe.get_roles(user))
		self.assertTrue({role("customer_followup"), role("lead_intake"), "Sales User"} <= roles)
		self.assertEqual(frappe.db.get_value("User", user, "user_type"), "System User")


class TestLightEntryRedirect(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.driver = make_user("sp.driver@example.com", ("driver",))

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.local.request = None

	def _request(self, path):
		frappe.local.request = SimpleNamespace(method="GET", path=path)

	def test_driver_is_a_website_user(self):
		self.assertEqual(frappe.db.get_value("User", self.driver, "user_type"), "Website User")

	def test_driver_opening_the_desk_goes_to_the_field_page(self):
		frappe.set_user(self.driver)
		frappe.session.data.user_type = "Website User"
		self._request("/desk/quotation")
		with self.assertRaises(RequestRedirect) as ctx:
			redirect_light_users()
		self.assertTrue(ctx.exception.new_url.endswith("/sp-field"))

	def test_office_user_is_not_sent_to_the_field_page(self):
		frappe.set_user("Administrator")
		frappe.session.data.user_type = "System User"
		self._request("/desk/quotation")
		redirect_light_users()

	def test_a_full_user_opening_the_desk_lands_on_the_smart_power_home(self):
		"""BUG-2: full users signed in to Frappe's app chooser; only the admin reached the home."""
		user = make_user("sp.full.home@example.com", ("customer_followup",))
		frappe.set_user(user)
		frappe.session.data.user_type = "System User"
		with patch("frappe.is_setup_complete", return_value=True):
			for path in ("/desk", "/app/"):
				self._request(path)
				with self.assertRaises(RequestRedirect, msg=path) as ctx:
					redirect_light_users()
				self.assertTrue(ctx.exception.new_url.endswith(frappe.get_hooks("app_home")[-1]), path)
			self._request("/desk/home")  # ERPNext's own app still opens
			redirect_light_users()
		with patch("frappe.is_setup_complete", return_value=False):
			self._request("/desk")  # the setup wizard comes first
			redirect_light_users()

	def test_an_office_user_set_to_light_lands_on_the_field_page(self):
		"""BUG-30: the admin's «طريقة التسجيل: Light» sends the user to the field page."""
		user = make_user("sp.light.office@example.com", ("customer_followup",))
		frappe.db.set_value("User", user, "sp_entry_mode", "Light")
		frappe.set_user(user)
		frappe.session.data.user_type = "System User"
		for path in ("/app", "/desk/", "/app/home"):
			self._request(path)
			with self.assertRaises(RequestRedirect, msg=path) as ctx:
				redirect_light_users()
			self.assertTrue(ctx.exception.new_url.endswith("/sp-field"))
		self._request("/desk/quotation")  # a desk link they were sent still opens
		redirect_light_users()

	def test_the_apps_bare_address_opens_its_home(self):
		"""BUG-3: a refresh of /desk/smart-power showed «غير مسموح» to users, «غير موجود» to the admin."""
		home = frappe.get_hooks("app_home")[-1]
		for user in ("Administrator", make_user("sp.app.root@example.com", ("customer_followup",))):
			frappe.set_user(user)
			frappe.session.data.user_type = "System User"
			for path in ("/desk/smart-power", "/app/smart-power/"):
				self._request(path)
				with self.assertRaises(RequestRedirect, msg=f"{user} {path}") as ctx:
					redirect_light_users()
				self.assertTrue(ctx.exception.new_url.endswith(home), path)
		self._request(home)  # the home itself is left alone
		redirect_light_users()

	def test_an_office_user_on_full_keeps_the_desk(self):
		user = make_user("sp.full.office@example.com", ("customer_followup",))
		frappe.db.set_value("User", user, "sp_entry_mode", "Full")
		frappe.set_user(user)
		frappe.session.data.user_type = "System User"
		self._request("/app/home")
		redirect_light_users()

	def test_home_page_hook_points_drivers_to_the_field_page(self):
		home = frappe.get_hooks("role_home_page")
		self.assertEqual(home[role("driver")][-1], "sp-field")
		self.assertEqual(home[BY_KEY["winch_operator"].role_name][-1], "sp-field")
