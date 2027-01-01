"""«المشروعات»: a project's costs, terms, stages and photos, and who sees what (28-12-2026)."""

import json
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_months, today

from smart_power.sp_core import library as lib
from smart_power.sp_core.setup.seed import seed_list_values
from smart_power.sp_sales.quotation import approve_version
from smart_power.sp_stations import project_board as pb
from smart_power.sp_stations import project_file as pf
from smart_power.sp_stations import project_incentive as pi
from smart_power.sp_stations import project_stages as ps
from smart_power.sp_stations import project_statement as statement
from smart_power.sp_stations import project_terms as pt
from smart_power.sp_stations import station_tabs as st
from smart_power.sp_stations.contract import make_contract
from smart_power.sp_stock import warehouses as wh
from smart_power.tests.test_staff_payroll import employee
from smart_power.tests.test_station import COMPANY, receive
from smart_power.tests.utils import load_erpnext_test_data, make_quotation, make_user, sign_contract

load_erpnext_test_data()

PANEL, OTHER = "_Test Item", "_Test Item 2"
SURVEY, PANELS = "Site Stage-SURVEY", "Site Stage-PANELS"


class TestProjectBoard(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		wh.seed_warehouses(COMPANY)
		seed_list_values()
		st.seed_tab_access(force=True)
		cls.admin = make_user("sp.pb.admin@example.com", ("admin",))
		cls.amira = make_user("sp.pb.amira@example.com", ("contract_manager", "project_manager"))
		cls.camelia = make_user("sp.pb.camelia@example.com", ("followup_all",))
		cls.mostafa = make_user("sp.pb.mostafa@example.com", ("installation_manager",))
		cls.aya = make_user("sp.pb.aya@example.com", ("quote_creator", "catalog_manager"))
		cls.maha = make_user("sp.pb.maha@example.com", ("quote_creator", "marketing_agent"))

	def setUp(self):
		self.addCleanup(frappe.set_user, "Administrator")
		self.station = self.make_station()

	def make_station(self):
		"""40 panels sold at 5,000, their cost 4,000: 200,000 in two payments; the first is paid."""
		quote = make_quotation(rate=5000, valid_days=3, save=False)
		quote.items[0].qty = 40
		quote.insert()
		quote.submit()
		approve_version(quote.name)
		result = make_contract(quote.sp_case)
		so = frappe.get_doc("Sales Order", result["sales_order"])
		so.payment_terms_template = None
		so.set("payment_schedule", [])
		for month in range(2):
			row = {"due_date": add_months(today(), month), "invoice_portion": 50, "payment_amount": 100000}
			so.append("payment_schedule", row)
		so.save()
		sign_contract(so)
		station = frappe.get_doc("SP Station", result["station"])
		line = {
			"item_code": PANEL,
			"quotation_item": quote.items[0].name,
			"qty": 40,
			"rate": 5000,
			"cost": 4000,
		}
		self.freeze(station, {"lines": [line], "total_cost": 160000})
		receive(station, 100000)
		# the quote is Amira's: she opens her own projects only (30-12-2026)
		frappe.db.set_value("SP Case", station.case, "quote_creator", self.amira)
		return frappe.get_doc("SP Station", station.name)

	def freeze(self, station, snapshot):
		frappe.db.set_value("SP Station", station.name, "estimated_cost_snapshot", json.dumps(snapshot))

	def as_user(self, user, action, *args, **kw):
		frappe.set_user(user)
		try:
			return action(*args, **kw)
		finally:
			frappe.set_user("Administrator")

	def project(self, user):
		return self.as_user(user, pb.project, self.station.name)

	def stage(self, user, stage):
		return next(s for s in self.project(user)["stages"] if s["stage"] == stage)

	def tie_second_payment(self, stage):
		row = self.project(self.amira)["terms"][1]["name"]
		self.as_user(self.amira, pb.tie_payment, self.station.name, row, stage)

	def test_the_actual_cost_is_written_against_the_estimate(self):
		costs = self.project(self.admin)["costs"]
		self.assertEqual((costs["estimated"], costs["actual"], costs["waiting"]), (160000, 0, 1))
		self.assertEqual(costs["profit"], 40000)
		key = costs["lines"][0]["key"]
		self.assertIsNone(costs["lines"][0]["actual"])
		save = {"key": key, "item": "x", "actual_amount": 150000, "supplier_paid": 90000}
		self.as_user(self.admin, pb.save_cost, self.station.name, save)
		self.as_user(self.admin, pb.save_cost, self.station.name, {**save, "actual_amount": 155000})
		extra = {"item": "نقل إضافي", "actual_amount": 2000}
		self.as_user(self.admin, pb.save_cost, self.station.name, extra)
		costs = self.project(self.admin)["costs"]
		self.assertEqual(len(costs["lines"]), 2)  # written again, not added
		self.assertEqual((costs["estimated"], costs["actual"], costs["waiting"]), (160000, 157000, 0))
		self.assertEqual((costs["profit"], costs["supplier_paid"]), (43000, 90000))
		self.as_user(self.admin, pb.delete_cost, self.station.name, costs["lines"][1]["name"])
		self.assertEqual(self.project(self.admin)["costs"]["actual"], 155000)

	def test_a_change_order_is_in_the_costs(self):
		snapshot = json.loads(self.station.estimated_cost_snapshot)
		off = {"item_code": PANEL, "qty": -5, "rate": 5000, "cost": 4000}
		more = {"item_code": OTHER, "qty": 2, "rate": 900, "cost": 700}
		snapshot["change_orders"] = [{"name": "CO-TEST", "lines": [off, more], "cost": -18600}]
		self.freeze(self.station, snapshot)
		lines = self.project(self.admin)["costs"]["lines"]
		self.assertEqual(
			[(r["qty"], r["estimated"], r["returned"]) for r in lines], [(35, 140000, 5), (2, 1400, 0)]
		)
		self.assertEqual(lines[1]["change_order"], "CO-TEST")

	def test_a_project_with_no_cost_is_not_in_the_profit(self):
		"""Eng. Mohamed, 30-12-2026: a cost not written is not counted as profit."""

		def year():
			years = self.as_user(self.admin, pb.totals)["years"]
			return next(y for y in years if y["year"] == pb._year(self.station))

		before = year()
		snapshot = json.loads(self.station.estimated_cost_snapshot)
		snapshot["lines"][0]["cost"] = 0
		snapshot["total_cost"] = 0
		self.freeze(self.station, snapshot)
		costs = self.project(self.admin)["costs"]
		self.assertEqual((costs["profit"], costs["bare"]), (None, 1))
		after = year()
		self.assertEqual(before["profit"] - after["profit"], 40000)
		self.assertEqual(after["no_cost"] - before["no_cost"], 1)
		self.assertEqual(after["agreed"], before["agreed"])
		# one cost added during the work does not make the rest known
		extra = {"item": "x", "actual_amount": 2000}
		self.as_user(self.admin, pb.save_cost, self.station.name, extra)
		self.assertIsNone(self.project(self.admin)["costs"]["profit"])
		# written, then corrected
		line = costs["lines"][0]
		for cost in (3000, 4500):
			save = {"key": line["key"], "item": line["item"], "unit_cost": cost}
			self.as_user(self.admin, pb.save_cost, self.station.name, save)
		costs = self.project(self.admin)["costs"]
		self.assertEqual((costs["estimated"], costs["profit"], costs["bare"]), (180000, 18000, 0))
		self.assertEqual(year()["no_cost"], before["no_cost"])

	def test_who_sees_the_costs_and_the_money(self):
		seen = self.project(self.camelia)
		self.assertIsNone(seen["costs"])
		# the collection: what remains and the way of payment, and no more
		self.assertIsNone(seen["contract"])
		self.assertEqual((seen["payments"]["remaining"], seen["payments"]["rows"]), (100000, None))
		self.assertNotIn("paid", seen["payments"])
		self.assertEqual(len(seen["terms"]), 2)
		hers = self.project(self.amira)
		self.assertEqual((hers["contract"]["net"], hers["payments"]["paid"]), (200000, 100000))
		self.assertEqual(hers["estimate"]["estimated"], 160000)
		self.assertEqual((hers["costs"], hers["incentive"]), (None, None))
		self.assertNotIn("actual", hers["estimate"]["lines"][0])
		self.assertTrue(seen["stages"])
		self.assertFalse(seen["rights"]["add_photos"])
		site = self.project(self.mostafa)
		self.assertEqual([site[part] for part in ("costs", "contract", "payments", "terms")], [None] * 4)
		self.assertTrue(site["rights"]["add_photos"])
		for user in (self.camelia, self.mostafa, self.amira):
			with self.assertRaises(frappe.PermissionError):
				self.as_user(user, pb.save_cost, self.station.name, {"item": "x", "actual_amount": 1})

	def test_each_opens_their_own_projects(self):
		"""Eng. Mohamed, 30-12-2026: Amira and Aya theirs, the marketing none."""

		def listed(user):
			data = self.as_user(user, pb.register, search=self.station.name)
			return [p["name"] for m in data["months"] for p in m["projects"]]

		for user in (self.admin, self.amira, self.camelia, self.mostafa):
			self.assertEqual(listed(user), [self.station.name], user)
		for user in (self.aya, self.maha):
			self.assertEqual(listed(user), [], user)
			with self.assertRaises(frappe.PermissionError):
				self.project(user)
		frappe.db.set_value("SP Case", self.station.case, "quote_creator", self.aya)
		self.assertEqual(listed(self.aya), [self.station.name])
		self.assertEqual(self.project(self.aya)["estimate"]["estimated"], 160000)
		self.assertEqual(listed(self.amira), [])
		frappe.db.set_value("SP Case", self.station.case, "quote_creator", self.maha)
		self.assertEqual(listed(self.maha), [])

	def test_the_way_of_payment_is_changed_by_the_agreement(self):
		"""Eng. Mohamed, 30-12-2026: a payment put off or added, with what it is based on."""
		first, second = self.project(self.admin)["terms"]
		kept = {"name": first["name"], "due_date": first["due_date"], "amount": 100000}
		new = [
			{"due_date": add_months(today(), 2), "amount": 60000, "description": "بعد التركيب"},
			{"due_date": add_months(today(), 3), "amount": 40000},
		]

		def change(rows, basis="اجتماع المكتب", user=self.admin):
			return self.as_user(user, pt.save_terms, self.station.name, rows, basis)

		with self.assertRaises(frappe.PermissionError):
			change([kept, *new], user=self.amira)
		with self.assertRaises(frappe.MandatoryError):
			change([kept, *new], basis=" ")
		for wrong in (
			[kept],
			[kept, new[0], {**new[1], "due_date": new[0]["due_date"]}],
			[kept, {**new[0], "amount": 0}],
		):
			with self.assertRaises(frappe.ValidationError):
				change(wrong)
		change([kept, *new])
		now = self.project(self.admin)
		self.assertEqual([t["amount"] for t in now["terms"]], [100000, 60000, 40000])
		self.assertEqual([t["status"] for t in now["terms"]], ["Paid", "Due", "Due"])
		self.assertNotIn(second["name"], [t["name"] for t in now["terms"]])
		[log] = now["terms_changes"]
		self.assertEqual(log["basis"], "اجتماع المكتب")
		self.assertEqual((len(log["before"]), len(log["after"])), (2, 3))
		self.station.reload()
		self.assertEqual(str(self.station.next_due_date), str(add_months(today(), 2)))
		self.assertEqual(self.station.agreed_amount, 200000)

	def test_the_staffs_incentive_is_due_when_the_customer_has_paid(self):
		"""Eng. Mohamed, 30-12-2026: a part of the profit, shared out, and paid with the month's salary."""
		one, two = employee("SP Incentive One", 5000), employee("SP Incentive Two", 5000)
		shares = [
			{"employee": one, "share_type": "Percent", "share_value": 50},
			{"employee": two, "share_type": "Amount", "share_value": 1000},
		]
		values = {"pool_type": "Percent", "pool_value": 10, "shares": shares}
		with self.assertRaises(frappe.PermissionError):
			self.as_user(self.amira, pi.save, self.station.name, values)
		for wrong in (
			{"pool_value": 101},
			{"pool_type": "Amount", "pool_value": 50000},
			{"shares": shares + shares},
		):
			with self.assertRaises(frappe.ValidationError):
				self.as_user(self.admin, pi.save, self.station.name, {**values, **wrong})
		self.as_user(self.admin, pi.save, self.station.name, values)
		shown = self.project(self.admin)["incentive"]
		self.assertEqual((shown["pool"], shown["due_on"]), (4000, None))
		self.assertEqual([s["amount"] for s in shown["shares"]], [2000, 1000])
		self.assertEqual(pi.due_for(one, today()), 0)

		def of_one(user):
			told = self.as_user(user, pb.register, year=pb._year(self.station))["incentives"]
			return told and next(s for s in told["staff"] if s["name"] == shown["shares"][0]["name"])

		self.assertEqual((of_one(self.admin)["waits"], of_one(self.admin)["due"]), (2000, 0))
		for user in (self.amira, self.camelia, self.mostafa):  # the admin's only
			self.assertIsNone(of_one(user))
		receive(self.station, 100000)
		self.assertEqual((pi.due_for(one, today()), pi.due_for(two, today())), (2000, 1000))
		self.assertEqual(pi.due_for(one, add_months(today(), -1)), 0)
		self.assertEqual((of_one(self.admin)["waits"], of_one(self.admin)["due"]), (0, 2000))
		payroll = frappe._dict(name="SP-TEST-PAYROLL", month=today(), lines=[frappe._dict(employee=one)])
		pi.mark(payroll)
		self.assertEqual((pi.due_for(one, today()), pi.due_for(two, today())), (0, 1000))
		with self.assertRaises(frappe.ValidationError):
			self.as_user(self.admin, pi.save, self.station.name, values)
		pi.unmark(payroll)
		self.assertEqual(pi.due_for(one, today()), 2000)
		self.as_user(self.admin, pi.remove, self.station.name)
		self.assertFalse(self.project(self.admin)["incentive"]["set"])

	def test_the_customers_statement(self):
		"""Eng. Mohamed, 1-1-2027: the agreed price, the way of payment, the payments and what remains."""
		said = self.as_user(self.camelia, lambda: statement.figures(statement.project(self.station.name)))
		self.assertEqual((said["agreed"], said["paid"], said["remaining"]), (200000, 100000, 100000))
		self.assertEqual([(t["amount"], t["left"]) for t in said["terms"]], [(100000, 0), (100000, 100000)])
		self.assertEqual(said["next"]["name"], said["terms"][1]["name"])
		self.assertEqual(sum(r["amount"] for r in said["rows"]), said["paid"])
		self.assertEqual(said["rows"][-1]["left"], said["remaining"])
		paper = statement.page(self.station)
		self.assertIn("100,000", paper)
		self.assertNotIn("160,000", paper)  # never the cost
		for user, sees in (
			(self.admin, True),
			(self.amira, True),
			(self.camelia, True),
			(self.mostafa, False),
		):
			self.assertEqual(self.project(user)["can_statement"], sees, user)
		for user in (self.mostafa, self.maha):
			with self.assertRaises(frappe.PermissionError):
				self.as_user(user, statement.project, self.station.name)
		# a payment not confirmed is said apart, and a name with a slash in it is a good file name
		rows = [
			frappe._dict(status="Pending", amount=500, work_date=today(), method="Cash", third_party=None),
			frappe._dict(status="Rejected", amount=700, work_date=today(), method="Cash", third_party=None),
		]
		self.assertEqual([r["amount"] for r in statement._waiting(rows)], [500])
		frappe.db.set_value("SP Station", self.station.name, "customer_name", "A/B")
		with patch("smart_power.sp_sales.case_archive._pdf", return_value=b"%PDF"):
			made = self.as_user(self.camelia, statement.make, self.station.name)
		self.assertIn("A-B", made["file_name"])

	def test_the_register_sends_each_what_they_see(self):
		def mine(user):
			data = self.as_user(user, pb.register, search=self.station.name)
			return next(p for m in data["months"] for p in m["projects"] if p["name"] == self.station.name)

		admin = mine(self.admin)
		self.assertEqual((admin["agreed"], admin["paid"], admin["remaining"]), (200000, 100000, 100000))
		self.assertEqual((admin["estimated"], admin["profit"]), (160000, 40000))
		self.assertNotIn("estimated", mine(self.camelia))
		self.assertEqual(mine(self.camelia)["remaining"], 100000)
		self.assertFalse({"agreed", "paid"} & set(mine(self.camelia)))
		self.assertFalse({"agreed", "paid", "profit"} & set(mine(self.mostafa)))
		year = self.as_user(self.admin, pb.register, year=admin["year"])
		self.assertEqual((year["year"], admin["number"]), (admin["year"], pb._number(self.station.name)))
		# the screen opens on no year, and the browser sends that as an empty text
		opened = self.as_user(self.admin, pb.register, year="", search="")
		self.assertEqual(opened["year"], opened["years"][0])

	def test_the_total_of_every_year(self):
		def mine(user):
			return next(y for y in self.as_user(user, pb.totals)["years"] if y["year"] == year)

		year = self.project(self.admin)["year"]
		before = mine(self.admin)
		self.station = self.make_station()
		after = mine(self.admin)
		more = {key: after[key] - before[key] for key in ("projects", *pb.TOTALS)}
		money = {"agreed": 200000, "paid": 100000, "remaining": 100000, "estimated": 160000, "actual": 0}
		self.assertEqual(more, {"projects": 1, **money, "profit": 40000})
		self.assertEqual(after["kw"] - before["kw"], frappe.utils.flt(self.station.capacity_kw_total))
		self.assertFalse({"estimated", "actual", "profit"} & set(mine(self.camelia)))
		self.assertFalse(set(pb.TOTALS) & set(mine(self.mostafa)))
		frappe.db.set_value("SP Station", self.station.name, "status", "Cancelled")
		self.assertEqual(mine(self.admin), before)

	def test_a_stage_waits_for_the_payment_before_it(self):
		self.tie_second_payment(PANELS)
		self.assertFalse(self.stage(self.camelia, SURVEY)["due"])
		self.assertEqual(self.stage(self.camelia, PANELS)["due"], 100000)
		self.assertIs(self.stage(self.mostafa, PANELS)["due"], True)  # that it is due, not how much
		with self.assertRaises(frappe.MandatoryError):
			self.as_user(self.mostafa, pb.save_stage, self.station.name, PANELS, "Started")
		self.as_user(
			self.mostafa,
			pb.save_stage,
			self.station.name,
			PANELS,
			"Started",
			unpaid_reason="باتفاق مع الإدارة",
		)
		self.assertEqual(self.stage(self.camelia, PANELS)["unpaid_reason"], "باتفاق مع الإدارة")
		receive(self.station, 100000)
		self.assertFalse(self.stage(self.camelia, PANELS)["due"])
		self.as_user(self.mostafa, pb.save_stage, self.station.name, PANELS, "Done")
		stage = self.stage(self.camelia, PANELS)
		self.assertEqual((stage["status"], stage["unpaid_reason"]), ("Done", None))

	def test_only_the_contracts_team_ties_a_payment(self):
		row = self.project(self.camelia)["terms"][0]["name"]
		for user in (self.camelia, self.mostafa):
			with self.assertRaises(frappe.PermissionError):
				self.as_user(user, pb.tie_payment, self.station.name, row, PANELS)

	def test_the_photos_of_a_stage(self):
		with self.assertRaises(frappe.PermissionError):
			self.as_user(self.camelia, pb.open_stage, self.station.name, PANELS)
		name = self.as_user(self.mostafa, pb.open_stage, self.station.name, PANELS)
		self.assertEqual(self.as_user(self.mostafa, pb.open_stage, self.station.name, PANELS), name)
		photo = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "sp-pb-photo.txt",
				"content": f"photo {name}",
				"attached_to_doctype": "SP Project Stage",
				"attached_to_name": name,
				"is_private": 1,
			}
		).insert()
		shown = self.stage(self.camelia, PANELS)["photos"]
		self.assertEqual([f["name"] for f in shown], [photo.name])
		doc = frappe.get_doc("SP Project Stage", name)
		self.assertTrue(pb.stage_has_permission(doc, "read", self.camelia))
		self.assertFalse(pb.stage_has_permission(doc, "write", self.camelia))
		self.assertTrue(pb.stage_has_permission(doc, "write", self.mostafa))
		with self.assertRaises(frappe.PermissionError):
			self.as_user(self.camelia, pb.file, self.station.name, "not-a-file-of-it")

	def test_a_receipt_is_of_the_sale_not_of_the_photos(self):
		self.assertEqual(
			lib.audience_of({"kind": lib.RECEIPT_KIND, "file": "/private/files/a.jpg"}), lib.SALE
		)

	def labels(self, user):
		return [(s["number"], s["label"]) for s in self.project(user)["stages"]]

	def test_a_stage_of_the_projects_own_takes_its_number(self):
		ready = self.labels(self.amira)
		self.assertEqual(ready[0][0], 1)
		own = self.as_user(self.amira, ps.add_stage, self.station.name, "استلام الموقع", 3)
		now = self.labels(self.amira)
		self.assertEqual(now[2], (3, "استلام الموقع"))
		self.assertEqual([n for n, _l in now], list(range(1, len(ready) + 2)))
		self.assertEqual([label for _n, label in now if label != "استلام الموقع"], [x for _n, x in ready])
		# number 0 comes before them all, and the others keep their numbers
		self.as_user(self.amira, ps.add_stage, self.station.name, "الاتفاق", 0)
		self.assertEqual(self.labels(self.amira)[:2], [(0, "الاتفاق"), (1, ready[0][1])])
		with self.assertRaises(frappe.DuplicateEntryError):
			self.as_user(self.amira, ps.add_stage, self.station.name, "الاتفاق")
		# a payment is tied to it, and it is recorded with its day, like any stage
		self.tie_second_payment(own)
		self.assertEqual(self.stage(self.camelia, own)["due"], 100000)
		self.as_user(self.mostafa, pb.save_stage, self.station.name, own, "Done", unpaid_reason="باتفاق")
		stage = self.stage(self.mostafa, own)
		self.assertEqual((stage["status"], str(stage["done_on"])), ("Done", today()))
		self.assertEqual(pb._where([self.station])[self.station.name]["label"], "استلام الموقع")
		# another project does not have it
		other = self.make_station()
		self.assertNotIn(
			own, [s["stage"] for s in self.as_user(self.amira, pb.project, other.name)["stages"]]
		)
		with self.assertRaises(frappe.ValidationError):
			self.as_user(self.mostafa, pb.save_stage, other.name, own, "Done")

	def test_the_projects_stages_written_in_place_of_the_ready_ones(self):
		ready = self.labels(self.amira)
		self.as_user(self.mostafa, pb.save_stage, self.station.name, PANELS, "Started")
		text = "\n".join(("الاتفاق", "", "التوريد ", "الاستلام"))
		self.as_user(self.amira, ps.write_stages, self.station.name, text, 0)
		now = self.labels(self.amira)
		self.assertEqual([n for n, _l in now], [0, 1, 2, 3])
		self.assertEqual([label for _n, label in now[1:]], ["الاتفاق", "التوريد", "الاستلام"])
		self.assertEqual(self.project(self.amira)["stages"][0]["stage"], PANELS)  # it was started: it stays
		own = self.project(self.amira)["stages"][3]["stage"]
		self.as_user(
			self.amira, pb.save_stage, self.station.name, own, note="x", number=1, label="استلام العميل"
		)
		self.assertEqual(self.labels(self.amira)[1], (1, "استلام العميل"))
		self.as_user(self.amira, ps.restore, self.station.name)
		self.assertEqual(self.labels(self.amira), ready)

	def test_a_stage_is_taken_off_unless_it_is_used(self):
		self.as_user(self.amira, ps.take_off, self.station.name, SURVEY)
		stages = self.project(self.amira)["stages"]
		self.assertNotIn(SURVEY, [s["stage"] for s in stages])
		self.assertEqual(stages[0]["number"], 1)
		self.tie_second_payment(PANELS)
		with self.assertRaises(frappe.ValidationError):
			self.as_user(self.amira, ps.take_off, self.station.name, PANELS)
		for action, args in ((ps.add_stage, ("x",)), (ps.write_stages, ("x",)), (ps.restore, ())):
			with self.assertRaises(frappe.PermissionError):
				self.as_user(self.mostafa, action, self.station.name, *args)

	def test_the_customers_file_is_in_the_project(self):
		file = self.as_user(self.admin, pf.customer_file, self.station.name)
		self.assertEqual(
			[v["name"] for v in file["versions"] if v["agreed"]], [self.station.quotation_accepted]
		)
		self.assertTrue(file["request"])
		self.assertTrue(file["can_add"])
		site = self.as_user(self.mostafa, pf.customer_file, self.station.name)
		self.assertEqual(site["versions"], [])  # no money for who does not see the project's
		self.assertFalse([f for f in site["files"] if f["type"] in lib.COST_TYPES])
		quote = self.project(self.admin)["contract"]["quote"]
		self.assertEqual(quote["name"], self.station.quotation_accepted)
		self.assertTrue(quote["pdf"])
		self.assertIsNone(quote["sheet"])
