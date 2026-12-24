"""Catalogues and datasheets tied to the price list's items (Eng. Mohamed, 22-12-2026).

- A file of the database (SP Library File) lists the items it is for, in its «البنود» table: one
  datasheet often covers a whole series. The item's page shows its catalogues and datasheets, and
  the file's row shows its items.
- suggest(name): the items of the file's brand, those whose model is in its title first.
- link_items(name, items): by who uploads to the file's folder. The file takes the item's brand and
  model when it has none, so the database's search finds it by them.
- missing(group): the items with no catalogue or datasheet yet, for whoever fills them in.
- tidy_kind(doc): a picture, a video or a sheet under the catalogues is a file, not a catalogue; a
  PDF named a datasheet is a datasheet.
"""

import re

import frappe
from frappe import _
from frappe.utils import cstr

from smart_power.sp_core import library as lib

LINK = "SP Library File Item"
CATALOGUE, DATASHEET, PLAIN_FILE = "Catalogue", "Datasheet", "File"
DOCUMENT_TYPES = ("pdf",)
DATASHEET_WORDS = re.compile(r"data[\s_-]*sheet|داتا\s*شيت", re.IGNORECASE)
MIN_MODEL = 3  # sp-allow-number: a shorter model («5») is found in too many titles
SUGGESTIONS = 40  # sp-allow-number: the items offered at most
GOOD, SAME_BRAND = 2, 1  # sp-allow-number: a suggestion's rank: the model in the title; the brand only
PATH_SEP = " › "  # noqa: RUF001 - the path's sign, as the page writes it
# the groups whose items have a catalogue or datasheet (the accessories, cables and pipes have none)
CATALOGUE_GROUPS = (
	"ألواح شمسية",
	"درايفات طلمبات",
	"إنفرترات أوف جريد",
	"إنفرترات أون جريد",
	"إنفرترات هايبرد",
	"بطاريات",
	"طلمبات غاطس",
	"طلمبات",
	"مواتير غاطس",
)


def _norm(text) -> str:
	return re.sub(r"[^0-9a-z\u0600-\u06ff]+", "", cstr(text).lower())


def _extension(url) -> str:
	return cstr(url).rsplit(".", 1)[-1].lower() if "." in cstr(url) else ""


def tidy_kind(doc) -> None:
	"""SP Library File validate: what a file under the catalogues is, by its type and its name."""
	if doc.kind not in (CATALOGUE, DATASHEET) or not doc.file:
		return
	if _extension(doc.file) not in DOCUMENT_TYPES:
		doc.kind = PLAIN_FILE
	elif DATASHEET_WORDS.search(cstr(doc.title)):
		doc.kind = DATASHEET


def carry_items(doc) -> None:
	"""SP Library File before_insert: a new version keeps the items of the one before it."""
	if doc.get("items"):
		return
	last = frappe.get_all(
		lib.FILE,
		{"section": doc.section, "title": doc.title},
		pluck="name",
		order_by="version desc",
		limit=1,
	)
	if last:
		for item in frappe.get_all(LINK, {"parenttype": lib.FILE, "parent": last[0]}, pluck="item"):
			doc.append("items", {"item": item})


def files_of_items(items: list[str]) -> set[str]:
	"""The files that list any of the items (the old single Item field too)."""
	if not items:
		return set()
	names = set(frappe.get_all(LINK, {"parenttype": lib.FILE, "item": ("in", items)}, pluck="parent"))
	return names | set(frappe.get_all(lib.FILE, {"item": ("in", items)}, pluck="name"))


@frappe.whitelist()
def item_files(item: str) -> list[dict]:
	"""The latest version of the catalogues, datasheets and other files of an item that the user
	sees, for the item's page."""
	frappe.has_permission("Item", "read", item, throw=True)
	all_sections = lib.sections()
	reads = {n for n, (r, _u) in lib.rights(all_sections=all_sections).items() if r}
	seen = lib.file_seer(all_sections=all_sections)
	titles = {
		(r.section, r.title)
		for r in frappe.get_all(
			lib.FILE, {"name": ("in", list(files_of_items([item])) or [""])}, ["section", "title"]
		)
	}
	rows = []
	for section, title in titles:
		latest = frappe.get_all(
			lib.FILE,
			{"section": section, "title": title, "is_latest": 1},
			["name", "title", "kind", "file", "drive_link", "doc_date", "section", "audience", "uploaded_by"],
			limit=1,
		)
		if latest and section in reads and seen(latest[0]):
			rows.append(
				{
					**latest[0],
					"where": PATH_SEP.join(
						all_sections[n].section_name for n in reversed(lib._up_to(section, all_sections))
					),
				}
			)
	order = {CATALOGUE: 0, DATASHEET: 1}
	return sorted(rows, key=lambda r: (order.get(r["kind"], len(order)), r["title"]))  # the rest after them


@frappe.whitelist()
def file_items(name: str) -> list[dict]:
	"""The items a file is for."""
	doc = frappe.get_doc(lib.FILE, name)
	doc.check_permission("read")
	codes = [r.item for r in doc.get("items", [])] or ([doc.item] if doc.get("item") else [])
	return frappe.get_all(
		"Item", {"name": ("in", codes or [""])}, ["name", "item_name", "brand", "sp_model", "item_group"]
	)


@frappe.whitelist()
def suggest(name: str) -> list[dict]:
	"""The items the file may be for: of its brand with its model in the file's title first, then
	the rest of its brand; the items it lists already are ticked."""
	doc = frappe.get_doc(lib.FILE, name)
	doc.check_permission("read")
	title = _norm(doc.title) + _norm(doc.model)
	brand = _norm(doc.brand)
	linked = {r.item for r in doc.get("items", [])}
	scored = []
	for it in frappe.get_all(
		"Item", {"disabled": 0}, ["name", "item_name", "brand", "sp_model", "item_group"]
	):
		mine = _norm(it.brand)
		same_brand = bool(mine and brand) and (mine in brand or brand in mine)
		model = _norm(it.sp_model)
		if len(model) >= MIN_MODEL and model in title:
			score = GOOD + int(same_brand)
		elif same_brand:
			score = SAME_BRAND
		elif it.name in linked:
			score = 0
		else:
			continue
		scored.append((score, it))
	scored.sort(key=lambda s: (-s[0], s[1].item_name or ""))
	out = [{**it, "match": score >= GOOD, "linked": it.name in linked} for score, it in scored[:SUGGESTIONS]]
	shown = {r["name"] for r in out}
	out += [{"name": code, "linked": True, "match": False} for code in linked - shown]
	return out


@frappe.whitelist(methods=["POST"])
def link_items(name: str, items: list | str) -> list[dict]:
	"""The file is for these items (all of them, replacing those before): by who uploads to its
	folder."""
	items = frappe.parse_json(items) if isinstance(items, str) else items
	doc = frappe.get_doc(lib.FILE, name)
	if not lib.can_upload(doc.section):
		frappe.throw(_("Only who uploads to this folder ties its files to items."), frappe.PermissionError)
	codes = list(dict.fromkeys(i for i in items if i and frappe.db.exists("Item", i)))
	doc.set("items", [{"item": code} for code in codes])
	if codes:
		first = frappe.db.get_value("Item", codes[0], ["brand", "sp_model"], as_dict=True)
		doc.brand = doc.brand or first.brand
		if len(codes) == 1:
			doc.model = doc.model or first.sp_model
	doc.flags.ignore_permissions = True
	doc.save()
	return file_items(name)


@frappe.whitelist()
def missing(group: str | None = None) -> list[dict]:
	"""The items with no catalogue or datasheet yet (of a group and the groups in it, or every group
	whose items have one): for the database managers, who fill them in."""
	if not lib.is_manager():
		frappe.throw(_("Only the database manager sees this list."), frappe.PermissionError)
	filters = {"disabled": 0, "item_group": ("in", CATALOGUE_GROUPS)}
	if group:
		lft, rgt = frappe.db.get_value("Item Group", group, ["lft", "rgt"])
		groups = frappe.get_all("Item Group", {"lft": (">=", lft), "rgt": ("<=", rgt)}, pluck="name")
		filters["item_group"] = ("in", groups)
	items = frappe.get_all(
		"Item",
		filters,
		["name", "item_name", "brand", "sp_model", "item_group"],
		order_by="item_group, item_name",
	)
	documents = {CATALOGUE, DATASHEET}
	covered = set()
	for r in frappe.get_all(LINK, {"parenttype": lib.FILE}, ["parent", "item"]):
		covered.add((r.parent, r.item))
	kinds = dict(frappe.get_all(lib.FILE, {"kind": ("in", list(documents))}, ["name", "kind"], as_list=True))
	has = {item for parent, item in covered if parent in kinds}
	single = {"kind": ("in", list(documents)), "item": ("is", "set")}
	has |= set(frappe.get_all(lib.FILE, single, pluck="item"))
	return [it for it in items if it.name not in has]
