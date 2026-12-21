"""The largest file one upload takes (Eng. Mohamed, 21-12-2026)."""

import frappe
from frappe.installer import update_site_config
from frappe.tests import IntegrationTestCase

from smart_power.sp_core.setup import install


def set_limit(value) -> None:
	update_site_config("max_file_size", value)
	frappe.conf.max_file_size = None if value == "None" else value


class TestUploadLimit(IntegrationTestCase):
	def test_the_site_takes_files_up_to_the_limit_and_a_larger_one_stays(self):
		limit = install.UPLOAD_LIMIT_MB * 1024 * 1024  # sp-allow-number: bytes in a megabyte
		larger = limit * 2  # sp-allow-number: more than the app sets
		before = frappe.conf.get("max_file_size")
		try:
			set_limit(1)
			install.ensure_upload_limit()
			self.assertEqual(frappe.get_site_config().get("max_file_size"), limit)
			self.assertEqual(frappe.conf.max_file_size, limit)
			set_limit("26214400")  # a text, as `bench set-config` writes it
			install.ensure_upload_limit()
			self.assertEqual(frappe.get_site_config().get("max_file_size"), limit)
			set_limit(larger)  # the server's admin gave more: it stays
			install.ensure_upload_limit()
			self.assertEqual(frappe.get_site_config().get("max_file_size"), larger)
		finally:
			set_limit(before if before else "None")
