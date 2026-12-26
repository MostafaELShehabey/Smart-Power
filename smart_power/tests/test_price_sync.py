"""The price list from the Drive sheet (Eng. Mohamed, 26-12-2026): reading, comparing and saving."""

from io import BytesIO

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate, today

from smart_power.sp_stock import price_sync, prices
from smart_power.sp_stock.price_book import TAB, TABLE
from smart_power.sp_stock.price_sheet import read_book
from smart_power.sp_stock.prices import BTC, COST
from smart_power.tests.test_prices import make_item
from smart_power.tests.utils import load_erpnext_test_data, make_user

load_erpnext_test_data()

SUPPLIER, OTHER = "_Test Supplier", "_Test Supplier 1"
HEAD = ["البيان", "الوحدة", "سعر اللستة", "سعر سمارت باور", "سعر الشركات", "سعر العميل", "التاريخ", "المورد"]


def workbook(tab, *rows):
	from openpyxl import Workbook

	book = Workbook()
	book.active.title = tab
	for row in rows:
		book.active.append(row)
	out = BytesIO()
	book.save(out)
	return out.getvalue()


class TestPriceSync(IntegrationTestCase):
	def setUp(self):
		self.addCleanup(frappe.set_user, "Administrator")
		self.mark = frappe.generate_hash(length=6)
		self.tab = f"SP sync {self.mark}"
		self.name = f"كابل تجربة {self.mark} 4 مم"
		self.old = str(add_days(today(), -30))
		self.item = make_item(f"SP-SYNC-{self.mark}", item_name=self.name).name
		frappe.get_doc({"doctype": TAB, "tab_name": self.tab}).insert()
		row = {"item_code": self.item, "description": self.name}
		values = {"tab": self.tab, "title": "كابلات", "supplier": SUPPLIER, "rule_btc": 0.1, "items": [row]}
		self.table = frappe.get_doc({"doctype": TABLE, **values}).insert().name
		prices.set_price(self.item, COST, 100, supplier=SUPPLIER, price_date=self.old)
		prices.set_price(self.item, BTC, 130, price_date=self.old)

	def sheet(self, *rows):
		return workbook(self.tab, ["كابلات"], HEAD, [None, None, 0, 0.3, 0.2, 0.1], *rows)

	def line(self, name=None, cost=100, btc=130, day=None, supplier=SUPPLIER):
		return [name or self.name, "متر", None, cost, None, btc, getdate(day or self.old), supplier]

	def compare(self, *rows):
		return price_sync.compare_content(self.sheet(*rows))

	def apply(self, **changes):
		return price_sync.apply_changes(frappe.as_json(changes), source="test.xlsx")

	def test_the_sheet_is_read_as_it_is_laid_out(self):
		(tab,) = read_book(self.sheet(self.line()))
		(table,) = tab["tables"]
		self.assertEqual((tab["tab"], table["title"]), (self.tab, "كابلات"))
		self.assertEqual(table["rule"], {"list": 0, "p1": 0.3, "btb": 0.2, "btc": 0.1})
		(row,) = table["rows"]
		self.assertEqual((row["name"], row["date"], row["supplier"]), (self.name, self.old, SUPPLIER))
		self.assertEqual(row["prices"], {"p1": 100, "btc": 130})

	def test_the_same_sheet_changes_nothing(self):
		found = self.compare(self.line())
		for part in ("prices", "newer_here", "dates", "items", "names", "gone", "problems"):
			self.assertEqual(found[part], [], part)

	def test_a_changed_price_is_shown_then_saved(self):
		found = self.compare(self.line(cost=110, btc=150, day=today()))
		got = {(p["key"], p["old"], p["new"]) for p in found["prices"]}
		self.assertEqual(got, {(COST, 100, 110), (BTC, 130, 150)})
		self.assertEqual(prices.latest_price(self.item, BTC).rate, 130)  # nothing is saved before he says
		self.assertEqual(self.apply(prices=found["prices"]), {"saved": 2, "errors": []})
		now = prices.latest_price(self.item, COST, supplier=SUPPLIER)
		self.assertEqual((now.rate, now.date), (110, getdate(today())))
		self.assertEqual(self.compare(self.line(cost=110, btc=150, day=today()))["prices"], [])

	def test_a_price_edited_with_its_old_date_is_a_change(self):
		self.assertEqual([p["new"] for p in self.compare(self.line(btc=140))["prices"]], [140])

	def test_a_newer_price_on_the_system_is_kept_apart(self):
		prices.set_price(self.item, BTC, 170, price_date=today(), reason="by hand")
		found = self.compare(self.line())
		self.assertEqual(found["prices"], [])
		self.assertEqual([(p["old"], p["new"]) for p in found["newer_here"]], [(170, 130)])

	def test_of_repeated_offers_the_newest_counts(self):
		found = self.compare(self.line(cost=120, btc=None, day=today()), self.line(cost=90, btc=None))
		self.assertEqual([p["new"] for p in found["prices"]], [120])

	def test_a_new_item_goes_under_the_one_above_it(self):
		new = f"كابل تجربة {self.mark} 6 مم"
		found = self.compare(self.line(), self.line(new, cost=160, btc=200, day=today()))
		(item,) = found["items"]
		self.assertEqual((item["name"], item["table"], item["after"]), (new, self.table, self.item))
		self.assertEqual(self.apply(items=found["items"]), {"saved": 1, "errors": []})
		rows = frappe.get_doc(TABLE, self.table).items
		self.assertEqual([r.item_code for r in rows], [self.item, item["item_code"]])
		self.assertEqual(prices.latest_price(item["item_code"], BTC).rate, 200)
		again = self.compare(self.line(), self.line(new, cost=160, btc=200, day=today()))
		self.assertEqual((again["items"], again["prices"]), ([], []))

	def test_another_suppliers_offer_and_a_supplier_that_changed(self):
		found = self.compare(self.line(), self.line(cost=95, btc=None, supplier=OTHER))
		(item,) = found["items"]
		self.assertEqual((item["exists"], item["moved"], list(item["rows"])), (True, False, [OTHER]))
		(moved,) = self.compare(self.line(cost=95, supplier=OTHER))["items"]
		self.assertTrue(moved["moved"])
		self.apply(items=[moved])
		self.assertEqual([r.supplier for r in frappe.get_doc(TABLE, self.table).items], [OTHER])

	def test_one_list_from_two_suppliers_keeps_its_two_tables(self):
		row = {"item_code": self.item, "description": self.name}
		values = {"tab": self.tab, "title": "كابلات 2", "supplier": OTHER, "rule_btc": 0.5, "items": [row]}
		frappe.get_doc({"doctype": TABLE, **values}).insert()
		prices.set_price(self.item, COST, 90, supplier=OTHER, price_date=self.old)
		mine, other = self.line(btc=None), self.line(cost=90, btc=None, supplier=OTHER)
		content = workbook(self.tab, ["كابلات"], HEAD, mine, ["كابلات 2"], HEAD, other)
		found = price_sync.compare_content(content)
		self.assertEqual((found["prices"], found["items"], found["tables"]), ([], [], []))

	def test_an_edited_name_is_not_a_new_item(self):
		written = f"كابل تجربه {self.mark} 4 مم نحاس"
		found = self.compare(self.line(written))
		self.assertEqual((found["items"], [n["new"] for n in found["names"]]), ([], [written]))
		self.apply(names=found["names"])
		self.assertEqual(frappe.get_doc(TABLE, self.table).items[0].description, written)

	def test_discounts_missing_items_and_unknown_suppliers(self):
		other = self.line("بند تاني خالص 77", cost=50, btc=60, supplier="مورد مش موجود")
		found = self.compare(other)
		self.assertEqual([g["item_code"] for g in found["gone"]], [self.item])
		self.assertEqual([p["supplier"] for p in found["problems"]], ["مورد مش موجود"])
		(table,) = self.compare(self.line())["tables"]
		self.apply(tables=[table])
		self.assertEqual(frappe.db.get_value(TABLE, self.table, "rule_p1"), 0.3)

	def test_one_bad_line_does_not_stop_the_others(self):
		good = {"item_code": self.item, "key": BTC, "new": 155, "date": today(), "name": "good"}
		result = self.apply(prices=[{**good, "item_code": "NO-SUCH", "name": "bad"}, good])
		self.assertEqual((result["saved"], [e["name"] for e in result["errors"]]), (1, ["bad"]))
		self.assertEqual(prices.latest_price(self.item, BTC).rate, 155)

	def test_a_file_that_is_not_the_price_list(self):
		for content in (b"not a workbook", workbook("x", ["a", "b"])):
			with self.assertRaises(frappe.ValidationError):
				price_sync.compare_content(content)

	def test_only_who_prices_and_sees_the_cost(self):
		frappe.set_user(make_user("sp.sync.sales@example.com", ("lead_intake", "customer_followup")))
		with self.assertRaises(frappe.PermissionError):
			self.apply(prices=[])
