"""«عروض الأسعار», the quotes by year and month, and each quote's files (Eng. Mohamed, 24-12-2026)."""

import json
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from smart_power.sp_core import library as lib
from smart_power.sp_sales import case_archive, quotes_register
from smart_power.sp_sales.board import intends_to_proceed
from smart_power.sp_sales.followup import mark_lost
from smart_power.sp_sales.quotation import new_version
from smart_power.tests.test_quotation_case import case_for_test_customer, quote_for
from smart_power.tests.test_quote_send import blank_pdf
from smart_power.tests.utils import make_user


def page_of(content: bytes, kind: str) -> bytes:
	"""A small PDF or picture that holds the content."""
	import io

	from PIL import Image
	from pypdf import PdfWriter

	stream = io.BytesIO()
	if kind == "jpg":
		Image.new("RGB", (8, 8)).save(stream, "JPEG", comment=content)
		return stream.getvalue()
	writer = PdfWriter()
	writer.add_blank_page(width=72, height=72)
	writer.add_metadata({"/Title": content.hex()})
	writer.write(stream)
	return stream.getvalue()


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

	def waiting(self) -> set:
		"""The open quotes of all the years."""
		data = quotes_register.register(waiting=1)
		return {q["name"] for m in data["months"] for q in m["quotes"]}

	def upload(self, name: str, content: bytes) -> str:
		if name.endswith(
			(".pdf", ".jpg")
		):  # the upload reads these: a real one, the same for the same content
			content = page_of(content, name.rsplit(".", 1)[-1])
		doc = {"doctype": "File", "file_name": name, "content": content, "is_private": 1}
		return frappe.get_doc(doc).insert(ignore_permissions=True).file_url

	def test_the_years_and_the_months_newest_first(self):
		old, march, may = self.quote("2024-05-10"), self.quote("2025-03-10"), self.quote("2025-05-20")
		self.quote()  # today's: 2025 is not the last year
		data = quotes_register.register(year=2025)
		years = data["years"]
		self.assertEqual(years, sorted(years, reverse=True))
		self.assertEqual(data["year"], 2025)
		self.assertLessEqual({2024, 2025}, set(years))
		months = [m["month"] for m in data["months"]]
		self.assertEqual(months, sorted(months, reverse=True))
		shown = self.places(year=2025)
		self.assertEqual((shown[march.name], shown[may.name]), ((2025, 3), (2025, 5)))
		self.assertNotIn(old.name, shown)

	def test_the_years_are_the_one_division_each_with_its_counts(self):
		"""Eng. Mohamed, 28-12-2026: the open ones are in their months, not in a place of their own."""
		none = {"quotes": 0, "open": 0, "late": 0, "requests": 0}
		before = quotes_register.register()["counts"].get(2024, none)
		now, old, refused = self.quote(), self.quote("2024-05-10"), self.quote("2024-05-11")
		mark_lost(refused.sp_case, "Lost Reason-REFUSED", "price")
		data = quotes_register.register()
		self.assertEqual(data["year"], data["years"][0])
		self.assertIn(now.name, self.places())
		self.assertNotIn(old.name, self.places())
		counts = data["counts"][2024]
		self.assertEqual((counts["quotes"] - before["quotes"], counts["open"] - before["open"]), (2, 1))
		self.assertEqual(counts, quotes_register.register(year=2024)["counts"][2024])
		self.assertLessEqual({now.name, old.name}, self.waiting())
		self.assertNotIn(refused.name, self.waiting())
		# the closed one is in its own year, with the open one
		self.assertLessEqual({old.name, refused.name}, set(self.places(year=2024)))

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

	def test_whoever_made_the_quote_adds_its_folder_each_file_of_its_day(self):
		"""Eng. Mohamed, 26-12-2026: the customer's folder of the device is uploaded with the quote. They
		opened the request, and a colleague makes its quotes."""
		doc = self.quote()
		uploader = make_user("sp.qr.uploader@example.com", ("quote_creator",))
		frappe.db.set_value("SP Case", doc.sp_case, "requested_by", uploader)
		frappe.db.set_value("Quotation", doc.name, "sp_quote_creator", uploader)
		frappe.set_user(uploader)
		tag = frappe.generate_hash(length=8)
		url = self.upload(f"photo {tag}.jpg", tag.encode())
		(kept,) = quotes_register.add_files(doc.name, json.dumps([url]), doc_date="2026-11-03")
		frappe.set_user("Administrator")
		self.assertEqual(str(frappe.db.get_value(lib.FILE, kept, "doc_date")), "2026-11-03")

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
			("Sent", 1, "2025-07-05"),  # the version sent
			("Follow-up", 1, "2025-07-07"),
			("Follow-up", 2, "2025-07-09"),
			("Lost", 0, "2025-07-20"),
		]
		months = quotes_register.register(year=2025)["months"]
		row = next(q for m in months for q in m["quotes"] if q["name"] == doc.name)
		for events in (row["events"], quotes_register.quote(doc.name)["events"]):
			self.assertEqual([(e["event"], e["number"], e["date"]) for e in events], wanted)

	def test_a_closed_quote_leaves_the_open_ones_and_stays_in_its_month(self):
		closed, still_open = self.quote("2025-09-10"), self.quote("2025-09-02")
		frappe.set_user(self.creator)
		mark_lost(closed.sp_case, "Lost Reason-REFUSED", "price")  # its creator closes it too
		frappe.set_user("Administrator")
		waiting = self.waiting()
		self.assertIn(still_open.name, waiting)
		self.assertNotIn(closed.name, waiting)
		month = next(m for m in quotes_register.register(year=2025)["months"] if m["month"] == 9)
		names = [q["name"] for q in month["quotes"]]
		# open and closed together, by their day, the newest first
		self.assertLess(names.index(closed.name), names.index(still_open.name))
		seen = quotes_register.quote(closed.name)
		self.assertEqual((seen["step"], seen["refused"]["note"]), ("Lost", "price"))
		self.assertFalse(seen["can_close"])
		# only the admin opens it again
		frappe.set_user(self.creator)
		with self.assertRaises(frappe.PermissionError):
			quotes_register.reopen(closed.name)
		frappe.set_user("Administrator")
		quotes_register.reopen(closed.name)
		self.assertIn(closed.name, self.waiting())

	def requests(self, **kw) -> list:
		months = quotes_register.register(**kw)["months"]
		return [r for m in months for r in m["requests"]]

	def test_a_request_is_in_its_month_until_its_quote_is_made(self):
		requests = lambda **kw: [r["name"] for r in self.requests(**kw)]  # noqa: E731
		case = case_for_test_customer(follow_up_owner=self.owner, quote_creator=self.creator)
		frappe.set_user(self.creator)
		self.assertIn(case.name, requests())
		self.assertEqual(requests(search=case.name), [case.name])
		self.assertNotIn(case.name, requests(search="no such customer"))
		frappe.set_user("Administrator")
		doc = quote_for(case)
		frappe.set_user(self.creator)
		self.assertNotIn(case.name, requests())
		self.assertIn(doc.name, self.waiting())  # one row for the customer, not two
		self.assertTrue(quotes_register.quote(doc.name)["can_ask"])

	def test_a_row_says_who_opened_the_request_and_who_made_the_quote(self):
		"""Eng. Mohamed, 26-12-2026."""
		name = frappe.utils.get_fullname
		case = case_for_test_customer(follow_up_owner=self.owner, quote_creator=self.creator)
		frappe.db.set_value("SP Case", case.name, "requested_by", self.owner)
		frappe.set_user(self.creator)
		request = next(r for r in self.requests() if r["name"] == case.name)
		self.assertEqual(
			(request["requested_by_name"], request["taken_by"]), (name(self.owner), name(self.creator))
		)
		self.assertNotIn("owner", request)
		frappe.set_user("Administrator")
		quote_for(case)
		rows = [q for m in quotes_register.register(search=case.name)["months"] for q in m["quotes"]]
		self.assertEqual((rows[0]["opener"], rows[0]["creator"]), (name(self.owner), name(self.creator)))
		# no requester written: whoever entered it
		frappe.db.set_value("SP Case", case.name, {"requested_by": None, "owner": self.creator})
		self.assertEqual(quotes_register.quote(rows[0]["name"])["opener"], name(self.creator))

	def test_the_steps_of_a_quote(self):
		doc = self.quote()
		step = lambda: quotes_register.quote(doc.name)["step"]  # noqa: E731
		self.assertEqual(step(), "Making")
		frappe.set_user(self.owner)
		with self.assertRaises(frappe.PermissionError):
			quotes_register.finish(doc.name)
		frappe.set_user(self.creator)
		quotes_register.finish(doc.name)
		self.assertEqual(step(), "To Send")
		told = {"for_user": self.owner, "document_name": doc.sp_case}
		self.assertTrue(frappe.db.exists("Notification Log", told))
		frappe.set_user("Administrator")
		doc.reload()
		doc.submit()
		self.assertEqual(step(), "To Follow")
		call = {"doctype": "SP Call Log", "name": f"{doc.sp_case}-c", "case": doc.sp_case}
		frappe.get_doc({**call, "call_time": frappe.utils.now_datetime()}).db_insert()
		self.assertEqual(step(), "Followed")

	def test_a_quote_the_customer_has_is_marked_sent_before_it_is_done_here(self):
		"""Eng. Mohamed, 26-12-2026: by the admin, its maker and whoever follows it up, and no one else."""
		from smart_power.sp_quotes.quote_send import send_quote

		for user in ("Administrator", self.creator, self.owner):
			with self.subTest(user=user):
				frappe.set_user("Administrator")
				doc = self.quote()
				frappe.set_user(user)
				seen = quotes_register.quote(doc.name)
				self.assertEqual(
					(seen["step"], seen["can_send"], seen["can_mark_sent"]), ("Making", False, True)
				)
				with patch("frappe.get_print", return_value=blank_pdf()):
					send_quote(doc.name, channel="Sent outside")
				seen = quotes_register.quote(doc.name)
				self.assertEqual((seen["step"], seen["can_mark_sent"]), ("To Follow", False))
				self.assertTrue(seen["done"]["made"] and seen["done"]["sent"])
				# the request nobody took moved on with it, and stays its quote creator's
				case = frappe.db.get_value("SP Case", doc.sp_case, ["status", "quote_creator"])
				self.assertEqual(case, ("Sent to customer", self.creator))
		frappe.set_user("Administrator")
		doc = self.quote()
		other = make_user("sp.register.other@example.com", ("quote_creator",))
		frappe.set_user(other)
		with self.assertRaises(frappe.PermissionError):
			send_quote(doc.name, channel="Sent outside")

	def test_an_accepted_quote_is_closed_before_its_deposit(self):
		doc = self.quote()
		doc.submit()
		# the agreed quote is marked by whoever follows it up, not by its creator
		frappe.set_user(self.creator)
		self.assertFalse(quotes_register.quote(doc.name)["can_accept"])
		with self.assertRaises(frappe.PermissionError):
			intends_to_proceed(doc.sp_case, doc.name)
		frappe.set_user(self.owner)
		intends_to_proceed(doc.sp_case, doc.name)
		self.assertEqual(quotes_register.quote(doc.name)["step"], "Accepted")
		frappe.set_user("Administrator")
		self.assertNotIn(doc.name, self.waiting())

	def test_the_deposit_of_an_accepted_quote_is_recorded_once_then_confirmed(self):
		"""Eng. Mohamed, 28-12-2026: from «عروض الأسعار» itself, not from the request's own screen."""
		doc = self.quote()
		doc.submit()
		self.assertFalse(quotes_register.quote(doc.name)["can_deposit"])  # not accepted yet
		intends_to_proceed(doc.sp_case, doc.name)
		data = quotes_register.quote(doc.name)
		self.assertEqual((data["can_deposit"], data["deposit"]), (True, None))
		payment = frappe.get_doc(
			{"doctype": "SP Customer Payment", "case": doc.sp_case, "is_deposit": 1, "amount": 100}
		)
		payment.flags.ignore_validate = payment.flags.ignore_mandatory = True
		payment.insert()
		payment.db_set({"status": "Pending", "docstatus": 1})
		data = quotes_register.quote(doc.name)
		self.assertEqual((data["can_deposit"], data["deposit"]), (False, payment.name))
		frappe.set_user(self.owner)
		data = quotes_register.quote(doc.name)
		self.assertEqual((data["can_deposit"], data["deposit"]), (False, None))  # the admin confirms
		self.assertTrue(data["deposit_waits"])

	def test_a_closed_quote_still_opens_to_everyone_who_could_open_it(self):
		"""Eng. Mohamed, 24-12-2026: closing ends the work, not the reading. Refused, accepted or in
		the projects, whoever saw the quote and its files sees them still, each by their own rights."""
		doc = self.quote("2025-09-10")
		frappe.set_user(self.creator)
		urls = [self.upload(f"history {doc.name}.{kind}", kind.encode()) for kind in ("xlsx", "pdf", "jpg")]
		quotes_register.add_files(doc.name, json.dumps(urls))

		def seen(user):
			frappe.set_user(user)
			shown = quotes_register.quote(doc.name)
			listed = doc.name in self.places(year=2025) and doc.name in self.places(search=doc.name)
			files = sorted((f["title"], f["type"]) for f in shown["files"])
			frappe.set_user("Administrator")
			return listed, files, len(shown["versions"])

		users = (self.creator, self.owner, "Administrator")
		before = {user: seen(user) for user in users}
		self.assertTrue(all(listed and files for listed, files, _versions in before.values()))
		for values in (
			{"status": "Lost"},
			{"status": "Draft", "intends_to_proceed_on": frappe.utils.now_datetime()},
			{"status": "Won"},
		):
			frappe.db.set_value("SP Case", doc.sp_case, values)
			case_archive.folder_of(frappe.get_doc("SP Case", doc.sp_case))  # a won case's folder moves
			for user in users:
				with self.subTest(user=user, **values):
					self.assertEqual(seen(user), before[user])

	def test_a_change_after_the_sending_goes_round_again(self):
		"""Eng. Mohamed, 24-12-2026: changed, sent and followed up, like the first quote."""
		doc = self.quote()
		doc.submit()
		frappe.db.set_value("SP Case", doc.sp_case, {"status": "Sent to customer"})
		frappe.set_user(self.owner)
		with self.assertRaises(frappe.MandatoryError):
			quotes_register.ask_change(doc.name, " ")
		quotes_register.ask_change(doc.name, "a bigger pump")
		seen = quotes_register.quote(doc.name)
		self.assertEqual((seen["step"], seen["now"]["stage"]), ("Revising", "Revision"))
		self.assertFalse(seen["done"]["made"])
		self.assertIn("Revision", [e["event"] for e in seen["events"]])
		self.assertFalse(seen["can_change"])  # asked for already

		frappe.set_user(self.creator)
		self.assertTrue(quotes_register.quote(doc.name)["can_version"])
		second = new_version(doc.name)
		seen = quotes_register.quote(second)
		self.assertEqual((seen["step"], seen["version"], seen["can_finish"]), ("Revising", 2, True))
		self.assertFalse(quotes_register.quote(doc.name)["can_version"])  # it has its next one
		quotes_register.finish(second)
		seen = quotes_register.quote(second)
		self.assertEqual((seen["step"], seen["now"]["stage"]), ("To Send", "Send"))
		frappe.set_user("Administrator")
		frappe.get_doc("Quotation", second).submit()
		seen = quotes_register.quote(second)
		self.assertEqual((seen["step"], seen["now"]["stage"]), ("To Follow", "Follow-up"))

	def test_an_accepted_quote_may_be_changed_before_its_contract(self):
		doc = self.quote()
		doc.submit()
		frappe.db.set_value("SP Case", doc.sp_case, {"status": "Follow-up"})
		frappe.set_user(self.owner)
		intends_to_proceed(doc.sp_case, doc.name)
		quotes_register.ask_change(doc.name, "two more panels")
		frappe.set_user("Administrator")
		case = ["intends_to_proceed_on", "accepted_quotation"]
		self.assertEqual(frappe.db.get_value("SP Case", doc.sp_case, case), (None, None))
		self.assertFalse(frappe.db.get_value("Quotation", doc.name, "sp_is_approved"))
		self.assertIn(doc.name, self.waiting())  # with the open ones again
