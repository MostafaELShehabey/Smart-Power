"""Smart Power Price List (لستة اسعار سمارت باور): the Drive sheet's tabs and tables on the system."""

import re

import frappe
from frappe.tests import IntegrationTestCase

from smart_power.permissions import COST_KEYS
from smart_power.sp_stock import price_book as book
from smart_power.sp_stock import prices
from smart_power.sp_stock.prices import BTB, BTC, COST
from smart_power.tests.test_prices import SUPPLIER, make_item
from smart_power.tests.utils import load_erpnext_test_data, make_user

load_erpnext_test_data()


def printed_text(page: str) -> str:
	"""The printed page without its embedded paper images: their base64 can hold any short text."""
	return re.sub(r"data:[^\"')]+", "", page)


def make_tab(name, **kw):
	if frappe.db.exists(book.TAB, name):
		for table in frappe.get_all(book.TABLE, {"tab": name}, pluck="name"):
			frappe.delete_doc(book.TABLE, table, force=True)
		frappe.delete_doc(book.TAB, name, force=True)
	return frappe.get_doc({"doctype": book.TAB, "tab_name": name, **kw}).insert()


def make_table(tab, title, items=(), **kw):
	return frappe.get_doc(
		{
			"doctype": book.TABLE,
			"tab": tab,
			"title": title,
			"items": [{"item_code": code} for code in items],
			**kw,
		}
	).insert()


class TestPriceBook(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.aya = make_user("sp.pb.aya@example.com", ("quote_creator", "catalog_manager", "pricing_manager"))
		cls.camelia = make_user("sp.pb.camelia@example.com", ("lead_intake", "customer_followup"))

	def tearDown(self):
		frappe.set_user("Administrator")

	def titles(self, tab):
		return [t["title"] for t in book.get_tab(tab)["tables"]]

	def test_a_tab_shows_its_tables_in_the_admins_order_not_by_date(self):
		tab = make_tab("_SP PB motors").name
		make_table(tab, "FERAT", sort_order=1, discount_date="2026-01-01")
		make_table(tab, "SHAKTI", sort_order=2, discount_date="2026-12-01")
		make_table(tab, "Others")  # a new table goes to the end
		self.assertEqual(self.titles(tab), ["FERAT", "SHAKTI", "Others"])

	def test_the_batteries_rule_felicity_then_dyness_then_the_newest(self):
		"""Rules v3: Felicity, Dyness Low then High on top; the rest newest first; no date last."""
		tab = make_tab("_SP PB batteries", order_rest_by_date=1).name
		make_table(tab, "SAKO", sort_order=1)
		make_table(tab, "NPP", sort_order=2, discount_date="2026-11-04")
		make_table(tab, "Felicity", sort_order=3, pinned=1, discount_date="2026-10-25")
		make_table(tab, "Newmax", sort_order=4, discount_date="2026-11-22")
		make_table(tab, "Dyness LV", sort_order=5, pinned=1, discount_date="2026-11-15")
		make_table(tab, "MUST", sort_order=6, discount_date="2026-11-04")
		self.assertEqual(self.titles(tab), ["Felicity", "Dyness LV", "Newmax", "NPP", "MUST", "SAKO"])

	def test_moving_a_table_up_swaps_it_with_the_one_above(self):
		tab = make_tab("_SP PB cables").name
		make_table(tab, "TUREN")
		until = make_table(tab, "UNTIL").name
		frappe.set_user(self.aya)
		book.move_table(until, book.UP)
		self.assertEqual(self.titles(tab), ["UNTIL", "TUREN"])
		frappe.set_user(self.camelia)
		self.assertRaises(frappe.PermissionError, book.move_table, until, book.DOWN)

	def test_rows_bring_the_four_prices_the_table_supplier_and_the_note(self):
		tab = make_tab("_SP PB scrap").name
		code = "SP-PB-" + frappe.generate_hash(length=6)
		make_item(code)
		prices.set_price(code, COST, 4700)
		prices.set_price(code, BTB, 5200)
		prices.set_price(code, BTC, 5600)
		table = make_table(tab, "Fuses", discount_pct=15, discount_date="2026-12-02")
		table.append("items", {"item_code": code, "note": "ضمان سنة"})
		table.save()
		frappe.set_user(self.aya)
		seen = book.get_tab(tab)["tables"][0]
		row = seen["rows"][0]
		self.assertEqual((row["btc"], row["btb"], row["cost"], row["note"]), (5600, 5200, 4700, "ضمان سنة"))
		self.assertEqual(seen["discount_pct"], 15)

	def test_followup_never_receives_cost_or_the_suppliers_discount(self):
		tab = make_tab("_SP PB hidden").name
		code = "SP-PB-" + frappe.generate_hash(length=6)
		make_item(code)
		prices.set_price(code, COST, 4700)
		prices.set_price(code, BTC, 5600)
		make_table(tab, "Hidden", items=[code], discount_pct=10, supplier="_Test Supplier")
		frappe.set_user(self.camelia)
		data = book.get_tab(tab)
		self.assertFalse(data["sees_cost"])
		table = data["tables"][0]
		for key in book.TABLE_COST_FIELDS:
			self.assertNotIn(key, table)
		for key in COST_KEYS:
			self.assertNotIn(key, table["rows"][0])
		self.assertEqual(table["rows"][0]["btc"], 5600)

	def test_an_item_is_once_per_supplier_in_a_table(self):
		tab = make_tab("_SP PB twice").name
		code = make_item("SP-PB-" + frappe.generate_hash(length=6)).name
		self.assertRaises(frappe.ValidationError, make_table, tab, "Twice", items=[code, code])

	def test_a_new_discount_works_out_the_prices_from_the_list_price(self):
		"""The sheet: Ferat pumps are 33/28/25% off the list price, rounded to 10. A new discount is
		shown old → new first, and saved only when asked."""
		tab = make_tab("_SP PB pumps").name
		code = make_item("SP-PB-" + frappe.generate_hash(length=6)).name
		prices.set_price(code, prices.LIST, 23585)
		for key, rate in ((COST, 15800), (BTB, 16980), (BTC, 17690)):
			prices.set_price(code, key, rate)
		table = make_table(
			tab,
			"Ferat SP 15",
			items=[code],
			rule_p1=0.33,
			rule_btb=0.28,
			rule_btc=0.25,
			calc_p1=1,
			calc_btb=1,
			calc_btc=1,
			round_to=10,
		)
		frappe.set_user(self.aya)
		self.assertEqual(book.discount_changes(table), [])  # the sheet's own prices follow its discounts
		wanted = frappe.as_json({"cost": 35, "btb": 30, "btc": 27})
		preview = book.set_discounts(table.name, wanted)["changes"]
		self.assertEqual({c["key"]: c["new"] for c in preview}, {COST: 15330, BTB: 16510, BTC: 17220})
		self.assertEqual(prices.latest_price(code, BTC).rate, 17690)  # nothing saved yet
		book.set_discounts(table.name, wanted, discount_date=frappe.utils.today(), save=1)
		self.assertEqual(prices.latest_price(code, BTC).rate, 17220)
		self.assertEqual(prices.latest_price(code, COST).rate, 15330)
		self.assertAlmostEqual(frappe.db.get_value(book.TABLE, table.name, "rule_btc"), 0.27)
		frappe.set_user(self.camelia)
		self.assertRaises(frappe.PermissionError, book.set_discounts, table.name, wanted)

	def test_a_price_not_worked_out_from_the_discount_stays(self):
		tab = make_tab("_SP PB inverters").name
		code = make_item("SP-PB-" + frappe.generate_hash(length=6)).name
		prices.set_price(code, prices.LIST, 10000)
		prices.set_price(code, BTC, 9255)
		table = make_table(tab, "Veichi", items=[code], rule_btc=0.15)  # not ticked
		self.assertEqual(book.discount_changes(table), [])

	def test_a_printed_list_has_one_price_the_sheets_wording_and_the_flow_table(self):
		tab = make_tab("_SP PB print").name
		code = make_item("SP-PB-" + frappe.generate_hash(length=6)).name
		prices.set_price(code, COST, 15800)
		prices.set_price(code, BTC, 17690)
		table = make_table(tab, "Ferat SP 15", spec_columns="PUMP TYPE | HP | 0 | 12\n | | 0 | 3.33")
		description = "طلمبة فيرات تركي موديل SP 15/6"
		specs = "SP 15/6 | 5.5 | 65 | 57"
		table.append("items", {"item_code": code, "description": description, "specs": specs})
		table.save()
		frappe.set_user(self.camelia)
		page = printed_text(book.print_tables(tab, BTC))
		for text in (description, "PUMP TYPE", "3.33", "57"):
			self.assertIn(text, page)
		self.assertIn(frappe.utils.fmt_money(17690, precision=0), page)
		self.assertNotIn(frappe.utils.fmt_money(15800, precision=0), page)
		self.assertRaises(frappe.PermissionError, book.print_tables, tab, COST)

	def test_the_flow_readings_are_one_column_to_print_or_leave_out(self):
		titles = "PUMP TYPE | MOTOR | | | Q | FLOW | | \n F6-SP 15 | TYPE | HP | OUT | m3/h | 0 | 12 | 15"
		head = book.spec_lines(titles)
		groups = {g["name"]: g["columns"] for g in book.spec_groups(head)}
		self.assertEqual(
			groups, {"PUMP TYPE": [0], "MOTOR": [1], "HP": [2], "OUT": [3], "Q": [4], "FLOW": [5, 6, 7]}
		)

	def test_the_printed_list_leaves_out_the_columns_and_rows_not_ticked(self):
		tab = make_tab("_SP PB print some").name
		first, second = (make_item("SP-PB-" + frappe.generate_hash(length=6)).name for _ in range(2))
		for code in (first, second):
			prices.set_price(code, BTC, 17690)
		table = make_table(tab, "Ferat SP 15", spec_columns="PUMP TYPE | MOTOR | FLOW | \n | TYPE | 0 | 12")
		for code, name, specs in (
			(first, "first pump", "SP 15/6 | 6IN | 65 | 57"),
			(second, "second pump", "SP 15/7 | 4IN | 76 | 67"),
		):
			table.append("items", {"item_code": code, "description": name, "specs": specs})
		table.save()
		page = printed_text(
			book.print_tables(
				tab, BTC, rows=frappe.as_json({table.name: [first]}), hide=frappe.as_json(["MOTOR"])
			)
		)
		self.assertIn("first pump", page)
		self.assertNotIn("second pump", page)
		self.assertNotIn("6IN", page)  # the motor column is left out
		self.assertIn("57", page)  # the flow readings stay

	def test_a_printed_list_carries_the_prices_and_the_columns_picked(self):
		tab = make_tab("_SP PB print prices").name
		code = make_item("SP-PB-" + frappe.generate_hash(length=6)).name
		prices.set_price(code, BTC, 5600)
		prices.set_price(code, BTB, 5200)
		table = make_table(tab, "Fuses")
		table.append("items", {"item_code": code, "description": "fuse", "note": "ضمان سنة"})
		table.save()

		def money(value):
			return frappe.utils.fmt_money(value, precision=0)

		page = book.print_tables(tab, frappe.as_json([BTB, BTC]), extra=frappe.as_json(["notes"]))
		for text in (money(5600), money(5200), "ضمان سنة"):
			self.assertIn(text, page)
		plain = book.print_tables(tab, BTC)
		self.assertNotIn("ضمان سنة", plain)  # the notes only when picked
		self.assertNotIn(money(5200), plain)
		# the footer is a picture, which prints with «Background graphics» off too (12-12-2026)
		self.assertIn('"\\A" url("data:image/svg+xml;base64,', plain)
		self.assertNotIn("background: url(", plain)
		quote = frappe._("Supply Quotation Only")
		self.assertNotIn(quote, plain)
		self.assertIn(quote, book.print_tables(tab, BTC, quote=1))  # a few items for a customer
		frappe.set_user(self.camelia)
		self.assertRaises(frappe.PermissionError, book.print_tables, tab, frappe.as_json([BTC, COST]))

	def test_a_price_per_watt_prints_its_piasters(self):
		tab = make_tab("_SP PB print piasters").name
		watt, round_watt, inverter = (
			make_item("SP-PB-" + frappe.generate_hash(length=6)).name for _ in range(3)
		)
		prices.set_price(watt, BTC, 8.4)
		prices.set_price(round_watt, BTC, 8)
		prices.set_price(inverter, BTC, 17690)
		make_table(tab, "Panels", items=[watt, round_watt])
		make_table(tab, "Inverters", items=[inverter])
		page = printed_text(book.print_tables(tab, BTC))
		self.assertIn(frappe.utils.fmt_money(8.4, precision=2), page)  # 8.40, not 8
		self.assertIn(frappe.utils.fmt_money(8, precision=2), page)  # 8.00 in the same column
		self.assertIn(frappe.utils.fmt_money(17690, precision=0), page)
		self.assertNotIn(frappe.utils.fmt_money(17690, precision=2), page)  # a whole table stays whole

	def test_an_item_the_sheet_repeats_shows_once_where_it_last_shows(self):
		first, second = (make_item("SP-PB-" + frappe.generate_hash(length=6)).name for _ in range(2))
		items = [[first, "", "", "old offer"], [second, "", ""], [first, "", "", "new"]]
		spec = {"supplier": "", "items": items}
		rows = book._seed_items(spec)
		self.assertEqual([r["item_code"] for r in rows], [second, first])  # the newest at the bottom
		self.assertEqual(rows[-1]["description"], "new")

	def test_the_sheets_newest_offer_is_the_price_with_its_date(self):
		from unittest.mock import patch

		code = make_item("SP-PB-" + frappe.generate_hash(length=6)).name
		prices.set_price(code, COST, 7.9, supplier=SUPPLIER, price_date="2026-06-02")
		newest = [code, SUPPLIER, "", "panel", "", ["2026-12-02", 7.6]]
		tab = {"name": "_SP PB database", "tables": [{"title": "Panels", "supplier": "", "items": [newest]}]}
		with patch.object(book, "_seed_tab", return_value=tab):
			self.assertEqual(book.sheet_prices(tab["name"]), 1)
			self.assertEqual(book.sheet_prices(tab["name"]), 0)  # once is enough
		now = prices.latest_price(code, COST, supplier=SUPPLIER)
		self.assertEqual((now.rate, str(now.date)), (7.6, "2026-12-02"))

		older = [code, SUPPLIER, "", "panel", "", ["2026-04-05", 8.4]]
		tab["tables"][0]["items"] = [older]
		with patch.object(book, "_seed_tab", return_value=tab):
			self.assertEqual(book.sheet_prices(tab["name"]), 0)  # an older offer changes nothing
		self.assertEqual(prices.latest_price(code, COST, supplier=SUPPLIER).rate, 7.6)

	def test_the_unit_in_words_is_printed_before_the_price(self):
		tab = make_tab("_SP PB print unit").name
		code = make_item("SP-PB-" + frappe.generate_hash(length=6)).name
		prices.set_price(code, BTC, 5600)
		table = make_table(tab, "Fuses")
		table.append("items", {"item_code": code, "description": "fuse"})
		table.save()
		page = printed_text(book.print_tables(tab, BTC, extra=frappe.as_json(["unit"])))
		unit = frappe._(frappe.db.get_value("Item", code, "stock_uom"))
		price = frappe.utils.fmt_money(5600, precision=0)
		self.assertIn(unit, page)
		# the price is the last column on the left: the unit comes before it (20-12-2026)
		self.assertLess(page.index(f">{unit}<"), page.index(price))

	def test_a_row_a_column_and_a_table_are_deleted_on_the_list(self):
		tab = make_tab("_SP PB delete").name
		first, second = (make_item("SP-PB-" + frappe.generate_hash(length=6)).name for _ in range(2))
		table = make_table(tab, "Pipes", spec_columns="الضغط | الطول")
		for code, specs in ((first, "20 بار | 6 م"), (second, "16 بار | 4 م")):
			table.append("items", {"item_code": code, "specs": specs})
		table.save()
		row = next(r["row_name"] for r in book.get_tab(tab)["tables"][0]["rows"] if r["item_code"] == first)
		frappe.set_user(self.aya)  # the pricing manager edits the tables
		book.delete_row(row)
		book.delete_column(table.name, "الضغط")
		table.reload()
		self.assertEqual([r.item_code for r in table.items], [second])
		self.assertEqual((table.spec_columns, table.items[0].specs), ("الطول", "4 م"))
		self.assertTrue(frappe.db.exists("Item", first))  # the item stays
		self.assertRaises(frappe.PermissionError, book.delete_table, table.name)  # the admin's
		frappe.set_user(self.camelia)
		self.assertRaises(frappe.PermissionError, book.delete_column, table.name, "x")
		frappe.set_user("Administrator")
		book.delete_table(table.name)
		self.assertFalse(frappe.db.exists(book.TABLE, table.name))

	def test_a_printed_quote_is_saved_in_the_customers_file_or_a_folder(self):
		from unittest.mock import patch

		from smart_power.sp_core import library as lib
		from smart_power.sp_sales import case_archive
		from smart_power.tests.test_case_archive import stand_in_pdf
		from smart_power.tests.utils import make_quotation

		tab = make_tab("_SP PB save").name
		code = make_item("SP-PB-" + frappe.generate_hash(length=6)).name
		prices.set_price(code, BTC, 650)
		table = make_table(tab, "مواسير IDOL")
		table.append("items", {"item_code": code, "description": "ماسورة 3 بوصة 17 بار"})
		table.save()
		if not frappe.db.exists(lib.SECTION, {"local_folder": case_archive.ROOT_FOLDER}):
			root = {"section_name": "عروض الأسعار", "local_folder": case_archive.ROOT_FOLDER}
			frappe.get_doc({"doctype": lib.SECTION, **root}).insert(ignore_permissions=True)
		folder = frappe.get_doc({"doctype": lib.SECTION, "section_name": f"_Lists {tab}"}).insert().name
		case = frappe.get_doc("SP Case", make_quotation().sp_case)
		with patch("frappe.utils.pdf.get_chrome_pdf", side_effect=stand_in_pdf):
			saved = book.save_print(tab, BTC, quote=1, case=case.name)
			self.assertEqual(saved["section"], case_archive.folder_of(case))  # the customer's folder
			quote = frappe._("Supply Quotation Only")
			self.assertTrue(saved["title"].startswith(f"{quote} - مواسير IDOL - "))
			self.assertEqual(frappe.db.get_value(lib.FILE, saved["name"], "kind"), case_archive.QUOTE_KIND)
			again = book.save_print(tab, BTC, section=folder)
			self.assertEqual((again["section"], again["file_name"]), (folder, f"{again['title']}.pdf"))
			frappe.set_user(self.camelia)  # reads the list, uploads to no folder
			self.assertRaises(frappe.PermissionError, book.save_print, tab, BTC, section=folder)
			files = frappe.db.count(lib.FILE)
			made = book.print_pdf(tab, BTC)  # on the laptop: the PDF only, nothing kept in the system
			# the header and the footer edge to edge: Frappe's own margins are 15 mm (1-1-2027)
			options = frappe.utils.pdf.get_chrome_pdf.call_args.args[2]
			self.assertEqual(options, case_archive.PAPER_MARGINS)
			self.assertTrue(made["file_name"].endswith(".pdf") and made["content"])
			self.assertEqual(frappe.db.count(lib.FILE), files)

	def test_the_admin_takes_a_full_copy_the_system_can_read(self):
		import base64

		from smart_power.sp_stock import price_copy, price_sheet

		tab = make_tab("_SP PB copy: all/in one").name
		code = make_item("SP-PB-" + frappe.generate_hash(length=6), sp_model="M-1").name
		prices.set_price(code, BTC, 120.5)
		prices.set_price(code, COST, 100, supplier=SUPPLIER)
		make_table(tab, "لستة أسعار تجربة", [code], rule_btc=0.25, rule_p1=0.33, spec_columns="بار | قطر")
		made = price_copy.full_copy()
		self.assertTrue(made["file_name"].startswith("لستة اسعار سمارت باور - "))
		(copied,) = [
			t for t in price_sheet.read_book(base64.b64decode(made["content"])) if "_SP PB copy" in t["tab"]
		]
		(table,) = copied["tables"]
		self.assertEqual(table["title"], "لستة أسعار تجربة")
		self.assertEqual(table["rule"], {"btc": 0.25, "p1": 0.33})
		(row,) = table["rows"]
		self.assertEqual((row["model"], row["supplier"]), ("M-1", SUPPLIER))
		self.assertEqual(row["prices"], {"btc": 120.5, "p1": 100})
		self.assertTrue(book.get_tabs()["can_copy"])
		frappe.set_user(self.aya)
		self.assertFalse(book.get_tabs()["can_copy"])
		self.assertRaises(frappe.PermissionError, price_copy.full_copy)

	def test_a_tab_is_added_and_deleted_with_its_tables_on_the_list(self):
		name = "_SP PB new tab " + frappe.generate_hash(length=6)
		frappe.set_user(self.aya)  # the pricing manager adds a tab, and does not delete one
		self.assertEqual(book.add_tab(f"  {name}  "), name)
		self.assertRaises(frappe.ValidationError, book.add_tab, name)  # there already
		code = make_item("SP-PB-" + frappe.generate_hash(length=6)).name
		table = make_table(name, "Fuses", [code])
		self.assertRaises(frappe.PermissionError, book.delete_tab, name)
		frappe.set_user("Administrator")
		self.assertEqual(book.delete_tab(name), 1)
		self.assertFalse(frappe.db.exists(book.TAB, name))
		self.assertFalse(frappe.db.exists(book.TABLE, table.name))
		self.assertTrue(frappe.db.exists("Item", code))  # the item stays
		frappe.set_user(self.camelia)
		self.assertRaises(frappe.PermissionError, book.add_tab, "x")

	def test_a_note_is_written_on_the_list(self):
		tab = make_tab("_SP PB notes").name
		code = make_item("SP-PB-" + frappe.generate_hash(length=6)).name
		table = make_table(tab, "Fuses", [code])
		row = book.get_tab(tab)["tables"][0]["rows"][0]["row_name"]
		self.assertEqual(book.set_note(row, "  ضمان سنة  "), "ضمان سنة")
		table.reload()
		self.assertEqual(table.items[0].note, "ضمان سنة")
		self.assertEqual(book.set_note(row, ""), "")  # an empty note clears it
		frappe.set_user(self.camelia)
		self.assertRaises(frappe.PermissionError, book.set_note, row, "x")

	def test_a_printed_title_carries_no_date(self):
		sheet = "لستة اسعار مواسير Sudarshan بتاريخ 4-4-2026"
		self.assertEqual(book.print_title(sheet), "لستة اسعار مواسير Sudarshan")
		self.assertEqual(book.print_title("مواتير ستار ابرو 30/8/2025"), "مواتير ستار ابرو")
		self.assertEqual(book.print_title("طلمبات SP 15/6"), "طلمبات SP 15/6")
		tab = make_tab("_SP PB plain titles").name
		self.assertEqual(make_table(tab, "طلمبات لوبي 18-8-2026").title, "طلمبات لوبي")  # saved without it

	def test_an_item_the_system_had_not_is_made_and_put_where_the_sheet_has_it(self):
		from unittest.mock import patch

		tab = make_tab("_SP PB drive items").name
		first, last = (make_item("SP-PB-" + frappe.generate_hash(length=6)).name for _i in range(2))
		table = make_table(tab, "Fuses", [first, last])
		code = "SP-PB-NEW-" + frappe.generate_hash(length=6).upper()
		group = frappe.db.get_value("Item", first, "item_group")
		new = {
			"code": code,
			"name": "فيوز بالهولدر 25 أمبير " + "x" * 200,  # longer than a name field holds
			"group": group,
			"uom": "Nos",
			"brand": "_SP PB Brand",
			"model": "FUSE-SET-25A",
			"supplier": SUPPLIER,
			"prices": {"date": "2026-12-02", "btc": 120, "btb": 110, "list": 130},
		}
		rows = [[c, "", "", c, ""] for c in (first, code, last)]
		data = {
			"tabs": [{"name": tab, "tables": [{"title": "Fuses", "supplier": "", "items": rows}]}],
			"new_items": [new],
			"linked_items": [],
		}
		with patch.object(book.frappe, "get_file_json", return_value=data):
			self.assertEqual(book.make_sheet_items(), [code])
			self.assertEqual(book.make_sheet_items(), [])  # once
			self.assertEqual(book.add_sheet_rows(tab), 1)
			self.assertEqual(book.add_sheet_rows(tab), 0)
		item = frappe.get_doc("Item", code)
		made = (item.brand, item.stock_uom, item.sp_main_supplier)
		self.assertEqual(made, ("_SP PB Brand", "Nos", SUPPLIER))
		self.assertEqual(item.description, new["name"])
		self.assertEqual(prices.latest_price(code, BTC).rate, 120)
		self.assertEqual(str(prices.latest_price(code, BTC).date), "2026-12-02")
		table.reload()
		self.assertEqual([r.item_code for r in table.items], [first, code, last])

	def test_the_sheets_tabs_are_seeded_once_in_its_order(self):
		if frappe.db.count(book.TAB):
			self.skipTest("the price list already has tabs on this site")
		self.assertGreater(book.seed_price_book(), 0)
		data = frappe.get_file_json(book.SEED_FILE)
		names = [t["name"] for t in data["tabs"]]
		self.assertEqual([t["name"] for t in book.get_tabs()["tabs"]], names)
		self.assertTrue(frappe.db.get_value(book.TAB, "بطاريات", "order_rest_by_date"))
		self.assertEqual(book.seed_price_book(), 0)
