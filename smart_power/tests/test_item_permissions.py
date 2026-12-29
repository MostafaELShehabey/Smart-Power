"""Only the catalog manager and the admin add or edit items; everyone else reads (SP-29)."""

import frappe
from frappe.tests import IntegrationTestCase

from smart_power.sp_core.setup.role_catalogue import PROFILES, ROLES
from smart_power.tests.utils import make_user


class TestItemPermissions(IntegrationTestCase):
	def test_catalog_manager_edits_items(self):
		aya = make_user("sp.item.aya@example.com", ("system_designer", "quote_creator", "catalog_manager"))
		for ptype in ("read", "write", "create"):
			self.assertTrue(frappe.has_permission("Item", ptype, user=aya), ptype)

	def test_store_keeper_only_reads(self):
		# محمد جابر: main store keeper and installation technician
		gaber = make_user("sp.item.gaber@example.com", ("main_store_keeper", "installation_technician"))
		self.assertTrue(frappe.has_permission("Item", "read", user=gaber))
		for ptype in ("write", "create", "delete"):
			self.assertFalse(frappe.has_permission("Item", ptype, user=gaber), ptype)

	def test_pricing_manager_edits_prices_not_items(self):
		pricing = make_user("sp.item.pricing@example.com", ("quote_creator", "pricing_manager"))
		self.assertFalse(frappe.has_permission("Item", "write", user=pricing))
		self.assertFalse(frappe.has_permission("Item", "create", user=pricing))
		self.assertTrue(frappe.has_permission("Item Price", "write", user=pricing))
		self.assertTrue(frappe.has_permission("Price List", "write", user=pricing))

	def test_the_projects_manager_adds_and_deletes_items(self):
		# أميرة: whole items, not only their prices (Eng. Mohamed, 28-12-2026)
		keys = next(p.keys for p in PROFILES if p.name == "SP Projects Manager")
		amira = make_user("sp.item.amira@example.com", keys)
		for ptype in ("create", "write", "delete"):
			self.assertTrue(frappe.has_permission("Item", ptype, user=amira), ptype)

	def test_only_catalog_and_admin_keys_get_item_manager(self):
		keys = {r.key for r in ROLES if "Item Manager" in r.erpnext_roles}
		self.assertEqual(keys, {"catalog_manager", "admin"})
