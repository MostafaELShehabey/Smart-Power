"""«لستة أسعار الموردين» by the company, and in each company its years (Eng. Mohamed, 1-1-2027).

The folder on the device has the years first (2025, then the company), and so an import of it does here. The
admin arranges them from the page: each company's folder of a year becomes that year in the company's own
folder. plan() says which company each folder is, the folders of one company written in two ways taken
together; the admin reads it and corrects it; arrange() moves them. Only folders move: a file stays in its
folder, with its versions, and nothing of it is deleted.

A folder moved keeps its folder on the device (local_folder), so a later import of the same device folder
finds it in its new place.
"""

import re

import frappe
from frappe import _
from frappe.utils import cint, cstr

from smart_power.sp_core.library import FILE, SECTION, is_admin, sections

LISTS_FOLDER = "solar/لستة أسعار"
YEAR = re.compile(r"20\d\d")
LETTERS = str.maketrans("أإآةى", "اااهي")  # the letters one name is written with in two ways
NOT_NAMES = {"شركه", "الشركه", "م"}  # words beside a company's name
SHORT = {"ش": "شارع"}


def _check_admin() -> None:
	if not is_admin():
		frappe.throw(_("Only the admin arranges the suppliers' price lists."), frappe.PermissionError)


def _is_year(section) -> bool:
	return bool(YEAR.fullmatch(cstr(section.section_name).strip()))


def _own_people(section) -> bool:
	"""The folder has its own permissions: what is in it is not taken out of them."""
	return bool(cint(section.restricted) or cint(section.admin_only) or section.roles or section.users)


def _inside(name: str, all_sections: dict) -> list:
	return [s for s in all_sections.values() if s.parent_section == name]


def _lists(all_sections: dict):
	root = next((s for s in all_sections.values() if s.local_folder == LISTS_FOLDER), None)
	if not root:
		frappe.throw(_("The folder is not there any more."))
	return root


def _words(name: str) -> frozenset:
	words = re.findall(r"\w+", cstr(name).lower().translate(LETTERS))
	return frozenset(SHORT.get(w, w) for w in words if w not in NOT_NAMES) or frozenset(words)


def _closest(words: frozenset, groups: dict) -> frozenset | None:
	"""The one other company whose name is this one's with words more or less, and never in the same
	year as it: two folders of a year are two companies. None when two are as close."""
	found = {}
	for other, group in groups.items():
		if (
			other != words
			and (other < words or words < other)
			and not group["years"] & groups[words]["years"]
		):
			found.setdefault(len(other & words), []).append(other)
	best = found[max(found)] if found else []
	return best[0] if len(best) == 1 else None


def _companies(rows: list, existing: list) -> dict:
	"""{the words of a folder's name: its company's name}, of the years' folders and the companies there."""
	groups = {}
	for row in rows:
		group = groups.setdefault(_words(row["folder"]), {"years": set(), "name": None, "last": ""})
		group["years"].add(row["year"])
		if row["year"] > group["last"]:
			group.update(last=row["year"], name=row["folder"])
	for company, years in existing:
		group = groups.setdefault(_words(company), {"years": set(), "name": None, "last": ""})
		group["years"] |= years
		group.update(last="9999", name=company)  # the name it has already
	out = {words: group["name"] for words, group in groups.items()}
	for words, group in groups.items():
		other = _closest(words, groups)
		if other and _closest(other, groups) == words and groups[other]["last"] > group["last"]:
			out[words] = groups[other]["name"]
	return out


@frappe.whitelist()
def plan() -> dict:
	"""rows: each company's folder in a year, with the company it is taken to be; companies: those with a
	folder already; kept: the years with their own permissions, which stay as they are."""
	_check_admin()
	all_sections = sections()
	inside = _inside(_lists(all_sections).name, all_sections)
	files = {}
	for section in frappe.get_all(FILE, {"is_latest": 1}, pluck="section"):
		files[section] = files.get(section, 0) + 1

	def total(name: str) -> int:
		return files.get(name, 0) + sum(total(s.name) for s in _inside(name, all_sections))

	years = [s for s in inside if _is_year(s)]
	rows = [
		{"name": s.name, "folder": s.section_name, "year": year.section_name.strip(), "files": total(s.name)}
		for year in years
		if not _own_people(year)
		for s in _inside(year.name, all_sections)
	]
	existing = [
		(s.section_name, {y.section_name.strip() for y in _inside(s.name, all_sections) if _is_year(y)})
		for s in inside
		if not _is_year(s)
	]
	companies = _companies(rows, existing)
	for row in rows:
		row["company"] = companies[_words(row["folder"])]
	return {
		"rows": sorted(rows, key=lambda r: (r["company"].lower(), r["year"], r["folder"])),
		"companies": [name for name, _years in existing],
		"kept": [y.section_name for y in years if _own_people(y)],
	}


@frappe.whitelist(methods=["POST"])
def arrange(companies: dict | str) -> dict:
	"""companies: {the folder: its company's name}, as the admin read it. Each folder becomes its year in
	the company's folder, made when it is not there; the second one of a company in a year goes in that
	year by its own name. A year with nothing left in it goes."""
	_check_admin()
	companies = frappe.parse_json(companies)
	all_sections = sections()
	root = _lists(all_sections)
	made = {s.section_name: s.name for s in _inside(root.name, all_sections) if not _is_year(s)}
	moved, new = 0, 0
	for row in plan()["rows"]:
		company = " ".join(cstr(companies.get(row["name"])).split())
		if not company:
			continue
		if "/" in company or "\\" in company or YEAR.fullmatch(company):
			frappe.throw(_("Write the company's name: {0}").format(frappe.bold(company)))
		if company not in made:
			made[company] = _new_company(company, root)
			new += 1
		_move(row, made[company])
		moved += 1
	for year in _inside(root.name, all_sections):
		if _is_year(year) and not _own_people(year) and not _holds(year.name):
			frappe.delete_doc(SECTION, year.name, ignore_permissions=True)
	return {"moved": moved, "companies": new}


def _new_company(company: str, root) -> str:
	values = {"section_name": company, "parent_section": root.name, "sort_order": 1}
	doc = frappe.get_doc({"doctype": SECTION, **values, "local_folder": f"{root.local_folder}/{company}"})
	return doc.insert(ignore_permissions=True).name


def _move(row: dict, company: str) -> None:
	there = frappe.db.get_value(SECTION, {"parent_section": company, "section_name": row["year"]})
	doc = frappe.get_doc(SECTION, row["name"])
	doc.parent_section = there or company
	if not there:
		doc.section_name = row["year"]
		doc.sort_order = cint(row["year"])
	doc.save(ignore_permissions=True)


def _holds(name: str) -> bool:
	return bool(
		frappe.db.exists(SECTION, {"parent_section": name}) or frappe.db.exists(FILE, {"section": name})
	)
