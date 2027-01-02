"""«ملف الموردين» (1-1-2027): an uploaded order takes a number, and enters the supplier's statement once its
goods are confirmed; the statement follows the company's own sheet, and each sees only his part."""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate, today

from smart_power.sp_finance import supplier_file as sf
from smart_power.sp_stock import supply_orders as so
from smart_power.sp_stock import warehouses as wh
from smart_power.sp_stock.purchase_orders import enable_batches
from smart_power.tests.test_customer_payment import account
from smart_power.tests.test_goods_receipt import photo
from smart_power.tests.test_purchase_orders import COMPANY, ITEM, order
from smart_power.tests.test_supplier_ledger import invoice
from smart_power.tests.utils import load_erpnext_test_data, make_user

load_erpnext_test_data()

PUMP = {"item": "طلمبة 15 حصان", "uom": "عدد", "qty": 1, "rate": 24000}
PIPES = {"item": "مواسير 4 بوصة", "uom": "ماسورة", "qty": 10, "rate": 1400}


class TestSupplierFile(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		wh.seed_warehouses(COMPANY)
		enable_batches()
		cls.admin = make_user("sp.sf.admin@example.com", ("admin",))
		cls.amira = make_user("sp.sf.amira@example.com", ("purchase_officer",))
		cls.clerk = make_user("sp.sf.clerk@example.com", ("supplier_accounts",))
		cls.other = make_user("sp.sf.other@example.com", ("site_receiver",))
		cls.bank = account("SP Suppliers Bank", "Bank", "Official", account_type="Bank")
		cls.year = getdate(today()).year

	def setUp(self):
		self.addCleanup(frappe.set_user, "Administrator")
		company = patch("smart_power.sp_finance.supplier_payment.default_company", return_value=COMPANY)
		company.start()
		self.addCleanup(company.stop)
		name = f"SP File Supplier {frappe.generate_hash(length=8)}"
		values = {"doctype": "Supplier", "supplier_name": name, "supplier_group": "_Test Supplier Group"}
		self.vendor = frappe.get_doc(values).insert().name

	def as_user(self, user, action, *args, **kw):
		frappe.set_user(user)
		try:
			return action(*args, **kw)
		finally:
			frappe.set_user("Administrator")

	def add(self, user=None, **kw):
		values = {"supplier": self.vendor, "order_date": today(), "items": [PUMP, PIPES], **kw}
		return self.as_user(user or self.amira, so.add_order, values)

	def confirm(self, name, items=None, on=None):
		self.as_user(self.amira, so.confirm_order, name, on or today(), items or [PUMP, PIPES])

	def entry(self, kind, rate, **kw):
		values = {"supplier": self.vendor, "kind": kind, "rate": rate, "entry_date": today(), **kw}
		return self.as_user(self.clerk, sf.save_entry, values)

	def view(self, user=None, year=None):
		return self.as_user(user or self.admin, sf.company, self.vendor, year or self.year)

	def test_an_order_takes_a_number_and_enters_the_statement_once_supplied(self):
		first, second = self.add(), self.add()
		data = self.view()
		self.assertEqual({o["number"] for o in data["orders"]}, {1, 2})
		self.assertEqual(data["statement"]["rows"], [])
		# nine pipes came, not ten
		self.confirm(first, [PUMP, {**PIPES, "qty": 9}])
		statement = self.view()["statement"]
		self.assertEqual([r["amount"] for r in statement["rows"]], [24000, 12600])
		self.assertEqual([r["balance"] for r in statement["rows"]], [24000, 36600])
		self.assertEqual(statement["rows"][0]["order"]["number"], 1)
		# what is in the statement is not changed, nor deleted, and only the admin takes it off
		with self.assertRaises(frappe.ValidationError):
			self.as_user(self.amira, so.save_order, first, {"items": [PUMP]})
		with self.assertRaises(frappe.ValidationError):
			self.as_user(self.admin, so.delete_order, first)
		with self.assertRaises(frappe.PermissionError):
			self.as_user(self.amira, so.undo_confirm, first)
		self.as_user(self.admin, so.undo_confirm, first)
		self.assertEqual(self.view()["statement"]["balance"], 0)
		self.as_user(self.amira, so.delete_order, second)
		self.assertEqual(len(self.view()["orders"]), 1)

	def test_an_order_needs_a_file_or_items_and_prices_to_be_supplied(self):
		with self.assertRaises(frappe.MandatoryError):
			self.add(items=[])
		name = self.add(items=[{**PUMP, "rate": 0}])
		with self.assertRaises(frappe.MandatoryError):
			self.confirm(name, [{**PUMP, "rate": 0}])
		with self.assertRaises(frappe.ValidationError):
			self.confirm(name, [PUMP], add_days(today(), 1))

	def test_the_orders_files_are_kept_by_their_kind(self):
		url = self.as_user(self.amira, photo)
		name = self.add(items=[], file_urls=[url])
		loading = self.as_user(self.amira, photo)
		self.as_user(self.amira, so.add_files, name, "Loading Photo", [loading])
		# someone else's file is not taken
		theirs = self.as_user(self.clerk, photo)
		with self.assertRaises(frappe.PermissionError):
			self.as_user(self.amira, so.add_files, name, "Loading Photo", [theirs])
		self.confirm(name)
		receipt = self.as_user(self.clerk, photo)  # after it is supplied too
		self.as_user(self.clerk, so.add_files, name, "Store Receipt", [receipt])
		files = self.view()["orders"][0]["files"]
		self.assertEqual([f["kind"] for f in files], ["Supply Order", "Loading Photo", "Store Receipt"])
		attached = {"attached_to_doctype": so.ORDER, "attached_to_name": name}
		self.assertEqual(frappe.db.count("File", attached), 3)
		with self.assertRaises(frappe.PermissionError):
			self.as_user(self.amira, so.remove_file, name, files[2]["row"])
		self.as_user(self.amira, so.remove_file, name, files[1]["row"])
		self.assertEqual(frappe.db.count("File", attached), 2)

	def test_the_items_are_read_from_the_orders_sheet(self):
		rows = [
			[None, "امر توريد", None, None],
			["م", "البند", "الوحدة", "الكمية"],
			[1, "نهاية 3 بوصة حديد", "عدد", 3],
			[2, "كابل بحري 3*4 مم2", "متر", "300"],
			[None, "الإجمالي", None, 303],
			[None, "سمارت باور", None, None],
		]
		found = so.sheet_items(rows)
		self.assertEqual(
			[(r["item"], r["uom"], r["qty"]) for r in found][1], ("كابل بحري 3*4 مم2", "متر", 300)
		)
		self.assertEqual(len(found), 2)
		self.assertEqual(so.sheet_items([["شيت", "فاضي"]]), [])

	def test_the_statement_follows_the_sheet(self):
		self.entry("Opening Balance", 10000, entry_date=f"{self.year}-01-01")
		with self.assertRaises(frappe.DuplicateEntryError):
			self.entry("Opening Balance", 5000, entry_date=f"{self.year}-01-01")
		self.confirm(self.add())
		self.entry("Deduction", 3000, description="مرتجع")
		invoice([(None, 7000)], self.vendor)
		values = {
			"supplier": self.vendor,
			"company": COMPANY,
			"amount": 20000,
			"account": self.bank,
			"reference_no": "TRX-1",
			"posting_date": today(),
		}
		# the clerk's waits for the admin; the admin's own is in the statement at once
		clerks = self.as_user(self.clerk, lambda: sf.pay({**values, "receipt_photo": photo()}))
		statement = self.view()["statement"]
		self.assertEqual((statement["paid"], len(statement["pending"])), (0, 1))
		self.as_user(self.admin, lambda: sf.pay({**values, "amount": 5000, "receipt_photo": photo()}))
		self.assertEqual(frappe.db.get_value("Payment Entry", clerks, "docstatus"), 0)
		statement = self.view()["statement"]
		self.assertEqual(statement["opening"], 10000)
		self.assertEqual(statement["goods"], 38000 - 3000 + 7000)
		self.assertEqual(statement["paid"], 5000)
		self.assertEqual(statement["balance"], 47000)
		self.assertEqual(statement["rows"][0]["kind"], "Opening Balance")
		self.assertEqual(statement["rows"][-1]["balance"], 47000)
		row = next(c for c in self.companies(self.admin)["companies"] if c["name"] == self.vendor)
		self.assertEqual((row["balance"], row["orders"], row["waiting"]), (47000, 1, 0))
		# the paper, with no PDF made
		html = sf.page("مورد تجريبي", self.year, statement)
		self.assertIn("47,000", html)
		self.assertIn(PUMP["item"], html)

	def test_a_year_is_carried_into_the_next(self):
		last = f"{self.year - 1}-12-30"
		name = self.add(order_date=last)
		self.confirm(name, on=last)
		self.assertEqual(self.view(year=self.year - 1)["statement"]["balance"], 38000)
		statement = self.view()["statement"]
		self.assertEqual((statement["carried"], statement["rows"], statement["balance"]), (38000, [], 38000))
		self.assertIn(self.year - 1, self.companies(self.admin)["years"])

	def test_the_orders_made_on_the_system_are_listed_beside_them(self):
		made = order(supplier=self.vendor).insert()
		self.assertEqual(made.items[0].item_code, ITEM)
		found = self.view(self.amira)["orders"]
		self.assertEqual([(o["name"], o["system"]) for o in found], [(made.name, True)])

	def companies(self, user):
		return self.as_user(user, sf.companies, self.year)

	def test_each_sees_only_his_part(self):
		# the balances stay with the supplier accounts, as the ledger had them
		self.assertNotIn("statement", self.view(self.amira))
		self.assertFalse(self.companies(self.amira)["rights"]["statement"])
		with self.assertRaises(frappe.PermissionError):
			self.as_user(self.amira, sf.make, self.vendor, self.year)
		with self.assertRaises(frappe.PermissionError):
			self.as_user(self.amira, sf.save_entry, {"supplier": self.vendor, "kind": "Deduction", "rate": 1})
		for action in (self.companies, self.view):
			with self.assertRaises(frappe.PermissionError):
				action(self.other)
		with self.assertRaises(frappe.PermissionError):
			self.add(self.other)
