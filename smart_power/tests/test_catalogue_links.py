"""Catalogues tied to the price list's items (Eng. Mohamed, 22-12-2026)."""

import frappe
from frappe.tests import IntegrationTestCase

from smart_power.sp_core import catalogue_links as links


class TestCatalogueLinks(IntegrationTestCase):
	def test_kind_by_type_and_name(self):
		picture = frappe._dict(kind=links.CATALOGUE, file="/files/panel.jpg", title="panel")
		links.tidy_kind(picture)
		self.assertEqual(picture.kind, links.PLAIN_FILE)
		sheet = frappe._dict(kind=links.CATALOGUE, file="/files/x.pdf", title="JA 625 Datasheet")
		links.tidy_kind(sheet)
		self.assertEqual(sheet.kind, links.DATASHEET)
		catalogue = frappe._dict(kind=links.CATALOGUE, file="/files/x.pdf", title="Ferat 2026")
		links.tidy_kind(catalogue)
		self.assertEqual(catalogue.kind, links.CATALOGUE)

	def test_model_matching_ignores_spaces_and_marks(self):
		self.assertIn(links._norm("SP 46-10"), links._norm("FERAT_SP46-10 datasheet"))
