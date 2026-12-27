"""An Excel sheet and a Word document on the screen (Eng. Mohamed, 26-12-2026): not downloaded."""

import datetime
from io import BytesIO
from urllib.parse import quote

import frappe
from frappe.tests import IntegrationTestCase

from smart_power.sp_core.file_view import as_html, page_of, shown
from smart_power.tests.utils import make_user


def workbook(change=None) -> bytes:
	from openpyxl import Workbook

	book = Workbook()
	change and change(book, book.active)
	out = BytesIO()
	book.save(out)
	return out.getvalue()


class TestFileView(IntegrationTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")

	def test_numbers_and_dates_are_written_as_in_excel(self):
		accounting = '_-* #,##0.00_-;-* #,##0.00_-;_-* "-"??_-;_-@_-'
		for value, code, text in (
			(1234.5, "#,##0.00", "1,234.50"),
			(0.115, "0.0%", "11.5%"),
			(-5, "0;(0)", "(5)"),
			(1500, '#,##0 "ج.م"', "1,500 ج.م"),
			(12, "[$ج.م-C01] #,##0", "ج.م 12"),
			(2.5, "0.##", "2.5"),
			(2.0, "0.##", "2"),
			(7, "000", "007"),
			(0.1 + 0.2, "General", "0.3"),
			(5, accounting, "5.00"),
			(0, accounting, "-"),
			(-1234.5, "#,##0.00", "-1,234.50"),
			(True, "General", "TRUE"),
			(datetime.datetime(2026, 12, 26), "yyyy-mm-dd", "26-12-2026"),
			("نص", "@", "نص"),
		):
			with self.subTest(value=value, code=code):
				self.assertEqual(shown(value, code), text)

	def test_a_sheet_keeps_its_look(self):
		from openpyxl.drawing.image import Image
		from openpyxl.styles import Font, PatternFill
		from PIL import Image as Picture

		def fill(book, sheet):
			sheet.title = "تحليل السعر"
			sheet.sheet_view.rightToLeft = True
			sheet["A1"] = "<b>عنوان</b>"
			sheet["A1"].font = Font(bold=True, color="FFFFFFFF")
			sheet["A1"].fill = PatternFill("solid", fgColor="FF1F4678")
			sheet.merge_cells("A1:C1")
			sheet["A2"], sheet["B2"], sheet["A3"] = "مخفي", 5, "ظاهر"
			sheet.column_dimensions["B"].hidden = True
			sheet.row_dimensions[2].hidden = True
			picture = BytesIO()
			Picture.new("RGB", (8, 8)).save(picture, "PNG")
			sheet.add_image(Image(picture), "A3")
			book.create_sheet("بره").sheet_state = "hidden"
			book.active = 0

		page = page_of(workbook(fill), "xlsx")
		(sheet,) = page["sheets"]
		self.assertEqual((sheet["name"], sheet["rtl"], page["note"]), ("تحليل السعر", True, ""))
		self.assertIn("&lt;b&gt;عنوان&lt;/b&gt;", sheet["html"])
		self.assertIn('colspan="2"', sheet["html"])  # three merged, one of them hidden
		self.assertNotIn("مخفي", sheet["html"])
		self.assertIn("ظاهر", sheet["html"])
		for look in ("font-weight: bold", "color: #FFFFFF", "background: #1F4678", "data:image/png"):
			self.assertIn(look, sheet["html"])

	def test_a_formula_never_calculated_is_said(self):
		def fill(_book, sheet):
			sheet["A1"], sheet["A2"] = 2, "=A1*2"

		self.assertTrue(page_of(workbook(fill), "xlsx")["note"])

	def test_a_text_sheet_in_either_arabic(self):
		for encoding in ("utf-8", "cp1256"):
			(sheet,) = page_of("البند;السعر\nكابل;5".encode(encoding), "csv")["sheets"]  # noqa: RUF001
			self.assertIn("<td>كابل</td><td>5</td>", sheet["html"])
			self.assertTrue(sheet["rtl"])

	def test_only_who_may_download_it_sees_it(self):
		def upload(name, content):
			doc = {"doctype": "File", "file_name": name, "content": content, "is_private": 1}
			return frappe.get_doc(doc).insert(ignore_permissions=True).file_url

		url = upload(f"{frappe.generate_hash()}.xlsx", workbook(lambda b, s: s.append(["سعر", 5])))
		self.assertIn("سعر", as_html(f"{url}?fid=x")["sheets"][0]["html"])
		# a pressed link gives the address as the browser writes it: the letters and the spaces encoded
		arabic = upload(f"تحليل سعر {frappe.generate_hash()}.xlsx", workbook(lambda b, s: s.append(["كابل"])))
		self.assertNotEqual(quote(arabic), arabic)
		for path in (arabic, quote(arabic), f"{quote(arabic)}?fid=x"):
			self.assertIn("كابل", as_html(path)["sheets"][0]["html"])
		self.assertEqual(as_html(upload(f"{frappe.generate_hash()}.xlsx", b"damaged")), {})
		self.assertEqual(as_html(upload(f"{frappe.generate_hash()}.txt", b"text")), {})
		frappe.set_user(make_user("sp.file.view@example.com", ("lead_intake",)))
		for path in (url, arabic, quote(arabic), "/private/files/no-such.xlsx"):
			with self.assertRaises(frappe.PermissionError):
				as_html(path)
