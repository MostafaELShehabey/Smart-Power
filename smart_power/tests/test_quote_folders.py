"""قاعدة بيانات سمارت باور, «عروض الأسعار»: who sees which of a customer's files (22-12-2026)."""

import json

import frappe
from frappe.tests import IntegrationTestCase

from smart_power.sp_core import library as lib
from smart_power.sp_sales import case_archive
from smart_power.tests.test_library import uploaded
from smart_power.tests.utils import make_user

ANALYSIS, QUOTE, VIDEO = "price analysis", "quote", "station video"


class TestQuoteFolders(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.maha = make_user("sp.qf.maha@example.com", ("quote_creator",))  # made the quote
		cls.aya = make_user("sp.qf.aya@example.com", ("pricing_manager", "quote_creator"))
		cls.camelia = make_user("sp.qf.camelia@example.com", ("followup_all",))
		cls.hussein = make_user("sp.qf.hussein@example.com", ("showroom_sales",))  # follows it up
		cls.marketer = make_user("sp.qf.marketer@example.com", ("marketing_agent",))
		cls.mostafa = make_user("sp.qf.mostafa@example.com", ("installation_manager",))
		cls.gaber = make_user("sp.qf.gaber@example.com", ("main_store_keeper",))
		if not frappe.db.exists(lib.SECTION, {"local_folder": case_archive.ROOT_FOLDER}):
			root = {"section_name": "عروض الأسعار", "local_folder": case_archive.ROOT_FOLDER}
			frappe.get_doc({"doctype": lib.SECTION, **root}).insert(ignore_permissions=True)
		case = frappe.get_doc(
			{
				"doctype": "SP Case",
				"customer": "_Test Customer",
				"channel": "Call",
				"quote_creator": cls.maha,
				"follow_up_owner": cls.hussein,
			}
		).insert(ignore_permissions=True)
		cls.case = case.name
		cls.folder = case_archive.folder_of(case)
		for title, file_name in ((ANALYSIS, "analysis.xlsx"), (QUOTE, "quote.txt"), (VIDEO, "station.mp4")):
			url = uploaded(frappe.generate_hash().encode(), file_name).file_url
			lib.add(cls.folder, json.dumps([url]), title=title)

	def tearDown(self):
		frappe.set_user("Administrator")

	def seen(self, user):
		frappe.set_user(user)
		try:
			return sorted(r["title"] for r in lib.files(self.folder))
		except frappe.PermissionError:
			return []
		finally:
			frappe.set_user("Administrator")

	def test_each_one_sees_the_files_of_the_customer_eng_mohamed_gave_them(self):
		self.assertEqual(frappe.db.get_value(lib.SECTION, self.folder, "case"), self.case)
		every = sorted((ANALYSIS, QUOTE, VIDEO))
		self.assertEqual(self.seen("Administrator"), every)
		self.assertEqual(self.seen(self.maha), every)  # her own quote: all of it
		self.assertEqual(self.seen(self.aya), sorted((QUOTE, VIDEO)))  # all but the cost
		self.assertEqual(self.seen(self.camelia), [QUOTE])  # the sale only
		self.assertEqual(self.seen(self.hussein), sorted((QUOTE, VIDEO)))  # the one he follows
		self.assertEqual(self.seen(self.marketer), [VIDEO])  # the photos and videos
		self.assertEqual(self.seen(self.mostafa), [])  # not won yet
		self.assertEqual(self.seen(self.gaber), [])
		cost = frappe.db.get_value(lib.FILE, {"section": self.folder, "title": ANALYSIS})
		self.assertEqual(frappe.db.get_value(lib.FILE, cost, "audience"), lib.COST)
		self.assertFalse(frappe.has_permission(lib.FILE, "read", doc=cost, user=self.camelia))
		frappe.set_user(self.camelia)  # the list too
		listed = frappe.get_list(lib.FILE, {"section": self.folder}, pluck="title")
		frappe.set_user("Administrator")
		self.assertEqual(listed, [QUOTE])

	def test_the_installations_see_a_won_case_and_upload_its_photos(self):
		frappe.db.set_value("SP Case", self.case, "status", "Won")
		self.assertEqual(self.seen(self.mostafa), sorted((QUOTE, VIDEO)))
		self.assertTrue(lib.can_upload(self.folder, self.mostafa))
		self.assertFalse(lib.can_upload(self.folder, self.hussein))
		frappe.db.set_value("SP Case", self.case, "status", "Follow-up")

	def test_a_quote_made_before_the_system_is_its_uploaders(self):
		root = frappe.db.get_value(lib.SECTION, {"local_folder": case_archive.ROOT_FOLDER})
		name = f"_2019 {frappe.generate_hash(length=6)}"
		section = {"doctype": lib.SECTION, "section_name": name, "parent_section": root}
		old = frappe.get_doc(section).insert(ignore_permissions=True)
		url = uploaded(frappe.generate_hash().encode(), "old analysis.xlsx").file_url
		lib.add(old.name, json.dumps([url]), title=ANALYSIS)
		frappe.set_user(self.aya)
		self.assertEqual([r["title"] for r in lib.files(old.name)], [])  # the cost of someone else's
		frappe.set_user(self.gaber)
		self.assertRaises(frappe.PermissionError, lib.files, old.name)
