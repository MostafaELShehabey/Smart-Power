"""The customer's file in the database: every case's quotes, files and history in «عروض الأسعار»
by year and month (Eng. Mohamed, 20-12-2026)."""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import getdate

from smart_power.sp_core import library as lib
from smart_power.sp_core.documents import seed_quote_template
from smart_power.sp_quotes.quote_send import send_quote
from smart_power.sp_sales import case_archive
from smart_power.tests.test_quote_send import blank_pdf
from smart_power.tests.utils import load_erpnext_test_data, make_quotation, make_user, set_setting

load_erpnext_test_data()


CASE_FILE_PAGE = 144  # points: another size than blank_pdf's page, so the two PDFs differ


def stand_in_pdf(*args, **kwargs):
	"""CI has no Chromium, so a blank page stands in for the case file's PDF. A real PDF: Frappe
	reads every .pdf it saves and refuses one it cannot read. Another one than the sent quote's
	stand-in: a folder keeps one copy of the same content."""
	import io

	from pypdf import PdfWriter

	writer = PdfWriter()
	writer.add_blank_page(width=CASE_FILE_PAGE, height=CASE_FILE_PAGE)
	stream = io.BytesIO()
	writer.write(stream)
	return stream.getvalue()


class TestCaseArchive(IntegrationTestCase):
	def setUp(self):
		if frappe.utils.get_assets_json() is None:
			patcher = patch("frappe.utils.get_assets_json", return_value={})
			patcher.start()
			self.addCleanup(patcher.stop)
		for patcher in (
			patch("frappe.get_print", return_value=blank_pdf()),
			patch("frappe.utils.pdf.get_chrome_pdf", side_effect=stand_in_pdf),
		):
			patcher.start()
			self.addCleanup(patcher.stop)
		seed_quote_template()
		set_setting(followup_delay_days=2, default_quote_print_format="SP Quotation")
		if not frappe.db.exists(lib.SECTION, {"local_folder": case_archive.ROOT_FOLDER}):
			frappe.get_doc(
				{
					"doctype": lib.SECTION,
					"section_name": "عروض الأسعار",
					"local_folder": case_archive.ROOT_FOLDER,
				}
			).insert(ignore_permissions=True)
		self.quote = make_quotation()
		self.case = frappe.get_doc("SP Case", self.quote.sp_case)

	def files(self, folder, kind=None):
		filters = {"section": folder, **({"kind": kind} if kind else {})}
		return frappe.get_all(lib.FILE, filters, ["title", "kind", "version"], order_by="creation asc")

	def test_a_send_puts_the_quote_and_the_case_file_in_the_year_and_month(self):
		send_quote(self.quote.name)
		folder = case_archive.folder_of(self.case)
		month = frappe.db.get_value(lib.SECTION, folder, "parent_section")
		year = frappe.db.get_value(lib.SECTION, month, "parent_section")
		opened = getdate(self.case.creation)
		self.assertEqual(
			[frappe.db.get_value(lib.SECTION, s, "section_name") for s in (year, month)],
			[str(opened.year), case_archive.MONTHS[opened.month - 1]],
		)
		self.assertIn(self.case.name, frappe.db.get_value(lib.SECTION, folder, "section_name"))
		sent = self.files(folder, case_archive.QUOTE_KIND)
		self.assertEqual(len(sent), 1)
		self.assertIn(self.quote.name, sent[0].title)
		self.assertEqual(len(self.files(folder, case_archive.CASE_FILE_KIND)), 1)

	def test_the_case_files_are_copied_once(self):
		frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "تحليل سعر.xlsx",
				"content": b"the price analysis " + frappe.generate_hash().encode(),
				"attached_to_doctype": "SP Case",
				"attached_to_name": self.case.name,
				"is_private": 1,
			}
		).insert(ignore_permissions=True)
		folder = case_archive.archive(self.case.name)
		case_archive.archive(self.case.name)
		self.assertEqual([f.title for f in self.files(folder, case_archive.PLAIN_KIND)], ["تحليل سعر"])

	def attach(self, file_name, content):
		return frappe.get_doc(
			{
				"doctype": "File",
				"file_name": file_name,
				"content": content,
				"attached_to_doctype": "SP Case",
				"attached_to_name": self.case.name,
				"is_private": 1,
			}
		).insert(ignore_permissions=True)

	def test_a_file_that_cannot_be_read_is_left_out_and_the_rest_goes_in(self):
		import os

		# names of their own: Frappe ends a file name another file has taken with a hash
		tag = frappe.generate_hash(length=6)
		gone = self.attach(f"ضاع {tag}.xlsx", b"deleted from the disk " + tag.encode())
		self.attach(f"مقايسة {tag}.xlsx", b"the bill of quantities " + tag.encode())
		os.remove(gone.get_full_path())
		folder = case_archive.archive(self.case.name)
		self.assertTrue(folder)
		self.assertEqual([f.title for f in self.files(folder, case_archive.PLAIN_KIND)], [f"مقايسة {tag}"])
		self.assertEqual(len(self.files(folder, case_archive.CASE_FILE_KIND)), 1)
		self.assertTrue(
			frappe.db.exists("Error Log", {"reference_doctype": "SP Case", "reference_name": self.case.name})
		)

	def test_a_photo_frappe_saves_again_is_copied_once(self):
		"""A JPEG that kept its EXIF (uploaded before the site strips it) is saved without it in the
		folder: its copy has other bytes than the photo, and is still found the next time."""
		import io

		from PIL import Image

		exif = Image.Exif()
		exif[0x010F] = "Maker"  # sp-allow-number: the EXIF tag of the camera's maker
		stream = io.BytesIO()
		Image.effect_noise((64, 48), 40).convert("RGB").save(stream, "JPEG", exif=exif)
		strip = "strip_exif_metadata_from_uploaded_images"
		with self.change_settings("System Settings", {strip: 0}):
			self.attach(f"الموقع {frappe.generate_hash(length=6)}.jpg", stream.getvalue())
		with self.change_settings("System Settings", {strip: 1}):
			folder = case_archive.archive(self.case.name)
			self.assertEqual(case_archive.archive(self.case.name), folder)
		self.assertEqual(len(self.files(folder, case_archive.PLAIN_KIND)), 1)

	def test_the_folder_stays_the_cases_when_the_customer_is_named_again(self):
		folder = case_archive.archive(self.case.name)
		frappe.db.set_value("SP Case", self.case.name, "customer_name", "الاسم بعد التصحيح")
		self.case.reload()
		self.assertEqual(case_archive.folder_of(self.case), folder)
		name, local = frappe.db.get_value(lib.SECTION, folder, ["section_name", "local_folder"])
		self.assertEqual(name, f"الاسم بعد التصحيح - {self.case.name}")
		self.assertTrue(local.endswith(name))
		self.assertEqual(case_archive.archive(self.case.name), folder)

	def test_the_case_file_is_printed_by_chromium(self):
		"""wkhtmltopdf is not installed on the servers: the case file was never written there."""
		from frappe.utils import pdf

		with patch("frappe.utils.pdf.get_pdf", side_effect=AssertionError("wkhtmltopdf")):
			folder = case_archive.archive(self.case.name)
		self.assertEqual(len(self.files(folder, case_archive.CASE_FILE_KIND)), 1)
		(args, kwargs) = pdf.get_chrome_pdf.call_args
		self.assertIn(self.case.name, args[1])  # the case file's page
		self.assertEqual(kwargs["pdf_generator"], "chrome")

	def test_the_case_file_has_every_version_with_its_cost_and_margin(self):
		html = case_archive.case_file_html(self.case)
		self.assertIn(self.quote.name, html)
		self.assertIn(frappe.utils.fmt_money(self.quote.grand_total), html)
		self.assertIn("%", html)
		self.assertIn('dir="rtl"', html)

	def test_the_customer_folder_is_seen_by_its_case_not_by_the_roles(self):
		"""Since 22-12-2026 (Eng. Mohamed) the case decides: its own quote creator sees the folder, another
		quote creator does not."""
		folder = case_archive.archive(self.case.name)
		self.assertEqual(frappe.db.get_value(lib.SECTION, folder, "case"), self.case.name)
		creator = make_user("sp.archive.creator@example.com", ("quote_creator",))
		other = make_user("sp.archive.other@example.com", ("quote_creator",))
		intake = make_user("sp.archive.intake@example.com", ("lead_intake",))
		self.case.db_set("quote_creator", creator)
		self.assertTrue(lib.rights(creator)[folder][0])
		self.assertFalse(lib.rights(other)[folder][0])
		self.assertFalse(lib.rights(intake)[folder][0])

	def test_a_case_won_or_lost_fills_its_folder(self):
		with patch.object(case_archive, "queue") as queued:
			self.case.reload()
			self.case.status = "Lost"
			case_archive.on_case_change(self.case)
		queued.assert_called_once_with(self.case.name)

	def test_the_project_opens_its_customer_folder(self):
		from smart_power.sp_stock import warehouses as wh

		wh.seed_warehouses("_Test Company")
		station = frappe.get_doc(
			{"doctype": "SP Station", "case": self.case.name, "company": "_Test Company"}
		).insert()
		folder = case_archive.project_folder(station.name)
		self.assertEqual(folder, case_archive.folder_of(self.case))
		# a case won before the folder existed: the button fills it first
		self.assertTrue(self.files(folder, case_archive.CASE_FILE_KIND))
