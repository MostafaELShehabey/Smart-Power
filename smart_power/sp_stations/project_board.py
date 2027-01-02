"""«المشروعات» (Eng. Mohamed, 28-12-2026): the projects as his account sheet «كشف حساب» keeps them.

    register(year)      a year's projects by month, as the sheet «ميزان الحركة»: the number, the
                        customer, agreed, paid, remaining, the costs and the profit
    project(station)    one project's screen: the costs, estimated against actual, line by line; the
                        agreed price with what was added to it or taken off; the customer's payments
                        with their receipts; the agreed terms; the stages of the work with their photos

A project is an SP Station: it opens by itself when the deposit is confirmed (deposit.py).

The estimated costs are the price analysis, frozen at the deposit, with the change orders. What each
line really cost is written against it (SP Project Cost) when it is done, and so is a cost that was
not in the analysis. The books' own actual cost (costing.actual_cost) is shown beside their total.

Who sees which projects, and what of each, is the admin's table in Smart Power Settings, «Station Tabs by
Role» (project_rights); the photos by its «See Photos» and «Add Photos». Without amounts a stage says only
that something is still due before it.

A stage starts once what is due before it is paid: an instalment of the contract is tied to the stage
it is due before. To go on without it, the reason is written, and it stays on the stage. A project has the
list's stages, or stages of its own among them or in their place (project_stages, 30-12-2026).
"""

import json
import os
import re

import frappe
from frappe import _
from frappe.utils import cint, flt, get_fullname, getdate, today

from smart_power.sp_core.search_key import key_of
from smart_power.sp_stations import project_rights as pr
from smart_power.sp_stations import station_tabs as st

STATION, STAGE, COST, SURVEY, LOG = (
	"SP Station",
	"SP Project Stage",
	"SP Project Cost",
	"SP Site Survey",
	"SP Site Daily Log",
)
SO, ROW, PAYMENT, CHANGE_ORDER = "Sales Order", "Payment Schedule", "SP Customer Payment", "SP Change Order"
VALUE, STAGES = "SP List Value", "Site Stage"
OWN = "Own Stage"  # a stage written for one project, not in the list of every project
SURVEY_STAGE = "SURVEY"
FIRST_PLACE = 2  # sp-allow-number: the place of stage number 1, as number 0 comes before it
STARTED, DONE, SKIPPED = "Started", "Done", "Skipped"
STATUSES = (STARTED, DONE, SKIPPED)
CANCELLED = "Cancelled"
PLAN_ROLES = ("SP Project Manager", "SP Admin", "System Manager")  # who writes a project's own stages
SEE_PHOTOS, ADD_PHOTOS = "see_photos", "add_photos"  # the columns of «Station Tabs by Role»
READ_PTYPES = (None, "read", "select", "print", "email", "report", "export", "share")
TERMS_ROLES = ("SP Contract Manager", "SP Project Manager", "SP Admin", "System Manager")
ALL_ROLES = ("SP Admin", "System Manager")
WRITTEN = ("actual_amount", "supplier_paid", "done_on", "paid_on", "note")  # of a cost's actual
ROUNDING = 0.005  # sp-allow-number: half a piastre
# what the browser shows in its place; anything else is only downloaded
SHOWN = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".heic", ".mp4", ".webm", ".mov", ".m4v", ".pdf")


# ---------------------------------------------------------------- who sees what


def photo_right(right: str, user: str | None = None) -> bool:
	"""Whether the user's roles see, or add, the photos of the stages."""
	user = user or frappe.session.user
	roles = set(frappe.get_roles(user))
	if user == "Administrator" or roles & set(ALL_ROLES):
		return True
	rows = frappe.get_cached_doc(st.SETTINGS).get(st.ACCESS_TABLE) or []
	return any(cint(r.get(right)) for r in rows if r.role in roles)


def _rights() -> dict:
	"""What this user sees of any project they open."""
	return {
		**pr.rights(),
		"photos": photo_right(SEE_PHOTOS),
		"add_photos": photo_right(ADD_PHOTOS),
	}


def _station(station: str):
	doc = frappe.get_doc(STATION, station)
	doc.check_permission("read")
	if not pr.opens(doc):
		frappe.throw(_("This project is not one of yours."), frappe.PermissionError)
	return doc


def stage_query_conditions(user: str | None = None, doctype: str | None = None) -> str:
	"""permission_query_conditions for SP Project Stage: those of the projects the user sees."""
	from smart_power.permissions import station_query_conditions

	if not photo_right(SEE_PHOTOS, user):
		return "1=0"
	where = station_query_conditions(user)
	return (
		f"`tabSP Project Stage`.station in (select name from `tabSP Station` where {where})" if where else ""
	)


def stage_has_permission(doc, ptype: str | None = None, user: str | None = None) -> bool:
	"""has_permission for SP Project Stage, and by it for the photos attached to it."""
	right = SEE_PHOTOS if ptype in READ_PTYPES else ADD_PHOTOS
	if not photo_right(right, user):
		return False
	return not doc.station or bool(frappe.has_permission(STATION, "read", doc.station, user=user))


# ---------------------------------------------------------------- the costs


def _names(doctype: str, parents: list) -> dict:
	fields = ["name", "parent", "idx", "item_name", "qty"]
	if doctype == "Quotation Item":
		fields.append("uom")
	rows = frappe.get_all(doctype, {"parent": ("in", parents or [""])}, fields)
	return {(r.parent, r.idx): r for r in rows} | {r.name: r for r in rows}


def cost_lines(doc) -> list[dict]:
	"""The project's lines, each with its estimated cost and what it really cost (None until written).
	What a change order took off the contract comes off its own line; what it added is a line."""
	snapshot = json.loads(doc.estimated_cost_snapshot or "{}")
	written = {}
	extras = []
	fields = ["name", "line_key", "item_name", "actual_amount", "done_on", "supplier_paid", "paid_on", "note"]
	for r in frappe.get_all(COST, {"station": doc.name}, fields, order_by="creation asc"):
		if r.line_key:
			written[r.line_key] = r
		else:
			extras.append(r)
	sold = _names("Quotation Item", [doc.quotation_accepted])
	lines = []
	for idx, r in enumerate(snapshot.get("lines") or [], start=1):
		row = sold.get(r.get("quotation_item")) or sold.get((doc.quotation_accepted, idx)) or {}
		lines.append(_line(f"quote:{idx}", r, row))
	orders = snapshot.get("change_orders") or []
	changed = _names("SP Change Order Item", [o.get("name") for o in orders])
	for order in orders:
		for idx, r in enumerate(order.get("lines") or [], start=1):
			row = changed.get((order.get("name"), idx)) or {}
			line = _line(f"{order.get('name')}:{idx}", r, row, order.get("name"))
			whole = _taken_off(lines, line) if line["qty"] < 0 else None
			if whole:
				whole["qty"] += line["qty"]
				whole["estimated"] += line["estimated"]
				whole["returned"] -= line["qty"]
			else:
				lines.append(line)
	for line in lines:
		_actual(line, written.get(line["key"]))
	for r in extras:
		line = _line(None, {}, {"item_name": r.item_name})
		lines.append(_actual({**line, "extra": True, "cost_open": False}, r))
	return lines


def _line(key: str | None, r: dict, row: dict, order: str | None = None) -> dict:
	code = r.get("item_code")
	name = row.get("item_name") or (code and frappe.get_cached_value("Item", code, "item_name")) or code
	return {
		"key": key,
		"item_code": code,
		"item": name,
		"uom": row.get("uom") or (code and frappe.get_cached_value("Item", code, "stock_uom")),
		"qty": flt(r.get("qty")),
		"sold_at": flt(r.get("rate")),
		"rate": flt(r.get("cost")),
		"estimated": flt(r.get("qty")) * flt(r.get("cost")),
		"change_order": order,
		# its cost is written on the project: it was added to the contract, or frozen with no cost
		"cost_open": bool(order or not flt(r.get("cost")) or r.get("cost_written")),
		"returned": 0.0,
		"extra": False,
	}


def _taken_off(lines: list, line: dict) -> dict | None:
	"""The line a return comes off: the same item at the same price, the one of its name first (every
	manual line is one item)."""
	same = [
		r
		for r in lines
		if r["item_code"] == line["item_code"]
		and abs(r["sold_at"] - line["sold_at"]) < ROUNDING
		and r["qty"] + line["qty"] > -ROUNDING
	]
	return next((r for r in same if r["item"] == line["item"]), same[0] if same else None)


def _actual(line: dict, r) -> dict:
	r = r or {}
	line.update(
		name=r.get("name"),
		actual=flt(r.get("actual_amount")) if r and r.get("done_on") else None,
		done_on=r.get("done_on"),
		supplier_paid=flt(r.get("supplier_paid")),
		paid_on=r.get("paid_on"),
		note=r.get("note"),
	)
	# sold to the customer, and no cost of any kind is written of it
	line["bare"] = bool(
		not line["extra"]
		and line["actual"] is None
		and not line["rate"]
		and line["sold_at"]
		and line["qty"] > ROUNDING
	)
	return line


def cost_totals(lines: list) -> dict:
	"""estimated; actual, of the lines written; expected: what the project will have cost, the
	actual where it is written and the estimate where it is not yet; bare: the lines sold with no cost."""
	return {
		"estimated": sum(r["estimated"] for r in lines),
		"actual": sum(flt(r["actual"]) for r in lines),
		"expected": sum(r["estimated"] if r["actual"] is None else r["actual"] for r in lines),
		"supplier_paid": sum(r["supplier_paid"] for r in lines),
		"waiting": len([r for r in lines if r["actual"] is None]),
		"bare": len([r for r in lines if r["bare"]]),
	}


def _profit(net: float, totals: dict, commission) -> float | None:
	"""None while a cost is missing: what has no cost would be counted as all profit (Eng. Mohamed,
	30-12-2026)."""
	if totals["bare"] or not totals["expected"]:
		return None
	return net - totals["expected"] - flt(commission)


def _costs(doc) -> dict:
	from smart_power.sp_stations.costing import actual_cost

	lines = cost_lines(doc)
	totals = cost_totals(lines)
	net = flt(doc.agreed_amount) - flt(doc.write_off_amount)
	return {
		"lines": lines,
		**totals,
		"commission": flt(doc.commission_amount),
		"books": actual_cost(doc.name)["total"],
		"profit": _profit(net, totals, doc.commission_amount),
	}


def expected_profit(doc) -> float | None:
	net = flt(doc.agreed_amount) - flt(doc.write_off_amount)
	return _profit(net, cost_totals(cost_lines(doc)), doc.commission_amount)


ESTIMATED = ("key", "item", "uom", "qty", "rate", "estimated", "change_order", "returned")


def _estimate(doc) -> dict:
	"""The estimated costs alone, for who does not see what the project gains."""
	lines = [r for r in cost_lines(doc) if not r["extra"]]
	return {
		"lines": [{key: r[key] for key in ESTIMATED} for r in lines],
		"estimated": sum(r["estimated"] for r in lines),
	}


@frappe.whitelist(methods=["POST"])
def save_cost(station: str, values: str | dict) -> str:
	"""What a line of the project really cost, or a cost that was not in the price analysis."""
	doc = _cost_writer(station)
	values = frappe.parse_json(values)
	key = values.get("key")
	line = next((r for r in cost_lines(doc) if r["key"] == key), None) if key else None
	if key and not line:
		frappe.throw(_("This line is not in the project's costs."))
	if values.get("unit_cost") is not None and line and line["cost_open"]:
		# what was added to the contract, or sold with no cost, has its estimate written here (30-12-2026)
		from smart_power.sp_stations.change_order import set_cost

		if flt(values.unit_cost) < 0:
			frappe.throw(_("The cost cannot be below zero."))
		order, idx = key.rsplit(":", 1)
		set_cost(doc, order, cint(idx), flt(values.unit_cost))
		if not line["name"] and not any(values.get(f) for f in WRITTEN):
			_settle(doc)
			return ""  # the estimate alone: nothing is written of the actual
	if key:
		name = frappe.db.get_value(COST, {"station": doc.name, "line_key": key})
	else:
		name = values.get("name")
		if name and frappe.db.get_value(COST, name, ["station", "line_key"]) not in (
			(doc.name, None),
			(doc.name, ""),
		):
			frappe.throw(_("This line is not in the project's costs."))
	cost = frappe.get_doc(COST, name) if name else frappe.new_doc(COST)
	cost.update({"station": doc.name, "line_key": key, "item_name": values.get("item")})
	for field in ("actual_amount", "supplier_paid"):
		cost.set(field, flt(values.get(field)))
	for field in ("done_on", "paid_on", "note"):
		cost.set(field, values.get(field) or None)
	cost.save()
	_settle(doc)
	return cost.name


@frappe.whitelist(methods=["POST"])
def delete_cost(station: str, name: str) -> None:
	"""Takes away an added cost, or what was written against a line."""
	doc = _cost_writer(station)
	if frappe.db.get_value(COST, name, "station") != doc.name:
		frappe.throw(_("This line is not in the project's costs."))
	frappe.delete_doc(COST, name)
	_settle(doc)


def _settle(doc) -> None:
	"""The staff's incentive may be a percent of the profit."""
	from smart_power.sp_stations.project_incentive import settle

	settle(doc.name)


def _cost_writer(station: str):
	doc = _station(station)
	if not _rights()["costs"]:
		frappe.throw(_("You do not see the project's costs."), frappe.PermissionError)
	if doc.status == CANCELLED:
		frappe.throw(_("Project {0} is cancelled.").format(doc.name))
	return doc


# ---------------------------------------------------------------- the agreed price and the payments


def _contract(doc) -> dict:
	from smart_power.sp_stations.project_file import agreed_quote

	changes = frappe.get_all(
		CHANGE_ORDER,
		{"station": doc.name, "docstatus": st.SUBMITTED},
		["name", "posting_date", "reason", "delta_amount"],
		order_by="posting_date asc, creation asc",
	)
	# saved and not submitted yet: neither the agreed price nor the costs have them
	drafts = frappe.get_all(
		CHANGE_ORDER, {"station": doc.name, "docstatus": 0}, ["name", "reason", "delta_amount"]
	)
	items: dict = {}
	among = {"parent": ("in", [c.name for c in changes] or [""]), "parenttype": CHANGE_ORDER}
	fields = ["parent", "item_name", "item_code", "qty", "rate", "amount"]
	for r in frappe.get_all("SP Change Order Item", among, fields, order_by="idx asc"):
		items.setdefault(r.parent, []).append(r)
	for c in changes:
		c["lines"] = items.get(c.name, [])
	return {
		"original": flt(doc.agreed_amount) - sum(flt(c.delta_amount) for c in changes),
		"changes": changes,
		"drafts": drafts,
		"discount": flt(doc.write_off_amount),
		"net": flt(doc.agreed_amount) - flt(doc.write_off_amount),
		"quote": agreed_quote(doc),
		"can_change": bool(doc.sales_order) and bool(frappe.has_permission(CHANGE_ORDER, "create")),
	}


def _to_collect(doc) -> dict:
	"""What the collection needs of the payments: what remains, and to record one."""
	return {
		"rows": None,
		"pending": flt(doc.pending_amount),
		"remaining": flt(doc.remaining_amount),
		"can_record": _can_record() and doc.status != CANCELLED,
	}


def _payments(doc) -> dict:
	rows = frappe.get_all(
		PAYMENT,
		{"station": doc.name, "docstatus": st.NOT_CANCELLED},
		[
			"name",
			"work_date",
			"amount",
			"method",
			"status",
			"is_deposit",
			"recorded_by",
			"confirmed_by",
			"receipt_photo",
			"receiving_account",
			"cheque",
			"third_party",
		],
		order_by="work_date asc, creation asc",
	)
	from smart_power.sp_finance.customer_payment import is_admin, receipt_missing

	labels = st._labels(r.method for r in rows)
	photos = _receipts(rows)
	for r in rows:
		r.method = labels.get(r.method) or r.method
		r.receiver, r.confirmer = st._name(r.pop("recorded_by")), st._name(r.pop("confirmed_by"))
		r.receipt = _shown(doc.name, photos[r.name]) if r.name in photos else None
		r.receipt_missing = receipt_missing(r)
		for field in ("receipt_photo", "receiving_account", "cheque"):
			r.pop(field)
	counted = sum(flt(r.amount) for r in rows if r.status == "Confirmed" and not r.third_party)
	return {
		"rows": rows,
		"opening": flt(doc.opening_paid_amount),  # paid before the system
		# posted in the books without a payment recorded here
		"direct": flt(doc.paid_amount) - flt(doc.opening_paid_amount) - counted,
		"paid": flt(doc.paid_amount),
		"pending": flt(doc.pending_amount),
		"remaining": flt(doc.remaining_amount),
		"can_record": _can_record() and doc.status != CANCELLED,
		"can_attach": is_admin(),  # a receipt that was still to come
	}


def _can_record() -> bool:
	from smart_power.sp_finance.customer_payment import can_record

	return can_record()


def _receipts(rows: list) -> dict:
	"""{payment: its receipt's file}: the picture may be attached to it, or only named on it."""
	out = {}
	for r in rows:
		if r.receipt_photo:
			file = frappe.db.get_value(
				"File",
				{"file_url": r.receipt_photo},
				["name", "file_name", "file_url", "creation"],
				as_dict=True,
			)
			if file:
				out[r.name] = file
	return out


def _terms(doc, stages: list) -> list[dict]:
	"""The agreed payments: when, how much, before which stage, and how much of each is paid."""
	from smart_power.sp_stations.installments import allocation

	more = {}
	if doc.sales_order:
		among = {"parent": doc.sales_order, "parenttype": SO}
		more = {r.name: r for r in frappe.get_all(ROW, among, ["name", "description", "sp_stage"])}
	labels = {s["stage"]: s["label"] for s in stages}
	return [
		{
			"name": r["name"],
			"due_date": r["due_date"],
			"amount": flt(r["payment_amount"]),
			"paid": r["paid"],
			"left": r["left"],
			"status": r["status"],
			"description": more[r["name"]].description,
			"stage": more[r["name"]].sp_stage,
			"stage_label": labels.get(more[r["name"]].sp_stage),
		}
		for r in allocation(doc)
	]


@frappe.whitelist(methods=["POST"])
def tie_payment(station: str, row: str, stage: str | None = None) -> None:
	"""The stage of the work an instalment is due before (none: it goes by its date only)."""
	doc = _station(station)
	if not set(TERMS_ROLES) & set(frappe.get_roles()):
		frappe.throw(_("Only the contracts team changes the payment terms."), frappe.PermissionError)
	if not doc.sales_order or frappe.db.get_value(ROW, row, ["parent", "parenttype"]) != (
		doc.sales_order,
		SO,
	):
		frappe.throw(_("This payment is not in the project's contract."))
	if stage:
		_check_stage(stage, doc.name)
	frappe.db.set_value(ROW, row, "sp_stage", stage or None)
	what = frappe.db.get_value(VALUE, stage, "value_ar") if stage else _("None")
	doc.add_comment("Info", _("The payment due on {0} is before the stage: {1}").format(_due(row), what))


def _due(row: str) -> str:
	return frappe.format(frappe.db.get_value(ROW, row, "due_date"), "Date")


# ---------------------------------------------------------------- the stages


def _stage_list() -> list:
	return frappe.get_all(
		VALUE,
		{"list_name": STAGES, "is_active": 1},
		["name", "code", "value_ar", "value_en", "list_name"],
		order_by="sort_order asc, creation asc",
	)


def _check_stage(stage: str, station: str) -> None:
	of = frappe.db.get_value(VALUE, stage, "list_name")
	if of == OWN and frappe.db.exists(STAGE, {"station": station, "stage": stage}):
		return
	if of != STAGES:
		frappe.throw(_("Choose the stage from the list."))


def _label(value) -> str:
	arabic = (frappe.local.lang or "").startswith("ar")
	return (value.value_ar if arabic else value.value_en) or value.value_ar or value.name


def _ordered(kept: dict) -> list:
	"""[(place, value)]: the list's stages and the project's own ones ({stage: its record}), in the project's
	order. A place is the stage's number and one, so that a stage may be number 0; a stage with none has its
	place in the list."""
	values = _stage_list()
	others = [name for name in kept if name not in {v.name for v in values}]
	own = {"name": ("in", others or [""]), "list_name": OWN}
	fields = ["name", "code", "value_ar", "value_en", "list_name"]
	values += frappe.get_all(VALUE, own, fields, order_by="creation asc")
	placed = [
		(cint((kept.get(v.name) or {}).get("place")) or i, i, v)
		for i, v in enumerate(values, start=FIRST_PLACE)
	]
	return [(place, v) for place, _i, v in sorted(placed, key=lambda p: p[:-1])]


def _stages(doc, photos: bool) -> list[dict]:
	"""The stages of the work in their order: where each is, its days, its note and its photos. One taken
	off the project is shown again when it has photos or days of the site's log: nothing is lost."""
	fields = ["name", "stage", "status", "started_on", "done_on", "note", "unpaid_reason"]
	fields += ["place", "hidden", "recorded_on"]
	kept = {r.stage: r for r in frappe.get_all(STAGE, {"station": doc.name}, fields)}
	survey = _survey(doc)
	logged = _logged(doc)
	files = _files(doc)
	out: list = []
	first = 0
	for place, v in _ordered(kept):
		mine = kept.get(v.name) or frappe._dict()
		has = files.get(v.name, [])
		if mine.hidden and not has and not logged.get(v.name):
			continue
		row = {
			"stage": v.name,
			"label": _label(v),
			"own": v.list_name == OWN,
			"doc": mine.name,
			"status": mine.status,
			"started_on": mine.started_on,
			"done_on": mine.done_on,
			"note": mine.note,
			"unpaid_reason": mine.unpaid_reason,
			"days": sorted(logged.get(v.name, [])),
			# the day of it, by itself: when it was written, and when its last photo was added
			"recorded_on": mine.recorded_on,
			"photos_on": max((getdate(f.creation) for f in has), default=None),
			"photos": [_shown(doc.name, f) for f in has] if photos else [],
		}
		if v.code == SURVEY_STAGE and not mine.status and survey and survey.status == DONE:
			row.update(status=DONE, done_on=survey.surveyed_at and getdate(survey.surveyed_at))
		first = place if not out else first
		row["number"] = len(out) + (0 if first == 1 else 1)
		out.append(row)
	return out


def _survey(doc):
	if not doc.case:
		return None
	return frappe.db.get_value(
		SURVEY, {"case": doc.case}, ["name", "status", "surveyed_at"], as_dict=True, order_by="creation desc"
	)


def _logs(doc) -> list:
	return frappe.get_all(LOG, {"station": doc.name, "docstatus": st.NOT_CANCELLED}, ["name", "work_date"])


def _logged(doc) -> dict:
	"""{stage: the days the site's log has it}."""
	days = {r.name: r.work_date for r in _logs(doc)}
	out: dict = {}
	for r in _log_stages(list(days)):
		out.setdefault(r.stage, set()).add(str(days[r.parent]))
	return out


def _log_stages(logs: list) -> list:
	among = {"parent": ("in", logs or [""]), "parenttype": LOG}
	return frappe.get_all("SP Site Log Stage", among, ["parent", "stage"], order_by="idx asc")


def _files(doc) -> dict:
	"""{stage: the files of it}: attached to the stage; the survey's; and a site log's, with the first
	stage the log names."""
	of: dict = {}  # {(doctype, name): stage}
	for r in frappe.get_all(STAGE, {"station": doc.name}, ["name", "stage"]):
		of[(STAGE, r.name)] = r.stage
	for r in _log_stages([r.name for r in _logs(doc)]):
		of.setdefault((LOG, r.parent), r.stage)
	survey = _survey(doc)
	first = frappe.db.get_value(VALUE, {"list_name": STAGES, "code": SURVEY_STAGE})
	if survey and first:
		of[(SURVEY, survey.name)] = first
	out: dict = {}
	for doctype in (SURVEY, STAGE, LOG):
		names = [name for kind, name in of if kind == doctype]
		among = {"attached_to_doctype": doctype, "attached_to_name": ("in", names or [""]), "is_folder": 0}
		fields = [
			"name",
			"file_name",
			"file_url",
			"creation",
			"owner",
			"attached_to_doctype",
			"attached_to_name",
		]
		for f in frappe.get_all("File", among, fields, order_by="creation asc"):
			out.setdefault(of[(doctype, f.attached_to_name)], []).append(f)
	return out


def _shown(station: str, f) -> dict:
	"""A file as the screen shows it. A stage's is opened by its own permission, a video moves back and
	forth in it; the others through `file`, which asks what the user sees of the project."""
	name = f.file_name or ""
	own = f.get("attached_to_doctype") == STAGE
	kept = f"/api/method/smart_power.sp_stations.project_board.file?station={station}&name={f.name}"
	ext = os.path.splitext(name)[1].lower()
	return {
		"name": f.name,
		"title": name,
		"url": f.file_url if own else kept,
		"type": ext.lstrip("."),
		"on": getdate(f.creation),
		"by": st._name(f.get("owner")),
	}


@frappe.whitelist(methods=["GET"])
def file(station: str, name: str) -> None:
	"""A photo of the project's survey or site log, or a payment's receipt."""
	doc = _station(station)
	rights = _rights()
	allowed = set()
	if rights["photos"]:
		allowed |= {f.name for files in _files(doc).values() for f in files}
	if rights["payments"]:
		rows = frappe.get_all(PAYMENT, {"station": doc.name}, ["name", "receipt_photo"])
		allowed |= {f.name for f in _receipts(rows).values()}
	if name not in allowed:
		frappe.throw(_("You do not see this file of the project."), frappe.PermissionError)
	source = frappe.get_doc("File", name)
	shown = os.path.splitext(source.file_name or "")[1].lower() in SHOWN
	frappe.local.response.filename = source.file_name
	frappe.local.response.filecontent = source.get_content()
	frappe.local.response.type = "download"
	frappe.local.response.display_content_as = "inline" if shown else "attachment"


def _cover(stages: list, terms: list) -> None:
	"""s["due"]: what is still to be paid before the stage: of the payments tied to it, and of those
	tied to the stages before it."""
	before = {t["stage"]: 0.0 for t in terms if t["stage"]}
	for t in terms:
		if t["stage"]:
			before[t["stage"]] += t["left"]
	due = 0.0
	for s in stages:
		due += before.get(s["stage"], 0.0)
		s["tied"] = s["stage"] in before
		s["due"] = due if due > ROUNDING else 0.0


def can_plan() -> bool:
	return frappe.session.user == "Administrator" or bool(set(PLAN_ROLES) & set(frappe.get_roles()))


def _stage_writer(station: str, stage: str):
	doc = _station(station)
	if not photo_right(ADD_PHOTOS):
		frappe.throw(_("You do not write the stages of the projects."), frappe.PermissionError)
	if doc.status == CANCELLED:
		frappe.throw(_("Project {0} is cancelled.").format(doc.name))
	_check_stage(stage, doc.name)
	name = frappe.db.get_value(STAGE, {"station": doc.name, "stage": stage})
	kept = frappe.get_doc(STAGE, name) if name else frappe.new_doc(STAGE)
	kept.update({"station": doc.name, "stage": stage})
	return doc, kept


@frappe.whitelist(methods=["POST"])
def open_stage(station: str, stage: str) -> str:
	"""The stage's record, made when there is none: its photos are attached to it."""
	_doc, kept = _stage_writer(station, stage)
	if kept.is_new():
		kept.insert()
	return kept.name


@frappe.whitelist(methods=["POST"])
def save_stage(
	station: str,
	stage: str,
	status: str | None = None,
	day: str | None = None,
	note: str | None = None,
	unpaid_reason: str | None = None,
	number: int | str | None = None,
	label: str | None = None,
) -> str:
	"""Where a stage is. It starts, or is done, when what is due before it is paid; else why not.
	`number`, `label`: its place among the project's stages, and the name of the project's own one."""
	from smart_power.sp_stations.project_stages import arrange

	doc, kept = _stage_writer(station, stage)
	if status and status not in STATUSES:
		frappe.throw(_("Choose the stage's status from the list."))
	if status in (STARTED, DONE):
		stages = _stages(doc, photos=False)
		_cover(stages, _terms(doc, stages))
		due = next((s["due"] for s in stages if s["stage"] == stage), 0)
		kept.unpaid_reason = (unpaid_reason or kept.unpaid_reason or "").strip() if due else None
		if due and not kept.unpaid_reason:
			frappe.throw(
				_("A payment due before this stage is not paid yet: write why the work goes on without it."),
				frappe.MandatoryError,
				title=_("The payment before the stage"),
			)
	day = getdate(day or today())
	kept.status = status or None
	if status == STARTED:
		kept.started_on, kept.done_on = day, None
	elif status == DONE:
		kept.done_on = day
	else:
		kept.started_on = kept.done_on = None
	kept.note = (note or "").strip() or None
	kept.recorded_on = today()
	kept.save()
	arrange(doc, stage, number, label)
	return kept.name


@frappe.whitelist(methods=["POST"])
def photos_added(station: str) -> None:
	"""After photos are uploaded to a stage: a copy goes to the customer's file in «عروض الأسعار»."""
	from smart_power.sp_sales.case_archive import queue_project_files

	doc = _station(station)
	if photo_right(ADD_PHOTOS):
		queue_project_files(doc.case)


# ---------------------------------------------------------------- the screens


@frappe.whitelist()
def project(station: str) -> dict:
	from smart_power.sp_stations.project_incentive import view as incentive
	from smart_power.sp_stations.project_statement import allowed as statement
	from smart_power.sp_stations.project_terms import changes

	doc = _station(station)
	rights = _rights()
	stages = _stages(doc, rights["photos"])
	terms = _terms(doc, stages)
	_cover(stages, terms)
	if not (rights["contract"] or rights["payments"] or rights["terms"]):
		for s in stages:  # that something is due, not how much
			s["due"] = bool(s["due"])
	payments = _payments(doc) if rights["payments"] else None
	if not payments and rights["remaining"]:
		payments = _to_collect(doc)
	costs = _costs(doc) if rights["costs"] else None
	labels = st._labels([doc.financing_type])
	mobile = frappe.db.get_value("SP Case", doc.case, "mobile") if doc.case else None
	return {
		"name": doc.name,
		"number": _number(doc.name),
		"year": _year(doc),
		"customer": doc.customer_name,
		"mobile": mobile,
		"case": doc.case,
		"location": doc.location_text,
		"system": doc.systems_summary,
		"kw": flt(doc.capacity_kw_total),
		"financing": labels.get(doc.financing_type) or doc.financing_type,
		"status": doc.status,
		"contract_date": doc.contract_date,
		"operation_date": doc.operation_date,
		"execution_owner": st._name(doc.execution_owner),
		"collection_owner": st._name(doc.collection_owner),
		"rights": rights,
		"can_terms": bool(set(TERMS_ROLES) & set(frappe.get_roles())),
		"can_plan": can_plan() and doc.status != CANCELLED,
		"planned": bool(frappe.db.exists(STAGE, {"station": doc.name, "place": (">", 0)})),
		"contract": _contract(doc) if rights["contract"] else None,
		"payments": payments,
		"can_statement": statement(doc),
		"terms": terms if rights["terms"] else None,
		"terms_changes": changes(doc.name) if rights["terms"] else [],
		"can_edit_terms": rights["admin"] and bool(doc.sales_order) and doc.status != CANCELLED,
		"costs": costs,
		"estimate": _estimate(doc) if rights["estimate"] and not costs else None,
		"incentive": incentive(doc) if rights["admin"] else None,
		"stages": stages,
	}


def _number(name: str) -> int:
	"""The project's number in its year: 2027-012 is project 12."""
	return cint(name.rsplit("-", 1)[-1])


def _year(row) -> int:
	in_name = re.match(r"(\d{4})-", row.name)
	return cint(in_name.group(1)) if in_name else getdate(row.creation).year


REGISTER_FIELDS = (
	"name",
	"creation",
	"case",
	"customer_name",
	"location_text",
	"systems_summary",
	"capacity_kw_total",
	"financing_type",
	"contract_date",
	"status",
	"agreed_amount",
	"paid_amount",
	"pending_amount",
	"write_off_amount",
	"remaining_amount",
	"next_due_date",
	"has_overdue",
	"commission_amount",
	"quotation_accepted",
	"estimated_cost_snapshot",
)
EXECUTED = ("Technically closed", "Financially closed")
TOTALS = ("agreed", "paid", "remaining", "estimated", "actual", "profit")


def _register_rows() -> list:
	names = frappe.get_list(STATION, pluck="name", limit_page_length=0)
	rows = frappe.get_all(
		STATION, {"name": ("in", names or [""])}, list(REGISTER_FIELDS), order_by="name desc"
	)
	return pr.mine(rows)


@frappe.whitelist()
def totals() -> dict:
	"""{"years": [{"year", "projects", and the money the user sees}], "rights"}: every year in one line,
	the newest first (Eng. Mohamed, 28-12-2026). A cancelled project is not in it; one whose cost is not
	written is not in the profit, and "no_cost" counts it."""
	rights = _rights()
	years: dict = {}
	for r in _register_rows():
		if r.status == "Cancelled":
			continue
		year = years.setdefault(_year(r), {"year": _year(r), "projects": 0, "kw": 0.0})
		year["projects"] += 1
		year["kw"] += flt(r.capacity_kw_total)
		money = _money(r, rights)
		for key, amount in money.items():
			if key in TOTALS:
				year[key] = flt(year.get(key)) + flt(amount)
		if rights["costs"]:
			year["no_cost"] = cint(year.get("no_cost")) + (money["profit"] is None)
	return {"years": [years[y] for y in sorted(years, reverse=True)], "rights": rights}


@frappe.whitelist()
def register(year: int | str | None = None, search: str | None = None) -> dict:
	"""{"years", "year", "months": [{"year", "month", "projects"}], "rights"}: a year's projects, the
	newest month first; or, searching, those found in all the years."""
	rows = _register_rows()
	years = sorted({_year(r) for r in rows}, reverse=True)
	year = cint(year) if cint(year) in years else (years[0] if years else getdate(today()).year)
	search = key_of(search or "")
	if search:
		rows = [
			r for r in rows if search in key_of(f"{r.name} {r.customer_name or ''} {r.location_text or ''}")
		]
	else:
		rows = [r for r in rows if _year(r) == year]
	rights = _rights()
	from smart_power.sp_stations.project_incentive import summary

	now = _where(rows)
	financing = st._labels(r.financing_type for r in rows)
	months: dict = {}
	for r in rows:
		day = getdate(r.contract_date or r.creation)
		months.setdefault((day.year, day.month), []).append(
			{
				"name": r.name,
				"number": _number(r.name),
				"year": _year(r),
				"customer": r.customer_name,
				"location": r.location_text,
				"system": r.systems_summary,
				"kw": flt(r.capacity_kw_total),
				"executed": r.status in EXECUTED,
				"financing": financing.get(r.financing_type) or r.financing_type,
				"date": day,
				"status": r.status,
				"stage": now.get(r.name),
				**_money(r, rights),
			}
		)
	return {
		"years": years,
		"year": None if search else year,
		"months": [
			{"year": y, "month": m, "projects": months[(y, m)]} for y, m in sorted(months, reverse=True)
		],
		"incentives": summary([r.name for r in rows]) if rights["admin"] and not search else None,
		"rights": rights,
	}


def _money(r, rights: dict) -> dict:
	out = {}
	net = flt(r.agreed_amount) - flt(r.write_off_amount)
	if rights["contract"]:
		out["agreed"] = net
	if rights["payments"]:
		out.update(
			paid=flt(r.paid_amount),
			pending=flt(r.pending_amount),
		)
	if rights["remaining"]:
		out.update(
			remaining=flt(r.remaining_amount),
			next_due=r.next_due_date,
			overdue=bool(r.has_overdue),
		)
	if rights["estimate"]:
		totals = cost_totals(cost_lines(r))
		out.update(estimated=totals["estimated"])
	if rights["costs"]:
		out.update(
			actual=totals["actual"],
			bare=totals["bare"],
			profit=_profit(net, totals, r.commission_amount),
		)
	return out


def _where(rows: list) -> dict:
	"""{project: {"label", "status"}}: the last stage of each that was started or done."""
	among = {"station": ("in", [r.name for r in rows] or [""]), "status": ("in", (STARTED, DONE))}
	kept = frappe.get_all(STAGE, {**among, "hidden": 0}, ["station", "stage", "status", "place"])
	order = {v.name: (place, v) for place, v in _ordered({s.stage: {} for s in kept})}
	last: dict = {}
	for s in kept:
		place = s.stage in order and (cint(s.place) or order[s.stage][0])
		if place and place >= last.get(s.station, (0,))[0]:
			last[s.station] = (place, s)
	return {
		name: {"label": _label(order[s.stage][1]), "status": s.status} for name, (_place, s) in last.items()
	}
