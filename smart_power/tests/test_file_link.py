"""A link to a file for a WhatsApp message (Eng. Mohamed, 26-12-2026)."""

import base64
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate, set_request, today

from smart_power.sp_core import file_link
from smart_power.tests.test_quotes_register import page_of
from smart_power.tests.utils import make_user


class TestFileLink(IntegrationTestCase):
	def setUp(self):
		self.sender = make_user("sp.link.sender@example.com", ("quote_creator",))
		self.other = make_user("sp.link.other@example.com", ("quote_creator",))
		frappe.set_user(self.sender)

	def tearDown(self):
		frappe.set_user("Administrator")

	def upload(self, name: str, content: bytes):
		doc = {"doctype": "File", "file_name": name, "content": content, "is_private": 1}
		return frappe.get_doc(doc).insert(ignore_permissions=True)

	def pdf(self) -> bytes:
		return page_of(frappe.generate_hash().encode(), "pdf")

	def open_as_guest(self, path: str, **change):
		"""What the link gives whoever has it: the response, or None and the page's status."""
		frappe.set_user("Guest")
		set_request(method="GET", path=path)
		frappe.local.response = frappe._dict()
		return file_link.open_file(**{**dict(parse_qsl(urlsplit(path).query)), **change})

	def read(self, response) -> bytes:
		response.direct_passthrough = False
		return response.get_data()

	def test_whoever_has_the_link_opens_its_file(self):
		content = self.pdf()
		doc = self.upload("عرض سعر.pdf", content)
		made = file_link.make(file_url=doc.file_url)
		self.assertEqual(getdate(made["until"]), getdate(add_days(today(), 7)))
		response = self.open_as_guest(made["path"])
		self.assertEqual(self.read(response), content)
		self.assertTrue(response.headers["Content-Disposition"].startswith("inline"))

	def test_any_other_type_is_downloaded_never_shown_as_a_page(self):
		doc = self.upload("x.txt", b"<script>1</script>")
		response = self.open_as_guest(file_link.make(file_url=doc.file_url)["path"])
		self.assertTrue(response.headers["Content-Disposition"].startswith("attachment"))

	def test_nothing_else_opens_by_it(self):
		mine, not_sent = self.upload("a.pdf", self.pdf()), self.upload("b.pdf", self.pdf())
		path = file_link.make(file_url=mine.file_url)["path"]
		later = add_days(today(), 30)
		for change in ({"f": not_sent.name}, {"until": later}, {"key": "x"}, {"key": ""}, {"key": "ع"}):
			self.assertIsNone(self.open_as_guest(path, **change))
			self.assertEqual(frappe.local.response.http_status_code, 410)

	def test_it_closes_after_its_last_day_and_with_its_file(self):
		doc = self.upload("a.pdf", self.pdf())
		path = file_link.make(file_url=doc.file_url)["path"]
		with patch.object(file_link, "today", return_value=add_days(today(), 7)):
			self.assertIsNotNone(self.open_as_guest(path))
		with patch.object(file_link, "today", return_value=add_days(today(), 8)):
			self.assertIsNone(self.open_as_guest(path))
		frappe.set_user("Administrator")
		frappe.delete_doc("File", doc.name)
		self.assertIsNone(self.open_as_guest(path))

	def test_only_a_file_the_sender_opens(self):
		doc = self.upload("a.pdf", self.pdf())
		frappe.set_user(self.other)
		with self.assertRaises(frappe.PermissionError):
			file_link.make(file_url=doc.file_url)

	def test_a_pdf_just_made_is_kept_until_its_link_closes(self):
		content = self.pdf()
		sent = {"file_name": "لستة.pdf", "content": base64.b64encode(content).decode()}
		path = file_link.make(**sent)["path"]
		self.assertEqual(self.read(self.open_as_guest(path)), content)
		name = dict(parse_qsl(urlsplit(path).query))["f"]
		frappe.set_user("Administrator")
		file_link.remove_copies()
		self.assertTrue(frappe.db.exists("File", name))
		old = {"creation": add_days(today(), -10)}
		frappe.db.set_value("File", name, old, update_modified=False)
		file_link.remove_copies()
		self.assertFalse(frappe.db.exists("File", name))

	def test_only_a_pdf_is_kept_for_a_link(self):
		frappe.set_user(self.sender)
		for content in (None, "!!", base64.b64encode(b"<html>").decode()):
			with self.assertRaises(frappe.ValidationError):
				file_link.make(file_name="x.pdf", content=content)
