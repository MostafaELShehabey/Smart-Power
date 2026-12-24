"""«سجل العروض», the quotes by year and month, and each quote's files (Eng. Mohamed, 24-12-2026)."""

import json

import frappe
from frappe.tests import IntegrationTestCase

from smart_power.sp_core import library as lib
from smart_power.sp_sales import case_archive, quotes_register
from smart_power.sp_sales.quotation import new_version
from smart_power.tests.test_quotation_case import case_for_test_customer, quote_for
from smart_power.tests.utils import make_user


class TestQuotesRegister(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.creator = make_user("sp.qr.creator@example.com", ("quote_creator",))
		cls.owner = make_user("sp.qr.owner@example.com", ("lead_intake", "customer_followup"))
		if not frappe.db.exists(lib.SECTION, {"local_folder": case_archive.ROOT_FOLDER}):
			frappe.get_doc(
				{
					"doctype": lib.SECTION,
					"section_name": "عروض الأسعار",
					"local_folder": case_archive.ROOT_FOLDER,
				}
			).insert(ignore_permissions=True)

	def tearDown(self):
		frappe.set_user("Administrator")

	def quote(self, date: str | None = None):
		case = case_for_test_customer(follow_up_owner=self.owner, quote_creator=self.creator)
		doc = quote_for(case)
		if date:
			frappe.db.set_value("Quotation", doc.name, "transaction_date", date)
		return doc

	def places(self, **kw) -> dict:
		"""{quote: (year, month)} of what the register shows."""
		data = quotes_register.register(**kw)
		return {q["name"]: (m["year"], m["month"]) for m in data["months"] for q in m["quotes"]}

	def upload(self, name: str, content: bytes) -> str:
		doc = {"doctype": "File", "file_name": name, "content": content, "is_private": 1}
		return frappe.get_doc(doc).insert(ignore_permissions=True).file_url

	def test_the_years_and_the_months_newest_first(self):
		old, march, may = self.quote("2024-05-10"), self.quote("2025-03-10"), self.quote("2025-05-20")
		data = quotes_register.register(year=2025)
		years = [y["year"] for y in data["years"]]
		self.assertEqual(years, sorted(years, reverse=True))
		self.assertLessEqual({2024, 2025}, set(years))
		months = [m["month"] for m in data["months"]]
		self.assertEqual(months, sorted(months, reverse=True))
		shown = self.places(year=2025)
		self.assertEqual((shown[march.name], shown[may.name]), ((2025, 3), (2025, 5)))
		self.assertNotIn(old.name, shown)
		# no year asked for: the last one
		self.assertEqual(quotes_register.register()["year"], years[0])

	def test_a_new_version_stays_in_the_month_the_quote_was_opened_in(self):
		first = self.quote()
		first.submit()
		frappe.db.set_value("Quotation", first.name, "transaction_date", "2025-02-03")
		second = new_version(first.name)
		shown = self.places(year=2025)
		self.assertEqual(shown.get(second), (2025, 2))
		self.assertNotIn(first.name, shown)  # one row for the quote
		names = [v["name"] for v in quotes_register.quote(second)["versions"]]
		self.assertEqual(names, [second, first.name])

	def test_the_total_is_the_last_quotes(self):
		first = self.quote()
		first.submit()
		second = new_version(first.name)
		for name, values in (
			(first.name, {"sp_is_approved": 1, "sp_is_latest": 1, "rounded_total": 100}),
			(second, {"sp_is_latest": 1, "rounded_total": 200}),
		):
			frappe.db.set_value("Quotation", name, values)
		rows = [q for m in quotes_register.register(search=first.sp_case)["months"] for q in m["quotes"]]
		self.assertEqual([(q["name"], q["total"]) for q in rows], [(second, 200)])

	def test_the_search_looks_in_every_year(self):
		old = self.quote("2024-05-10")
		self.assertEqual(self.places(search=old.name, year=2025), {old.name: (2024, 5)})

	def test_the_files_put_on_a_quote_open_each_to_who_may_see_it(self):
		doc = self.quote()
		tag = frappe.generate_hash(length=8)
		frappe.set_user(self.creator)
		for name in (f"تحليل {tag}.xlsx", f"تحليل {tag}.pdf"):
			url = self.upload(name, name.encode())
			quotes_register.add_files(doc.name, json.dumps([url]))
		seen = quotes_register.quote(doc.name)
		self.assertTrue(seen["can_add"])
		# a sheet and a PDF of one name are both kept
		self.assertEqual({f["type"] for f in seen["files"]}, {"xlsx", "pdf"})
		# whoever follows the customer up sees the PDF, not the sheet with the cost
		frappe.set_user(self.owner)
		self.assertEqual({f["type"] for f in quotes_register.quote(doc.name)["files"]}, {"pdf"})
		# the same file again is not kept twice
		frappe.set_user(self.creator)
		quotes_register.add_files(doc.name, json.dumps([self.upload(f"copy {tag}.pdf", name.encode())]))
		self.assertEqual(len(quotes_register.quote(doc.name)["files"]), 2)

	def test_a_sheet_attached_to_the_quote_is_not_shown_without_the_cost(self):
		doc = self.quote()
		attached = {"attached_to_doctype": "Quotation", "attached_to_name": doc.name, "is_private": 1}
		tag = frappe.generate_hash(length=8)
		file = {"doctype": "File", "file_name": f"{tag}.xlsx", "content": tag, **attached}
		frappe.get_doc(file).insert(ignore_permissions=True)
		frappe.set_user(self.creator)
		self.assertEqual([f["title"] for f in quotes_register.quote(doc.name)["files"]], [tag])
		frappe.set_user(self.owner)
		self.assertEqual(quotes_register.quote(doc.name)["files"], [])

	def test_only_the_quotes_people_add_files(self):
		doc = self.quote()
		other = make_user("sp.qr.other@example.com", ("quote_creator",))
		frappe.set_user(other)
		url = self.upload("x.pdf", b"x")
		with self.assertRaises(frappe.PermissionError):
			quotes_register.add_files(doc.name, json.dumps([url]))

	def test_the_days_of_a_quote_in_their_order(self):
		doc = self.quote("2025-07-01")
		case = doc.sp_case
		values = {"creation": "2025-06-28 10:00:00", "status": "Lost", "lost_on": "2025-07-20"}
		frappe.db.set_value("SP Case", case, values, update_modified=False)
		for name, day in (("b", "2025-07-09"), ("a", "2025-07-07")):
			call = {"doctype": "SP Call Log", "name": f"{case}-{name}", "case": case}
			frappe.get_doc({**call, "call_time": f"{day} 12:00:00"}).db_insert()
		sent = {"doctype": "SP Quote Send Log", "name": f"{case}-s", "case": case, "quotation": doc.name}
		frappe.get_doc({**sent, "sent_at": "2025-07-05 09:00:00"}).db_insert()
		wanted = [
			("Request", 0, "2025-06-28"),
			("Quote", 1, "2025-07-01"),
			("Sent", 0, "2025-07-05"),
			("Follow-up", 1, "2025-07-07"),
			("Follow-up", 2, "2025-07-09"),
			("Lost", 0, "2025-07-20"),
		]
		months = quotes_register.register(year=2025)["months"]
		row = next(q for m in months for q in m["quotes"] if q["name"] == doc.name)
		for events in (row["events"], quotes_register.quote(doc.name)["events"]):
			self.assertEqual([(e["event"], e["number"], e["date"]) for e in events], wanted)
