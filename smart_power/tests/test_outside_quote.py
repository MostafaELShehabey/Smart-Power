"""A quote made outside the system, from its price analysis sheet and the customer's PDF
(Eng. Mohamed, 24-12-2026)."""

import io
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt, getdate, today

from smart_power.sp_core import library as lib
from smart_power.sp_core.services.lists import by_code
from smart_power.sp_quotes import outside_quote, outside_sheet
from smart_power.sp_quotes.quote_send import send_quote
from smart_power.sp_sales import case_archive
from smart_power.sp_sales.quotation import new_version
from smart_power.tests.test_case_archive import stand_in_pdf
from smart_power.tests.utils import load_erpnext_test_data, make_customer, make_user, set_setting

load_erpnext_test_data()

ITEM, MOBILE = "_Test Item", "01098765001"
HEAD = [
	"م",
	"البند",
	"الوحدة",
	"الكمية",
	"سعر التكلفة",
	"إجمالي التكلفة",
	"سعر البيع",
	"إجمالي البيع",
	"الربح",
]
PUMP_SHEET = [
	["تحليل سعر – أ/ عميل التجربة – طلمبة 40 حصان"],  # noqa: RUF001
	["اسم العميل", "السيد / عميل التجربة", None, "رقم الموبايل", 1098765001],
	["الموقع: الداخلة | التاريخ: 20-12-2026"],
	HEAD,
	[None, "أولًا: محطة الطاقة الشمسية"],
	[1, ITEM, "عدد", 2, 100, 200, 150, 300, 100],
	[2, "شاسيهات ثابتة", "ك.وات", 42.9, 1300, 55770, 1460, 62630, 6860],
	[3, "أعمال الكهرباء", "عدد", 1, 500, 500, 700, 700, 200],
	["3-1", "لوحة تجميع", "عدد", 1, 500, 500, 700, 700, 200],
	[None, "إجمالي محطة الطاقة الشمسية", None, None, None, 56470, None, 63630, 7160],
	[None, "ثانيًا: الموتور والطلمبة"],
	[1, "موتور تجربة", "عدد", 1, 1000, 1000, 1200, 1200, 200],
	[None, "إجمالي الموتور والطلمبة", None, None, None, 1000, None, 1200, 200],
	[None, "الإجمالي الكلي للعرض", None, None, None, 57470, None, 64830, 7360],
	[None, "سعر الكيلووات للمحطة", None, None, None, None, None, 1480],
	[None, "عرض بديل: موتور تجربة بالكامل", "عدد", 1, 1500, 1500, 1800, 1800, 300],
	[None, "الإجمالي الكلي في حالة الموتور البديل", None, None, None, 57970, None, 65430, 7460],
]
TOTAL, COST = 64830, 57470


def workbook(rows, name="تحليل السعر") -> bytes:
	from openpyxl import Workbook

	book = Workbook()
	book.active.title = name
	for row in rows:
		book.active.append(row)
	stream = io.BytesIO()
	book.save(stream)
	return stream.getvalue()


class TestOutsideSheet(IntegrationTestCase):
	def read(self, rows):
		return outside_sheet.read_book(workbook(rows))["tables"]

	def test_the_lines_the_total_and_what_is_outside_it(self):
		(table,) = self.read(PUMP_SHEET)
		self.assertEqual(len(table["lines"]), 4)  # 3-1 is a part of line 3
		self.assertEqual((table["total"], table["printed_total"], table["cost"]), (TOTAL, TOTAL, COST))
		self.assertEqual([line["item_name"] for line in table["alternatives"]], ["موتور تجربة بالكامل"])
		self.assertEqual(
			[line["section"] for line in table["lines"]],
			[outside_sheet.ENERGY] * 3 + [outside_sheet.PUMP],
		)

	def test_the_customer(self):
		(table,) = self.read(PUMP_SHEET)
		self.assertEqual(
			table["header"],
			{
				"customer_name": "عميل التجربة",
				"mobile": "1098765001",
				"location": "الداخلة",
				"date": "20-12-2026",
			},
		)

	def test_a_sum_that_moves_the_total_is_counted(self):
		rows = [HEAD, [1, "خلايا", "وات", 10, 8, 80, 10, 100], [None, "تعديل السعر", *[None] * 5, -5]]
		(table,) = self.read([*rows, [None, "الإجمالي", *[None] * 5, 95]])
		self.assertEqual((table["total"], table["printed_total"]), (95, 95))

	def test_a_second_part_numbered_from_one_leaves_its_own_sum(self):
		"""The older sheets: two parts under one heading, and the last sum, with no word, is the
		second part's alone."""
		rows = [HEAD, [1, "خلايا", "وات", 10, 8, 80, 10, 100], [1, "موتور", "عدد", 1, 40, 40, 50, 50]]
		(table,) = self.read([*rows, [*[None] * 7, 50]])
		self.assertEqual((table["total"], table["printed_total"]), (150, None))

	def test_a_line_with_an_excel_error_is_said(self):
		rows = [
			HEAD,
			[1, "خلايا", "وات", 10, 8, 80, 10, 100],
			[2, "حبل", "متر", 5, "#N/A", "#N/A", "#N/A", "#N/A"],
		]
		(table,) = self.read(rows)
		self.assertEqual((table["total"], table["broken"]), (100, ["حبل"]))
		self.assertTrue(outside_quote.total_of(table, None)["differs"])

	def test_a_sheet_with_no_sale_price_is_not_guessed(self):
		self.assertEqual(self.read([["البند", "الكمية", "سعر التكلفة"], ["فك المحطة", 1, 500]]), [])
		with self.assertRaises(outside_sheet.UnreadableSheet):
			outside_sheet.read_book(b"not a workbook")


class TestOutsideQuote(IntegrationTestCase):
	def setUp(self):
		for patcher in (
			patch("frappe.utils.pdf.get_chrome_pdf", side_effect=stand_in_pdf),
			patch.object(outside_quote, "pdf_numbers", return_value={float(TOTAL)}),
		):
			patcher.start()
			self.addCleanup(patcher.stop)
		self.addCleanup(frappe.set_user, "Administrator")
		set_setting(followup_delay_days=2)
		if not frappe.db.exists(lib.SECTION, {"local_folder": case_archive.ROOT_FOLDER}):
			frappe.get_doc(
				{
					"doctype": lib.SECTION,
					"section_name": "عروض الأسعار",
					"local_folder": case_archive.ROOT_FOLDER,
				}
			).insert(ignore_permissions=True)
		self.creator = make_user("sp.outside.creator@example.com", ("quote_creator",))
		self.owner = make_user("sp.outside.owner@example.com", ("customer_followup",))

	def upload(self, name: str, content: bytes) -> str:
		# a name of its own: the same bytes uploaded twice are one file on the disk
		doc = {"doctype": "File", "file_name": name, "content": content, "is_private": 1}
		return frappe.get_doc(doc).insert(ignore_permissions=True).file_url

	def files(self, rows=PUMP_SHEET) -> dict:
		tag = frappe.generate_hash(length=6)
		return {
			"sheet": self.upload(f"تحليل سعر {tag}.xlsx", workbook([*rows, [tag]])),
			"pdf": self.upload(f"عرض سعر {tag}.pdf", stand_in_pdf()),
		}

	def data(self, **kw) -> dict:
		return {
			"choice": 0,
			"items": {"0": ITEM},
			"customer_name": "عميل التجربة",
			"mobile": MOBILE,
			"date": add_days(today(), -3),
			"system_type": by_code("System Type", "PUMP"),
			"scope": outside_quote.SUPPLY_INSTALL,
			"follow_up_owner": self.owner,
			**kw,
		}

	def create(self, **kw):
		frappe.set_user(self.creator)
		made = outside_quote.create(**self.files(), data=self.data(**kw))
		frappe.set_user("Administrator")
		return frappe.get_doc("Quotation", made["quotation"]), made

	def test_the_draft_has_the_sheets_lines_cost_and_total(self):
		doc, made = self.create()
		self.assertEqual(doc.docstatus, 0)
		self.assertEqual(flt(doc.grand_total), TOTAL)
		self.assertEqual(flt(doc.sp_total_cost), COST)
		self.assertEqual(doc.items[0].item_code, ITEM)
		chassis = doc.items[1]  # 42.9 kW goes as one lump, its quantity in its text
		self.assertEqual((chassis.qty, chassis.rate), (1, 62630))
		self.assertIn("42.9", chassis.item_name)
		self.assertEqual(len(made["unlinked"]), 3)
		self.assertEqual([r.item_name for r in doc.sp_optional_lines], ["موتور تجربة بالكامل"])
		case = frappe.get_doc("SP Case", doc.sp_case)
		self.assertEqual((case.quote_creator, case.follow_up_owner), (self.creator, self.owner))

	def test_a_total_above_or_under_the_lines_is_kept_when_it_is_confirmed(self):
		for total in (TOTAL + 170, TOTAL - 830):
			with self.assertRaises(frappe.ValidationError):
				self.create(total=total)
			frappe.set_user("Administrator")
			doc, _made = self.create(total=total, confirmed=1)
			self.assertEqual(flt(doc.grand_total), total)

	def test_the_files_go_to_the_customers_folder_each_to_who_may_open_it(self):
		doc, _made = self.create()
		case = frappe.get_doc("SP Case", doc.sp_case)
		folder = case_archive.folder_of(case)
		for field in (outside_quote.SHEET_FIELD, outside_quote.PDF_FIELD):
			self.assertEqual(frappe.db.get_value(lib.FILE, doc.get(field), "section"), folder)
		seen = {}
		for user in (self.creator, self.owner):
			frappe.set_user(user)
			opened = frappe.get_doc("Quotation", doc.name)
			opened.set("__onload", frappe._dict())
			outside_quote.quote_onload(opened)
			seen[user] = set((opened.get("__onload") or {}).get("sp_outside_files") or {})
		self.assertEqual(seen[self.creator], {outside_quote.SHEET_FIELD, outside_quote.PDF_FIELD})
		self.assertEqual(seen[self.owner], {outside_quote.PDF_FIELD})  # the sheet has the cost

	def test_a_changed_sheet_is_the_next_version_and_the_first_stays(self):
		first, _made = self.create()
		second, _made = self.create(case=first.sp_case)
		self.assertEqual((second.sp_case, second.sp_version), (first.sp_case, 2))
		self.assertEqual((second.sp_root, second.sp_previous_version), (first.name, first.name))
		self.assertTrue(frappe.db.exists("Quotation", first.name))

	def test_an_uploaded_quote_is_made_and_waits_for_its_sending(self):
		"""Eng. Mohamed, 26-12-2026."""
		from smart_power.patches.outside_quotes_made import execute
		from smart_power.sp_sales import quotes_register

		doc, _made = self.create()
		for user in (self.creator, self.owner):  # both may send it
			frappe.set_user(user)
			seen = quotes_register.quote(doc.name)
			self.assertEqual(
				(seen["step"], seen["now"]["stage"], seen["can_send"]), ("To Send", "Send", True)
			)
			self.assertFalse(seen["can_finish"])
		frappe.set_user("Administrator")
		told = {"for_user": self.owner, "document_name": doc.sp_case}
		self.assertTrue(frappe.db.exists("Notification Log", told))
		# one uploaded before this
		frappe.db.set_value("Quotation", doc.name, "sp_ready_on", None)
		self.assertEqual(quotes_register.quote(doc.name)["step"], "Making")
		execute()
		self.assertEqual(quotes_register.quote(doc.name)["step"], "To Send")
		send_quote(doc.name, channel="Sent outside")
		seen = quotes_register.quote(doc.name)
		self.assertEqual((seen["step"], seen["can_send"]), ("To Follow", False))

	def test_its_maker_and_whoever_follows_up_each_send_it(self):
		"""Eng. Mohamed, 26-12-2026; the follower was let through, then stopped by the workflow."""
		for user in (self.creator, self.owner):
			with self.subTest(user=user):
				doc, _made = self.create()
				frappe.set_user(user)
				send_quote(doc.name, channel="Sent outside")
				frappe.set_user("Administrator")
				self.assertEqual(frappe.db.get_value("SP Case", doc.sp_case, "status"), "Sent to customer")

	def test_one_the_customer_has_already_is_only_confirmed(self):
		"""Eng. Mohamed, 26-12-2026: it went from his own WhatsApp before it was uploaded."""
		from smart_power.sp_sales import quotes_register

		doc, _made = self.create()
		frappe.set_user(self.owner)
		row = next(
			q
			for m in quotes_register.register(search=doc.name)["months"]
			for q in m["quotes"]
			if q["name"] == doc.name
		)
		self.assertTrue(row["can_send"])  # its buttons are in its row
		with self.assertRaises(frappe.ValidationError):
			send_quote(doc.name, channel="Sent outside", sent_on=add_days(today(), 1))
		day = add_days(today(), -2)
		send_quote(doc.name, channel="Sent outside", sent_on=day)
		seen = quotes_register.quote(doc.name)
		self.assertTrue(seen["done"]["sent"])
		self.assertFalse(seen["can_send"])
		self.assertIn(str(day), [e["date"] for e in seen["events"] if e["event"] == "Sent"])

	def test_no_rule_stops_recording_one_the_customer_has(self):
		"""Eng. Mohamed, 26-12-2026; sent from here, the rules still stop it."""
		doc, _made = self.create()
		error = frappe.ValidationError("stopped")
		with patch("smart_power.sp_quotes.price_age.check_before_send", side_effect=error):
			with self.assertRaises(frappe.ValidationError):
				send_quote(doc.name, channel="WhatsApp")
			send_quote(doc.name, channel="Sent outside")
		self.assertEqual(frappe.db.get_value("SP Case", doc.sp_case, "status"), "Sent to customer")

	def test_the_payment_terms_never_stop_it_and_may_be_picked(self):
		"""They are in the customer's PDF (Eng. Mohamed, 26-12-2026)."""
		frappe.flags.sp_check_payment_terms = True
		self.addCleanup(frappe.flags.pop, "sp_check_payment_terms", None)
		doc, _made = self.create()
		send_quote(doc.name, channel="Sent outside")
		terms = frappe.get_all("Payment Terms Template", pluck="name", limit=1)
		if not terms:
			self.skipTest("no payment terms")
		doc, _made = self.create()
		send_quote(doc.name, channel="Sent outside", payment_terms_template=terms[0])
		doc.reload()
		self.assertEqual((doc.docstatus, doc.payment_terms_template), (1, terms[0]))
		self.assertTrue(doc.payment_schedule)

	def test_whoever_uploads_a_quote_made_it(self):
		"""Eng. Mohamed, 26-12-2026: on a request another colleague has taken too."""
		first, _made = self.create()
		self.assertEqual(first.sp_quote_creator, self.creator)
		other = make_user("sp.outside.other@example.com", ("quote_creator",))
		frappe.db.set_value("SP Case", first.sp_case, "quote_creator", other)
		second, _made = self.create(case=first.sp_case)
		self.assertEqual(second.sp_quote_creator, self.creator)
		self.assertEqual(frappe.db.get_value("SP Case", first.sp_case, "quote_creator"), other)

	def test_whoever_opened_a_colleagues_request_uploads_its_quote_adds_its_folder_and_sends_it(self):
		"""The whole way of a quote uploaded on a request that a colleague has taken; whoever does not see
		the request does not upload on it."""
		from smart_power.sp_sales import quotes_register

		case = self.create()[0].sp_case  # the creator opened it
		other = make_user("sp.outside.other@example.com", ("quote_creator",))
		frappe.db.set_value("SP Case", case, "quote_creator", other)
		doc, _made = self.create(case=case)
		frappe.set_user(self.creator)
		tag = frappe.generate_hash(length=8)
		url = self.upload(f"ملاحظات {tag}.txt", tag.encode())
		self.assertEqual(len(quotes_register.add_files(doc.name, frappe.as_json([url]))), 1)
		self.assertTrue(quotes_register.quote(doc.name)["can_send"])
		send_quote(doc.name, channel="Sent outside")
		self.assertEqual(frappe.db.get_value("SP Case", case, "status"), "Sent to customer")
		frappe.set_user("Administrator")
		self.creator = make_user("sp.outside.stranger@example.com", ("quote_creator",))
		with self.assertRaises(frappe.PermissionError):
			self.create(case=case)

	def test_a_version_made_on_the_system_has_neither_file(self):
		doc, _made = self.create()
		copy = frappe.get_doc("Quotation", new_version(doc.name))
		self.assertFalse(copy.get(outside_quote.SHEET_FIELD) or copy.get(outside_quote.PDF_FIELD))

	def test_the_customer_gets_the_pdf_that_was_uploaded(self):
		doc, _made = self.create()
		with patch("frappe.get_print", side_effect=AssertionError("printed")):
			sent = send_quote(doc.name, channel="Sent outside")
		log = frappe.get_doc("SP Quote Send Log", sent["log"])
		self.assertEqual(log.channel, "Sent outside")
		content = lib._bytes(frappe.get_doc("File", log.file))
		self.assertEqual(content, outside_quote.customer_pdf(doc))
		doc.reload()
		self.assertEqual(getdate(doc.transaction_date), getdate(add_days(today(), -3)))

	def test_a_colleagues_customer_stays_theirs(self):
		customer = make_customer("01098765002")
		frappe.db.set_value("Customer", customer, "sp_owner_user", self.owner)
		doc, _made = self.create(mobile="01098765002", follow_up_owner=self.creator)
		self.assertEqual(frappe.db.get_value("SP Case", doc.sp_case, "follow_up_owner"), self.owner)

	def test_only_the_quote_creators_and_the_admin(self):
		frappe.set_user(self.owner)
		for call in (
			lambda: outside_quote.read("/a.xlsx", "/a.pdf"),
			lambda: outside_quote.customer_of(MOBILE),
			lambda: outside_quote.create("/a.xlsx", "/a.pdf", {}),
		):
			with self.assertRaises(frappe.PermissionError):
				call()

	def test_what_the_window_shows(self):
		frappe.set_user(self.creator)
		shown = outside_quote.read(**self.files())
		(choice,) = shown["choices"]
		self.assertEqual((choice["quote_total"], choice["in_pdf"], choice["differs"]), (TOTAL, True, False))
		self.assertEqual(choice["header"]["mobile"], MOBILE)
		self.assertEqual(choice["header"]["date"], "2026-12-20")
		self.assertEqual(shown["system_type"], by_code("System Type", "PUMP"))

	def test_the_agreed_quotes_files_are_marked_among_the_versions(self):
		quote, _made = self.create()
		frappe.db.set_value("Quotation", quote.name, {"docstatus": 1, "sp_is_approved": 1})
		section = frappe.db.get_value(lib.FILE, quote.sp_outside_pdf, "section")
		# a newer version of the same name takes its place, and it still shows
		frappe.db.set_value(lib.FILE, quote.sp_outside_pdf, "is_latest", 0)
		marked = {r["name"]: r["agreed"] for r in lib.files(section=section)}
		self.assertTrue(marked[quote.sp_outside_pdf])
		self.assertTrue(marked[quote.sp_outside_sheet])
		frappe.db.set_value("Quotation", quote.name, "sp_is_approved", 0)
		marked = {r["name"]: r["agreed"] for r in lib.files(section=section)}
		self.assertNotIn(quote.sp_outside_pdf, marked)
		self.assertFalse(marked[quote.sp_outside_sheet])


class TestProjectsFolder(IntegrationTestCase):
	def test_a_won_cases_folder_moves_to_the_projects_and_back(self):
		from smart_power.tests.utils import make_test_case

		if not frappe.db.exists(lib.SECTION, {"local_folder": case_archive.ROOT_FOLDER}):
			frappe.get_doc(
				{
					"doctype": lib.SECTION,
					"section_name": "عروض الأسعار",
					"local_folder": case_archive.ROOT_FOLDER,
				}
			).insert(ignore_permissions=True)
		case = frappe.get_doc("SP Case", make_test_case())
		folder = case_archive.folder_of(case)
		month = frappe.db.get_value(lib.SECTION, folder, "parent_section")
		case.db_set("status", "Won")
		self.assertEqual(case_archive.folder_of(case), folder)
		above, path = frappe.db.get_value(lib.SECTION, folder, ["parent_section", "local_folder"])
		self.assertEqual(frappe.db.get_value(lib.SECTION, above, "section_name"), case_archive.PROJECTS)
		self.assertTrue(path.startswith(f"{case_archive.ROOT_FOLDER}/{case_archive.PROJECTS}/"))
		case.db_set("status", "Follow-up")
		self.assertEqual(case_archive.folder_of(case), folder)
		self.assertEqual(frappe.db.get_value(lib.SECTION, folder, "parent_section"), month)
