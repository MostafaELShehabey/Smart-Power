"""Repricing (SP-170): a sent quote with no confirmed deposit is flagged when a
main item's price changes, and the approval of a flagged version follows the old-price rule."""

import json

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, today

from smart_power.rules.sales import OLD_PRICE_RULE
from smart_power.sp_quotes import builder
from smart_power.sp_quotes.engine import calculate
from smart_power.sp_quotes.quote_calc import write_lines
from smart_power.sp_quotes.repricing import check_quote, check_quotes, differences, reprice
from smart_power.sp_sales.quotation import approve_version, new_version
from smart_power.sp_stock import prices
from smart_power.sp_stock.prices import BTC
from smart_power.tests.test_calc_template import make_template
from smart_power.tests.test_prices import make_item
from smart_power.tests.test_quotation_case import case_for_test_customer
from smart_power.tests.utils import load_erpnext_test_data, make_quotation, make_user, set_rule

load_erpnext_test_data()

GROUP = "_Test Item Group"
SENT_DAYS_AGO, RAISED_DAYS_AGO, LISTED_DAYS_AGO = 8, 1, 30


def ago(days):
	return add_days(today(), -days)


class TestRepricing(IntegrationTestCase):
	def setUp(self):
		self.motor = f"SP170-{frappe.generate_hash(length=6).upper()}"
		make_item(self.motor, item_group=GROUP)
		frappe.db.set_value("Item Group", GROUP, "sp_code_prefix", "MTR")  # a main item
		prices.set_price(self.motor, BTC, 1000, price_date=ago(LISTED_DAYS_AGO), reason="listed")
		self.template = make_template(
			inputs=[],
			lines=[
				{
					"line_key": "motor",
					"item_code": self.motor,
					"qty_formula": "2",
					"cost_source": "Per-kW default",
					"pricing_method": "Locked BTC price",
				}
			],
		)
		self.creator = make_user("sp.rp.creator@example.com", ("quote_creator",))
		self.owner = make_user("sp.rp.owner@example.com", ("customer_followup",))
		set_rule(OLD_PRICE_RULE, "Block")

	def sent(self, template=None):
		template = template or self.template
		case = case_for_test_customer()
		frappe.db.set_value(
			"SP Case",
			case.name,
			{"status": "Follow-up", "follow_up_owner": self.owner, "quote_creator": self.creator},
			update_modified=False,
		)
		quote = make_quotation(save=False)
		quote.sp_case = case.name
		quote.sp_quote_creator = self.creator
		quote.sp_calc_template = template.name
		quote.sp_design_inputs = "{}"
		quote.set("items", [])
		write_lines(quote, calculate(template.name, on_date=ago(SENT_DAYS_AGO)))
		quote.insert()
		quote.submit()
		dates = {"transaction_date": ago(SENT_DAYS_AGO), "valid_till": add_days(today(), 3)}
		frappe.db.set_value("Quotation", quote.name, dates, update_modified=False)
		return frappe.get_doc("Quotation", quote.name)

	def raise_price(self, rate=1200):
		prices.set_price(self.motor, BTC, rate, price_date=ago(RAISED_DAYS_AGO), reason="raised")

	def flag(self, quote):
		return frappe.db.get_value("Quotation", quote.name, ["sp_needs_repricing", "sp_status"])

	def test_a_raised_price_flags_the_quote_and_shows_the_difference(self):
		quote = self.sent()
		self.raise_price()
		check_quotes()
		self.assertEqual(self.flag(quote), (1, "Needs repricing"))
		change = differences(frappe.get_doc("Quotation", quote.name))
		self.assertEqual(change["difference"], 400)
		line = change["lines"][0]
		self.assertEqual(
			(line["item_code"], line["old_rate"], line["new_rate"], line["difference"]),
			(self.motor, 1000, 1200, 400),
		)
		self.assertIn(self.motor, frappe.db.get_value("Quotation", quote.name, "sp_repricing_note"))

	def test_an_unchanged_price_is_not_flagged(self):
		quote = self.sent()
		check_quotes()
		self.assertEqual(self.flag(quote), (0, "Sent"))

	def test_its_days_alone_do_not_end_a_quote(self):
		"""Eng. Mohamed, 27-12-2026: only a main item's new price does."""
		quote = self.sent()
		frappe.db.set_value("Quotation", quote.name, "valid_till", ago(1), update_modified=False)
		self.assertFalse(check_quote(quote.name))
		self.assertEqual(self.flag(quote), (0, "Sent"))
		approve_version(quote.name)
		self.assertEqual(self.flag(quote), (0, "Approved"))

	def test_another_items_price_does_not_end_a_quote(self):
		frappe.db.set_value("Item Group", GROUP, "sp_code_prefix", "ACC")
		quote = self.sent()
		self.raise_price()
		self.assertFalse(check_quote(quote.name))
		self.assertEqual(self.flag(quote), (0, "Sent"))

	def by_hand(self, rate):
		"""A quote made outside the system: the item is on it, at the rate of its sheet."""
		quote = self.sent()
		row = {"sp_line_key": None, "rate": rate}
		frappe.db.set_value("Quotation Item", quote.items[0].name, row, update_modified=False)
		return quote

	def test_a_new_date_on_the_same_price_does_not_end_a_quote(self):
		quote = self.by_hand(950)
		prices.set_price(self.motor, BTC, 1000, price_date=ago(RAISED_DAYS_AGO))
		self.assertFalse(check_quote(quote.name))
		self.raise_price()
		self.assertTrue(check_quote(quote.name))

	def test_the_quotes_marked_for_their_days_are_open_again(self):
		from smart_power.patches.quote_week import _open_again

		days, price = self.sent(), self.sent()
		self.raise_price()
		check_quote(price.name)
		marked = {"sp_needs_repricing": 1, "sp_repricing_note": "x", "sp_status": "Needs repricing"}
		frappe.db.set_value("Quotation", days.name, marked, update_modified=False)
		frappe.db.set_value("Quotation Item", days.items[0].name, "rate", 1200, update_modified=False)
		_open_again()
		self.assertEqual(self.flag(days), (0, "Sent"))
		self.assertEqual(self.flag(price), (1, "Needs repricing"))

	def test_a_confirmed_deposit_is_never_flagged(self):
		quote = self.sent()
		frappe.db.set_value("SP Case", quote.sp_case, "status", "Won", update_modified=False)
		self.raise_price()
		check_quotes()
		self.assertEqual(self.flag(quote)[0], 0)

	def test_a_lost_case_is_not_flagged(self):
		quote = self.sent()
		frappe.db.set_value("SP Case", quote.sp_case, "status", "Lost", update_modified=False)
		self.raise_price()
		self.assertFalse(check_quote(quote.name))

	def test_an_older_version_is_left_alone(self):
		quote = self.sent()
		new_version(quote.name)
		self.raise_price()
		check_quotes()
		self.assertEqual(self.flag(quote)[0], 0)

	def test_a_discount_on_the_total_is_not_a_price_change(self):
		quote = self.sent()
		frappe.db.set_value("Quotation", quote.name, "discount_amount", 150, update_modified=False)
		self.assertFalse(differences(frappe.get_doc("Quotation", quote.name))["lines"])

	def test_new_stock_on_another_item_is_not_a_price_change(self):
		other = f"SP170-{frappe.generate_hash(length=6).upper()}"
		frappe.db.set_value("Item", self.motor, "sp_hp", 10)
		make_item(other, item_group=GROUP, sp_hp=20)
		prices.set_price(other, BTC, 5000, price_date=ago(LISTED_DAYS_AGO), reason="listed")
		frappe.db.set_value(
			"Item", {"item_group": GROUP, "name": ("not in", [self.motor, other])}, "disabled", 1
		)
		template = make_template(
			inputs=[],
			lines=[
				{
					"line_key": "motor",
					"selection_rule": "Stock first",
					"item_group": GROUP,
					"capacity_field": "hp",
					"need_formula": "1",
					"qty_formula": "1",
					"cost_source": "Per-kW default",
					"pricing_method": "Locked BTC price",
				}
			],
		)
		quote = self.sent(template)
		self.assertEqual(quote.items[0].item_code, self.motor)
		frappe.get_doc(
			{"doctype": "Bin", "item_code": other, "warehouse": "_Test Warehouse - _TC", "actual_qty": 5}
		).insert()
		self.assertFalse(differences(frappe.get_doc("Quotation", quote.name))["lines"])

	def test_the_creator_and_the_owner_are_told_once(self):
		quote = self.sent()
		self.raise_price()
		check_quotes()
		check_quotes()
		told = frappe.get_all(
			"Notification Log",
			{"document_name": quote.name, "sp_event": "quote_needs_repricing"},
			pluck="for_user",
		)
		self.assertEqual(sorted(told), sorted([self.creator, self.owner]))

	def flagged(self):
		quote = self.sent()
		self.raise_price()
		check_quote(quote.name)
		return quote

	def test_block_forces_a_new_version(self):
		quote = self.flagged()
		with self.assertRaises(frappe.ValidationError):
			approve_version(quote.name, reason="عميل قديم")

	def test_warn_lets_the_admin_honor_the_old_price_with_a_reason(self):
		set_rule(OLD_PRICE_RULE, "Warn")
		quote = self.flagged()
		with self.assertRaises(frappe.ValidationError):
			approve_version(quote.name)
		approve_version(quote.name, reason="عميل قديم")
		self.assertEqual(self.flag(quote), (0, "Approved"))
		self.assertTrue(
			frappe.db.exists("SP Rule Hit", {"rule": OLD_PRICE_RULE, "reference_name": quote.name})
		)
		check_quotes()  # the admin's decision stands: the next daily check leaves it alone
		self.assertEqual(self.flag(quote), (0, "Approved"))

	def test_warn_is_for_the_admin_only(self):
		set_rule(OLD_PRICE_RULE, "Warn")
		quote = self.flagged()
		frappe.set_user(self.owner)
		try:
			with self.assertRaises(frappe.ValidationError):
				approve_version(quote.name, reason="عميل قديم")
		finally:
			frappe.set_user("Administrator")

	def test_an_older_version_is_agreed_by_the_admin_with_a_reason(self):
		# the customer came back to it after its prices changed (Eng. Mohamed, 24-12-2026)
		quote = self.flagged()
		with self.assertRaises(frappe.ValidationError):
			approve_version(quote.name, reason="رجع للعرض القديم")  # Block
		set_rule(OLD_PRICE_RULE, "Warn")
		with self.assertRaises(frappe.ValidationError):
			approve_version(quote.name)
		approve_version(quote.name, reason="رجع للعرض القديم")
		self.assertEqual(self.flag(quote), (0, "Approved"))

	def test_reprice_makes_a_new_version_at_todays_prices(self):
		quote = self.flagged()
		result = reprice(quote.name)
		new = frappe.get_doc("Quotation", result["quotation"])
		self.assertEqual((new.docstatus, new.sp_previous_version), (0, quote.name))
		self.assertEqual((new.items[0].item_code, new.items[0].rate), (self.motor, 1200))
		self.assertEqual(result["difference"], 400)
		kept = json.loads(new.sp_reprice_diff)
		self.assertEqual((kept["lines"][0]["old_rate"], kept["lines"][0]["new_rate"]), (1000, 1200))
		self.assertFalse(new.sp_needs_repricing)
		self.assertEqual(frappe.db.get_value("Quotation", quote.name, "grand_total"), quote.grand_total)

	def test_the_builder_shows_the_difference(self):
		quote = self.flagged()
		sent = builder.load(quote.name)
		self.assertTrue(sent["can_reprice"])
		self.assertIn(self.motor, sent["header"]["repricing_note"])
		page = builder.load(reprice(quote.name)["quotation"])
		self.assertEqual(page["reprice"]["difference"], 400)
		self.assertFalse(page["can_reprice"])

	def test_a_quote_that_is_not_flagged_is_not_repriced(self):
		with self.assertRaises(frappe.ValidationError):
			reprice(self.sent().name)

	def test_only_those_who_see_the_costs_reprice(self):
		quote = self.flagged()
		frappe.set_user(self.owner)
		try:
			with self.assertRaises(frappe.PermissionError):
				reprice(quote.name)
		finally:
			frappe.set_user("Administrator")
