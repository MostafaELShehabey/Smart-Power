"""A project's own stages (Eng. Mohamed, 30-12-2026): the ten stages of the list suit a station or a pump;
another job has others, or the same in another order. Whoever plans the project adds a stage with its
number, 0 too, or writes all of its stages, a line each, in place of the list's.

    add_stage(station, label, number)       a stage more, the ones after it move down
    write_stages(station, labels, first)    the project's stages as written; the list's are taken off
    take_off(station, stage)                a stage the project does not need
    restore(station)                        the list's stages again, in their order
    arrange(doc, stage, number, label)      another number or name, from the stage's own window

An own stage is a value of the hidden list «Own Stage», so an instalment is tied to it and its photos are
kept as those of any stage. A stage with photos, days of the site's log or an instalment tied to it is
never taken off.
"""

import json

import frappe
from frappe import _
from frappe.utils import cint, cstr, today

from smart_power.sp_core.search_key import key_of
from smart_power.sp_stations import project_board as pb

CODE_LENGTH = 10  # sp-allow-number: the letters of an own stage's code
MOST_STAGES = 60  # sp-allow-number: more lines than any job has: a text pasted by mistake


def _planner(station: str):
	doc = pb._station(station)
	if not pb.can_plan():
		frappe.throw(
			_("Only the project manager and the admin change the project's stages."), frappe.PermissionError
		)
	if doc.status == pb.CANCELLED:
		frappe.throw(_("Project {0} is cancelled.").format(doc.name))
	return doc


@frappe.whitelist(methods=["POST"])
def add_stage(station: str, label: str, number: int | str | None = None) -> str:
	doc = _planner(station)
	order, first = _order(doc)
	stage = _stage_named(doc, label)
	if stage in order:
		frappe.throw(_("The project has this stage already."), frappe.DuplicateEntryError)
	last = len(order) + first
	_put(doc, stage, order, first, last if number in (None, "") else cint(number))
	return stage


@frappe.whitelist(methods=["POST"])
def write_stages(station: str, labels: str | list, first: int | str = 1) -> None:
	"""`labels`: a line for each stage. Those of now that are used already stay before them."""
	doc = _planner(station)
	if isinstance(labels, str):
		labels = json.loads(labels) if labels.startswith("[") else labels.splitlines()
	labels = [cstr(label).strip() for label in labels]
	labels = list(dict.fromkeys(label for label in labels if label))
	if not labels:
		frappe.throw(_("Write the stages, each on a line."), frappe.MandatoryError)
	if len(labels) > MOST_STAGES:
		frappe.throw(_("These are too many stages: write each stage on a line."))
	used = _used(doc)
	now = pb._stages(doc, photos=False)
	named = [_stage_named(doc, label) for label in labels]
	stays = [s["stage"] for s in now if (s["stage"] in used or s["status"]) and s["stage"] not in named]
	for s in now:
		if s["stage"] not in named and s["stage"] not in stays:
			_write(doc, s["stage"], hidden=1)
	_number(doc, stays + named, 0 if not cint(first) else 1)


@frappe.whitelist(methods=["POST"])
def take_off(station: str, stage: str) -> None:
	doc = _planner(station)
	order, first = _order(doc)
	if stage not in order:
		frappe.throw(_("Choose the stage from the list."))
	if stage in _used(doc):
		frappe.throw(
			_("This stage has photos, days of the site's log or a payment tied to it: it stays."),
			title=_("The stage is in use"),
		)
	if order[0] == stage:
		first = 1
	_write(doc, stage, hidden=1)
	_number(doc, [s for s in order if s != stage], first)


@frappe.whitelist(methods=["POST"])
def restore(station: str) -> None:
	"""The list's stages again; the project's own ones that are used stay after them."""
	doc = _planner(station)
	used = _used(doc)
	for s in pb._stages(doc, photos=False):
		if s["own"] and s["stage"] not in used and not s["status"]:
			_write(doc, s["stage"], hidden=1)
	for r in frappe.get_all(pb.STAGE, {"station": doc.name}, ["name", "stage"]):
		values = {"place": 0}
		if frappe.db.get_value(pb.VALUE, r.stage, "list_name") == pb.STAGES:
			values["hidden"] = 0
		frappe.db.set_value(pb.STAGE, r.name, values)


def arrange(doc, stage: str, number: int | str | None, label: str | None) -> None:
	"""What the stage's window changes: nothing for whoever does not plan the project."""
	if not pb.can_plan():
		return
	order, first = _order(doc)
	label = cstr(label).strip()
	value = frappe.db.get_value(pb.VALUE, stage, ["list_name", "value_ar"], as_dict=True)
	if label and value.list_name == pb.OWN and label != value.value_ar:
		frappe.db.set_value(pb.VALUE, stage, {"value_ar": label, "value_en": None})
	if number in (None, "") or stage not in order or cint(number) == order.index(stage) + first:
		return
	if order[0] == stage:
		first = 1
	_put(doc, stage, [s for s in order if s != stage], first, cint(number))


def _order(doc) -> tuple[list, int]:
	"""The project's stages in their order, and the number of the first."""
	stages = pb._stages(doc, photos=False)
	return [s["stage"] for s in stages], stages[0]["number"] if stages else 1


def _put(doc, stage: str, order: list, first: int, number: int) -> None:
	if number <= 0:
		return _number(doc, [stage, *order], 0)
	at = number - first
	_number(doc, [*order[:at], stage, *order[at:]], first)


def _number(doc, order: list, first: int) -> None:
	for place, stage in enumerate(order, start=first + 1):
		_write(doc, stage, place=place, hidden=0)


def _write(doc, stage: str, **values) -> None:
	"""Its place, by whoever plans the project: its photos and status stay under the roles' own rights."""
	name = frappe.db.get_value(pb.STAGE, {"station": doc.name, "stage": stage})
	if name:
		frappe.db.set_value(pb.STAGE, name, values)
		return
	new = {"doctype": pb.STAGE, "station": doc.name, "stage": stage, **values}
	if frappe.db.get_value(pb.VALUE, stage, "list_name") == pb.OWN:
		new["recorded_on"] = today()
	frappe.get_doc(new).insert(ignore_permissions=True)


def _used(doc) -> set:
	"""The stages with photos, days of the site's log or an instalment tied to them."""
	tied = []
	if doc.sales_order:
		among = {"parent": doc.sales_order, "parenttype": pb.SO, "sp_stage": ("is", "set")}
		tied = frappe.get_all(pb.ROW, among, pluck="sp_stage")
	return set(pb._files(doc)) | set(pb._logged(doc)) | set(tied)


def _stage_named(doc, label: str) -> str:
	"""The stage of this name: the list's, one the project had, or a new one of its own."""
	label = cstr(label).strip()
	if not label:
		frappe.throw(_("Write the stage's name."), frappe.MandatoryError)
	mine = frappe.get_all(pb.STAGE, {"station": doc.name}, pluck="stage")
	for _place, value in pb._ordered({name: {} for name in mine}):
		if key_of(label) in (key_of(value.value_ar), key_of(value.value_en or "")):
			return value.name
	value = {
		"doctype": pb.VALUE,
		"list_name": pb.OWN,
		"code": frappe.generate_hash(length=CODE_LENGTH),
		"value_ar": label,
		"is_active": 1,
	}
	return frappe.get_doc(value).insert(ignore_permissions=True).name


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def stage_query(
	doctype: str, txt: str, searchfield: str, start: int, page_len: int, filters: dict | None = None
) -> list:
	"""The stages of a site's log: the project's, its own ones too."""
	station = (filters or {}).get("station")
	if station:
		stages = pb._stages(pb._station(station), photos=False)
		rows = [(s["stage"], s["label"]) for s in stages]
	else:
		rows = [(v.name, pb._label(v)) for v in pb._stage_list()]
	found = [r for r in rows if key_of(txt or "") in key_of(r[1])]
	return found[cint(start) : cint(start) + cint(page_len)]
