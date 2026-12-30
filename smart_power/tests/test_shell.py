"""The app shell (SP-37): Smart Power's dock of module-group sidebars by role, "+ New", the counts."""

import frappe
from frappe.boot import get_module_sidebars
from frappe.desk.doctype.dock.dock import resolve_dock
from frappe.tests import IntegrationTestCase

from smart_power.shell import apply_to_boot, get_counts, get_new_menu
from smart_power.sp_core.setup.role_catalogue import PROFILES
from smart_power.tests.utils import make_user

GROUPS = (  # «الطلبات والعملاء» is in the quotes for whoever has them (shell.IN_MENU)
	"Smart Power",
	"Follow-up",
	"Quotes",
	"Stations",
	"Suppliers File",
	"Design and Pricing Tools",
	"Purchasing",
	"Inventory",
	"Winch",
	"Finance",
	"Reports",
	"Admin Studio",
)


def profile_keys(name: str) -> tuple:
	return next(p.keys for p in PROFILES if p.name == name)


def rail(user: str) -> dict:
	"""The Smart Power rail the user sees: each group they can open, with its items."""
	frappe.set_user(user)
	try:
		frappe.clear_cache(user=user)
		boot = frappe._dict(module_sidebars=get_module_sidebars(), dock=resolve_dock())
		apply_to_boot(boot)  # as the desk's boot does (boot_session)
		sidebars, dock = boot.module_sidebars, boot.dock.get("smart_power") or []
		return {
			row["link_to"]: [i["label"] for i in sidebars[row["link_to"]]["items"] if i.get("type") == "Link"]
			for row in dock
			if not row.get("hidden") and row.get("link_to") in sidebars
		}
	finally:
		frappe.set_user("Administrator")


class TestShell(IntegrationTestCase):
	def test_the_admin_sees_every_group(self):
		admin = make_user("sp.shell.admin@example.com", ("admin",))
		self.assertEqual(list(rail(admin)), list(GROUPS))

	def test_the_screens_not_used_now_are_hidden_from_everyone(self):
		# Eng. Mohamed, 24-12-2026: campaigns, importing leads and the media library
		unused = {"Campaigns", "Import Leads", "Media Library"}
		admin = make_user("sp.shell.admin@example.com", ("admin",))
		marketing = make_user("sp.shell.marketing@example.com", profile_keys("SP Marketing and Quotes"))
		# محمد حسين follows customers up: their file is in the quotes only (28-12-2026)
		hussein = make_user("sp.shell.hussein@example.com", profile_keys("SP Showroom and Winch"))
		for user in ("Administrator", admin, marketing, hussein):
			groups = rail(user)
			self.assertIn("Quotes", groups, user)
			self.assertNotIn("Requests & Customers", groups, user)  # the quotes have its work
		# whoever has no quotes menu keeps the customers, without a screen for the requests
		sales = make_user("sp.shell.sales@example.com", ("showroom_sales",))
		items = set(rail(sales)["Requests & Customers"])
		self.assertFalse({*unused, "Cases"} & items)
		self.assertIn("Customers", items)

	def test_the_store_keeper_sees_only_home_inventory_purchasing_and_his_tasks(self):
		# محمد جابر: main store keeper and installation technician
		jaber = make_user("sp.shell.jaber@example.com", profile_keys("SP Store and Installations"))
		groups = rail(jaber)
		self.assertEqual(set(groups), {"Smart Power", "Purchasing", "Inventory"})
		self.assertIn("My Tasks", groups["Smart Power"])
		self.assertIn("Receive Goods", groups["Purchasing"])

	def test_the_suppliers_have_their_own_menu(self):
		# Eng. Mohamed, 26-12-2026: apart from the purchase orders and the receipts
		admin = rail(make_user("sp.shell.admin@example.com", ("admin",)))
		self.assertEqual(admin["Suppliers File"], ["Suppliers", "Supplier Ledger"])
		self.assertFalse({"Suppliers", "Supplier Ledger"} & set(admin["Purchasing"]))

	def test_the_call_centre_has_no_admin_or_stock_groups(self):
		camelia = make_user("sp.shell.camelia@example.com", profile_keys("SP Call Center"))
		groups = rail(camelia)
		self.assertIn("Quotes", groups)  # the requests and the customers are there
		self.assertIn("Follow-up", groups)
		self.assertFalse({"Admin Studio", "Inventory", "Purchasing", "Finance"} & set(groups))

	def test_the_projects_are_one_screen(self):
		# Eng. Mohamed, 30-12-2026: named as its menu, so the menu opens it with nothing under it
		for key, roles in (
			("admin", ("admin",)),
			("aya", profile_keys("SP Technical Office")),
			("amira", profile_keys("SP Projects Manager")),
		):
			user = make_user(f"sp.shell.{key}@example.com", roles)
			self.assertEqual(rail(user)["Stations"], ["Stations"], key)
			# hidden in Arabic too: the boot's labels are translated
			frappe.local.lang = "ar"
			try:
				self.assertEqual(rail(user)["Stations"], ["المشروعات"], key)
			finally:
				frappe.local.lang = "en"
		admin = make_user("sp.shell.admin@example.com", ("admin",))
		# who does not open the projects has no menu of them: the customer's file is in the quotes
		for key, profile in (("marketing", "SP Marketing and Quotes"), ("hussein", "SP Showroom and Winch")):
			user = make_user(f"sp.shell.{key}@example.com", profile_keys(profile))
			self.assertNotIn("Stations", rail(user), key)
		# the late payments of all the customers: a tab of «المهام والمتابعة»
		self.assertIn("Collections", rail(admin)["Follow-up"])

	def test_the_design_tools_show_to_the_quote_creator_only(self):
		# T1 design tools (SP-65): the follow-up lead sees the quotes, not the tools
		creator = make_user("sp.shell.creator@example.com", ("quote_creator",))
		self.assertIn("Design Tools", rail(creator)["Design and Pricing Tools"])
		# SP-183: admin only
		self.assertNotIn("Template Calibration", rail(creator)["Design and Pricing Tools"])
		lead = make_user("sp.shell.lead@example.com", ("followup_all",))
		self.assertNotIn("Design Tools", rail(lead).get("Design and Pricing Tools", []))

	def test_the_quotes_menu_holds_the_quotes_only(self):
		# Eng. Mohamed, 24-12-2026: the tools have their own menu, and the quotes open by year and month
		admin = make_user("sp.shell.admin@example.com", ("admin",))
		groups = rail(admin)
		# one screen, named as its menu: the menu opens it with nothing under it (sp_shell.js)
		self.assertEqual(groups["Quotes"], ["Quotes"])
		frappe.local.lang = "ar"
		try:
			arabic = rail(admin)["Quotes"]
		finally:
			frappe.local.lang = "en"
		self.assertEqual(arabic, ["عروض الأسعار"])
		self.assertIn("Chassis Calculator", groups["Design and Pricing Tools"])

	def test_our_screens_open_in_our_menus(self):
		# Eng. Mohamed, 24-12-2026: the quotes opened with ERPNext's menus in place of ours
		admin = make_user("sp.shell.admin@example.com", ("admin",))
		frappe.set_user(admin)
		try:
			boot = frappe._dict(
				module_sidebars=get_module_sidebars(),
				dock=resolve_dock(),
				canonical_shell={
					"DocType": {"Quotation": "Selling", "Customer": "Selling", "Account": "Accounts"},
					"Page": {"sp-library": "Smart Power"},
				},
			)
			apply_to_boot(boot)
		finally:
			frappe.set_user("Administrator")
		doctypes = boot.canonical_shell["DocType"]
		self.assertEqual(doctypes["Quotation"], "Quotes")
		self.assertEqual(doctypes["Customer"], "Quotes")
		self.assertEqual(doctypes["Account"], "Accounts")  # none of our menus lists it
		self.assertEqual(boot.canonical_shell["Page"]["sp-library"], "Smart Power")


class TestNewMenuAndCounts(IntegrationTestCase):
	def menu(self, user):
		frappe.set_user(user)
		try:
			return [a["key"] for a in get_new_menu()]
		finally:
			frappe.set_user("Administrator")

	def test_new_offers_only_what_the_user_may_start(self):
		# محمد حسين: showroom and winch (showroom sale and winch booking join when built)
		hussein = make_user("sp.shell.hussein@example.com", profile_keys("SP Showroom and Winch"))
		keys = self.menu(hussein)
		self.assertIn("quote_request", keys)
		self.assertIn("payment", keys)
		self.assertNotIn("purchase_order", keys)
		jaber = make_user("sp.shell.jaber@example.com", profile_keys("SP Store and Installations"))
		self.assertFalse({"quote_request", "payment", "purchase_order"} & set(self.menu(jaber)))
		amira = make_user("sp.shell.amira@example.com", profile_keys("SP Projects Manager"))
		self.assertIn("purchase_order", self.menu(amira))

	def test_the_dock_may_call_new_and_the_counts(self):
		# sp_shell.js calls both over HTTP; the matrix's preview helper stays server-side
		from smart_power.shell import new_actions_for_roles

		self.assertIn(get_new_menu, frappe.whitelisted)
		self.assertIn(get_counts, frappe.whitelisted)
		self.assertNotIn(new_actions_for_roles, frappe.whitelisted)

	def test_the_counts_follow_the_inbox(self):
		from smart_power.sp_core.inbox import create_task

		aya = make_user("sp.shell.aya@example.com", ("quote_creator",))
		frappe.set_user(aya)
		before = get_counts()["tasks"]
		frappe.set_user("Administrator")
		create_task("Other", "User", aya, aya, "مهمة للعدّاد")
		frappe.set_user(aya)
		self.assertEqual(get_counts()["tasks"], before + 1)
		frappe.set_user("Administrator")

	def test_a_new_task_is_pushed_to_its_assignee_at_once(self):
		# the dock's count and the open inbox listen to this (realtime needs socket.io, not up in tests)
		from unittest.mock import patch

		from smart_power.sp_core.inbox import REALTIME_EVENT, create_task

		aya = make_user("sp.shell.aya@example.com", ("quote_creator",))
		with patch("frappe.publish_realtime") as push:
			create_task("Other", "User", "Guest", aya, "مهمة تُدفع فورًا")
		self.assertTrue(
			any(c.args[0] == REALTIME_EVENT and c.kwargs.get("user") == aya for c in push.call_args_list)
		)


class TestFreshAssets(IntegrationTestCase):
	def test_the_apps_scripts_and_styles_carry_a_stamp_of_their_content(self):
		"""A deploy changed sp_shell.js and the browsers kept the old one for a year (20-12-2026)."""
		from smart_power.assets import fresh

		path = "/assets/smart_power/js/sp_shell.js"
		self.assertRegex(fresh(path), r"^/assets/smart_power/js/sp_shell\.js\?v=[0-9a-f]{8}$")
		self.assertEqual(fresh(path), fresh(path))  # the same file keeps its address
		self.assertNotEqual(fresh(path).split("?")[1], fresh("/assets/smart_power/js/sp_ui.js").split("?")[1])
		missing = "/assets/smart_power/js/not-there.js"
		self.assertEqual(fresh(missing), missing)
		for hook in ("app_include_js", "app_include_css", "web_include_js", "web_include_css"):
			own = [p for p in frappe.get_hooks(hook) if p.startswith("/assets/smart_power/")]
			self.assertTrue(own and all("?v=" in p for p in own), hook)
