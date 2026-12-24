"""مكتبة سمارت باور (Smart Power Library): the company's data folder on the system (Eng. Mohamed,
12-12-2026). Its catalogues, settings, notes, templates and papers, in the folder's own sections.

- A section (SP Library Section) is a folder; sections hold sections, as the folder does.
- Who sees a section: whoever sees the section it is in (every user, for a main section), unless it
  is closed ("Only the Roles Below See It"): then only its roles, where its parent is seen too.
  Who uploads: the roles on it, or on a section it is in, with Can Upload.
- The managers (MANAGERS: the admin and the database manager, Eng. Mohamed and Eng. Amira for now)
  see every section, upload to every one, import a folder of the device and delete a file. Anyone
  else uploads only where a section gives their role Can Upload.
- A file of the same title in the same section is that file's next version: the newest is the
  latest, the older stay and can still be opened. Deleting the latest makes the one before it the
  latest again.
- Files are private and attached to their record, so whoever reads the record opens the file. A
  file already in the section (the same content) is refused: it is there under its title.
- A note can be written without a file.
"""

import json
import os
from io import BytesIO

import frappe
from frappe import _
from frappe.utils import cint, cstr, getdate, strip_html

SECTION = "SP Library Section"
SECTION_ROLE = "SP Library Section Role"
SECTION_USER = "SP Library Section User"
FILE = "SP Library File"
MANAGERS = ("SP Admin", "System Manager", "SP Database Manager")
ADMINS = ("SP Admin", "System Manager")  # who sets a folder's people (Eng. Mohamed, 22-12-2026)
NOTE = "Note"
FRAPPE_NAME_SUFFIX = 6  # sp-allow-number: Frappe ends a taken file name with content_hash[-6:]
KINDS = (
	"File",
	"Catalogue",
	"Datasheet",
	"Settings File",
	NOTE,
	"Template",
	"Certificate",
	"Supplier Price List",
	"Report",
	"Price Quote",
	"Case File",
)
# the pictures a row shows small, and the size they are made at (Eng. Mohamed, 21-12-2026)
IMAGE_EXTENSIONS = ("jpg", "jpeg", "png", "gif", "webp", "bmp")
# a PDF is shown by its first page (21-12-2026)
PDF_EXTENSION = "pdf"
THUMBNAIL_PX = 160  # sp-allow-number: the small picture's side, not a business value
THUMBNAIL_QUALITY = 80  # sp-allow-number: JPEG quality of the small picture
READ_PTYPES = (None, "read", "select", "print", "email", "report", "export", "share")
FILE_FIELDS = [
	"name",
	"title",
	"section",
	"kind",
	"brand",
	"model",
	"item",
	"doc_date",
	"version",
	"is_latest",
	"file",
	"drive_link",
	"audience",
	"file_size",
	"notes",
	"uploaded_by",
	"creation",
	"local_path",
]


def is_manager(user: str | None = None) -> bool:
	return bool(set(frappe.get_roles(user)) & set(MANAGERS))


def closed_to(user: str | None = None, all_sections: dict | None = None) -> set:
	"""The folders «للمدير بس» (admin_only, Eng. Mohamed, 22-12-2026: «الملاحظات») and those inside
	them, which no one but the admin sees, the database manager too; none for the admin."""
	if is_admin(user):
		return set()
	all_sections = sections() if all_sections is None else all_sections
	tops = [n for n, s in all_sections.items() if cint(s.get("admin_only"))]
	return {d for top in tops for d in descendants(top, all_sections)}


# --- sections and who sees them -------------------------------------------------------------------


def sections() -> dict:
	"""Every section by name, in its order, with its roles."""
	rows = frappe.get_all(
		SECTION,
		fields=[
			"name",
			"section_name",
			"parent_section",
			"sort_order",
			"local_folder",
			"description",
			"restricted",
			"case",
			"admin_only",
		],
		order_by="sort_order asc, section_name asc",
	)
	out = {r.name: frappe._dict({**r, "roles": [], "users": []}) for r in rows}
	for r in frappe.get_all(
		SECTION_ROLE, filters={"parenttype": SECTION}, fields=["parent", "role", "can_upload"]
	):
		if r.parent in out:
			out[r.parent]["roles"].append(r)
	for r in frappe.get_all(
		SECTION_USER, filters={"parenttype": SECTION}, fields=["parent", "user", "can_upload"]
	):
		if r.parent in out:
			out[r.parent]["users"].append(r)
	return out


def rights(user: str | None = None, all_sections: dict | None = None) -> dict:
	"""{section: (reads, uploads)} for a user."""
	all_sections = sections() if all_sections is None else all_sections
	user = user or frappe.session.user
	roles = set(frappe.get_roles(user))
	manager = bool(roles & set(MANAGERS))
	quotes, quote_uploads = ({}, set()) if manager else quote_view(user, all_sections)
	closed = closed_to(user, all_sections)  # «للمدير بس»: no one else, the database manager too
	out: dict = {}

	def walk(name: str, seen: frozenset) -> tuple:
		if name in out:
			return out[name]
		section = all_sections.get(name)
		if not section or name in seen:
			return (False, False)
		parent = section.parent_section
		up = walk(parent, seen | {name}) if parent else (True, False)
		mine = [r for r in section["roles"] if r.role in roles]
		mine += [r for r in section.get("users", []) if r.user == user]  # chosen by name
		reads = up[0] and (bool(mine) or not cint(section.restricted))
		uploads = reads and (up[1] or any(cint(r.can_upload) for r in mine))
		if not manager and name in quotes:  # «عروض الأسعار»: by the customer's case, not by roles
			reads, uploads = up[0] and quotes[name] is not None, name in quote_uploads
		right = (True, True) if manager else (reads, uploads)
		if name in closed:
			right = (False, False)
		out[name] = right
		return right

	for name in all_sections:
		walk(name, frozenset())
	return out


# --- «عروض الأسعار»: who sees which of a customer's files (Eng. Mohamed, 22-12-2026) ---------------
#
# A customer's folder holds the price analysis, the quote sent, the photos and videos and the papers.
# Each file is of one audience: COST (the price analysis sheets and the case file, which hold the
# cost), MEDIA (photos, videos, voice notes) or SALE (the quote and every other paper). Who sees what:
# - the database managers (محمد سليمان، أميرة): everything;
# - the case's quote creator: everything of it;
# - the pricing manager (آية): every case, all but the cost;
# - the follow-up owner, the co-followers and the requester (مها، محمد حسين …): the sale and media;
# - who follows every case (كاميليا): the sale of every case;
# - marketing (مها): the photos and videos of every case;
# - the installations manager (مصطفى): a won case, all but the cost, and uploads its photos, videos
#   and notes;
# - anyone else (محمد جابر): nothing.
# The quotes made before the system (the folders with no case): everything for who uploaded it, else
# what the roles above give on every case.

COST, SALE, MEDIA = "Cost", "Sale", "Media"
EVERY_AUDIENCE = frozenset((COST, SALE, MEDIA))
QUOTES_FOLDER = "solar/عروض أسعار"  # the main folder of the customers' folders (case_archive.ROOT_FOLDER)
CASE_FILE_KIND = "Case File"
COST_TYPES = ("xlsx", "xlsm", "xls", "xlsb", "ods", "csv")
MEDIA_TYPES = (
	*("jpg", "jpeg", "png", "gif", "webp", "heic", "bmp", "tif", "tiff"),
	*("mp4", "mov", "avi", "mkv", "3gp", "webm", "m4v", "wmv"),
	*("mp3", "m4a", "ogg", "opus", "wav", "aac", "amr"),
)
CASE_ALL_BUT_COST = ("SP Pricing Manager",)  # آية
CASE_SALE = ("SP Followup All",)  # كاميليا
CASE_MEDIA = ("SP Marketing Agent",)  # مها
CASE_EXECUTION = ("SP Installation Manager",)  # مصطفى
WON = "Won"


def audience_of(doc) -> str:
	"""COST, MEDIA or SALE, by the file's kind and type (the title's, for a file on the Drive)."""
	if doc.get("kind") == CASE_FILE_KIND:
		return COST
	type_ = cstr(doc.get("file") or doc.get("title")).rsplit(".", 1)[-1].lower()
	if type_ in COST_TYPES:
		return COST
	return MEDIA if type_ in MEDIA_TYPES else SALE


def case_view(user: str | None = None) -> tuple[dict, set]:
	"""({case: the audiences the user sees of it}, the won cases the user uploads to)."""
	from smart_power.sp_sales.followers import cases_of

	user = user or frappe.session.user
	roles = set(frappe.get_roles(user))
	every: set = set()
	if roles & set(CASE_ALL_BUT_COST):
		every |= {SALE, MEDIA}
	if roles & set(CASE_SALE):
		every.add(SALE)
	if roles & set(CASE_MEDIA):
		every.add(MEDIA)
	execution = bool(roles & set(CASE_EXECUTION))
	followed = set(cases_of(user))
	out: dict = {None: frozenset(every)}  # None: what the user sees of every case
	uploads: set = set()
	for c in frappe.get_all("SP Case", fields=["name", "quote_creator", "requested_by", "status"]):
		seen = set(every)
		if c.quote_creator == user:
			seen |= EVERY_AUDIENCE
		if c.name in followed or c.requested_by == user:
			seen |= {SALE, MEDIA}
		if execution and c.status == WON:
			seen |= {SALE, MEDIA}
			uploads.add(c.name)
		if seen:
			out[c.name] = frozenset(seen)
	return out, uploads


def quote_view(user: str | None, all_sections: dict) -> tuple[dict, set]:
	"""For the folders in «عروض الأسعار»: ({section: the audiences the user sees of its files, or
	None when it is not seen}, the sections the user uploads to). A folder is seen when the user sees
	something of it or of a folder inside it."""
	user = user or frappe.session.user
	root = next((n for n, s in all_sections.items() if s.local_folder == QUOTES_FOLDER), None)
	if not root:
		return {}, set()
	inside = descendants(root, all_sections)
	inside_set = set(inside)
	cases, case_uploads = case_view(user)
	every = cases[None]
	by_user = {"section": ("in", inside), "uploaded_by": user}
	mine = {r.section for r in frappe.get_all(FILE, by_user, ["section"])}
	out: dict = {}
	uploads: set = set()
	for name in inside:
		case = all_sections[name].get("case")
		if case:
			seen = cases.get(case)
			if case in case_uploads:
				uploads.add(name)
		else:
			seen = EVERY_AUDIENCE if name in mine else every
		# a person the admin chose by name on it, or on a folder above it here: all of it
		chosen = next(
			(
				r
				for n in _up_to(name, all_sections)
				if n in inside_set
				for r in all_sections[n].get("users", [])
				if r.user == user
			),
			None,
		)
		if chosen:
			seen = EVERY_AUDIENCE
			if cint(chosen.can_upload):
				uploads.add(name)
		out[name] = seen or None
	# a folder is seen when a folder inside it is
	for name in sorted(inside, key=lambda n: -len(_up_to(n, all_sections))):
		parent = all_sections[name].parent_section
		if out.get(name) is not None and parent in out and out[parent] is None:
			out[parent] = frozenset()
	return out, uploads


def _up_to(name: str, all_sections: dict) -> list:
	path = []
	while name and name in all_sections and name not in path:
		path.append(name)
		name = all_sections[name].parent_section
	return path


def file_seer(user: str | None = None, all_sections: dict | None = None):
	"""seen(row): a file of a folder the user sees is shown, but in «عروض الأسعار» only of the
	audiences the user sees there (everything of a file of a quote made before the system that the
	user uploaded). Worked out once, for a list of files."""
	all_sections = sections() if all_sections is None else all_sections
	if is_manager(user):
		closed = closed_to(user, all_sections)
		return lambda row: row.get("section") not in closed
	user = user or frappe.session.user
	quotes, _up = quote_view(user, all_sections)

	def seen(row) -> bool:
		if row.get("section") not in quotes:
			return True
		audiences = quotes[row.section]
		if audiences is None:
			return False
		if not all_sections[row.section].get("case") and row.get("uploaded_by") == user:
			return True
		return (row.get("audience") or audience_of(row)) in audiences

	return seen


def readable(user: str | None = None) -> list[str]:
	return [name for name, (reads, _up) in rights(user).items() if reads]


def can_upload(section: str | None, user: str | None = None) -> bool:
	return bool(section) and rights(user).get(section, (False, False))[1]


def _in_list(names: list[str]) -> str:
	return ", ".join(frappe.db.escape(n) for n in names) or "''"


def file_query_conditions(user: str | None = None) -> str:
	if is_manager(user):
		closed = closed_to(user)
		return f"`tab{FILE}`.`section` not in ({_in_list(sorted(closed))})" if closed else ""
	user = user or frappe.session.user
	all_sections = sections()
	seen = [n for n, (reads, _up) in rights(user, all_sections).items() if reads]
	quotes, _up = quote_view(user, all_sections)
	t = f"`tab{FILE}`"
	parts = [f"{t}.`section` in ({_in_list([n for n in seen if n not in quotes])})"]
	groups: dict = {}  # the folders of «عروض الأسعار», by what is seen of them
	for name in seen:
		if quotes.get(name) is not None:
			groups.setdefault((quotes[name], bool(all_sections[name].get("case"))), []).append(name)
	u = frappe.db.escape(user)
	for (audiences, of_case), names in groups.items():
		cond = f"{t}.`audience` in ({_in_list(sorted(audiences))})"
		if not of_case:
			cond = f"({cond} or {t}.`uploaded_by` = {u})"
		parts.append(f"({t}.`section` in ({_in_list(names)}) and {cond})")
	return "(" + " or ".join(parts) + ")"


def section_query_conditions(user: str | None = None) -> str:
	if is_manager(user):
		closed = closed_to(user)
		return f"`tab{SECTION}`.`name` not in ({_in_list(sorted(closed))})" if closed else ""
	return f"`tab{SECTION}`.`name` in ({_in_list(readable(user))})"


def file_has_permission(doc, ptype: str | None = None, user: str | None = None) -> bool:
	if is_manager(user):
		return doc.section not in closed_to(user)
	all_sections = sections()
	reads, uploads = rights(user, all_sections).get(doc.section, (False, False))
	if ptype in READ_PTYPES:
		return reads and file_seer(user, all_sections)(doc)
	if ptype == "delete" and _in_quotes(doc.section, all_sections):
		return False  # a customer's file is deleted by the managers only (Eng. Mohamed, 22-12-2026)
	return uploads


def section_has_permission(doc, ptype: str | None = None, user: str | None = None) -> bool:
	if is_manager(user):
		return doc.name not in closed_to(user)
	if ptype not in READ_PTYPES:
		return True  # writing a section is for the roles of the DocType: the managers
	return rights(user).get(doc.name, (False, False))[0]


def descendants(name: str, all_sections: dict) -> list[str]:
	"""A section and every section inside it."""
	out, todo = [], [name]
	while todo:
		current = todo.pop()
		if current in out:
			continue
		out.append(current)
		todo.extend(n for n, s in all_sections.items() if s.parent_section == current)
	return out


def validate_section(doc) -> None:
	doc.section_name = cstr(doc.section_name).strip()
	doc.local_folder = cstr(doc.local_folder).strip().replace("\\", "/").strip("/") or None
	parent = doc.parent_section
	seen = {doc.name}
	while parent:
		if parent in seen:
			frappe.throw(_("A section cannot be inside itself."))
		seen.add(parent)
		parent = frappe.db.get_value(SECTION, parent, "parent_section")
	if not doc.sort_order:
		last = frappe.get_all(
			SECTION,
			{"parent_section": doc.parent_section or ("is", "not set")},
			pluck="sort_order",
			order_by="sort_order desc",
			limit=1,
		)
		doc.sort_order = cint(last[0] if last else 0) + 1


@frappe.whitelist(methods=["POST"])
def new_folder(name: str, parent: str | None = None) -> str:
	"""A new folder made on the page, inside the folder open (Eng. Mohamed, 21-12-2026): by who
	uploads to that folder, or a main one by the database manager. It is seen and uploaded to as the
	folder it is in, and its folder on the device is under that one's, so a folder import finds it."""
	name = cstr(name).strip()
	if not name or "/" in name or "\\" in name:
		frappe.throw(_("Write the folder's name, without a slash."))
	if not (is_manager() if not parent else can_upload(parent)):
		frappe.throw(_("You cannot make a folder here."), frappe.PermissionError)
	same = {"parent_section": parent or ("is", "not set"), "section_name": name}
	if frappe.db.exists(SECTION, same):
		frappe.throw(_("There is a folder named {0} here already.").format(frappe.bold(name)))
	above = frappe.db.get_value(SECTION, parent, "local_folder") if parent else None
	device = f"{above}/{name}" if above else (None if parent else name)
	doc = frappe.get_doc(
		{
			"doctype": SECTION,
			"section_name": name,
			"parent_section": parent or None,
			"local_folder": device,
		}
	).insert(ignore_permissions=True)
	return doc.name


@frappe.whitelist(methods=["POST"])
def delete_folder(name: str) -> dict:
	"""A folder deleted from the page, with the folders and files in it (Eng. Mohamed, 21-12-2026):
	by the database manager only, as a file is. The files go first, then the folders from the deepest
	up, each by its own delete, so every one is in the Deleted Documents list."""
	if not is_manager():
		frappe.throw(_("Only the database manager deletes a folder."), frappe.PermissionError)
	if name in closed_to():
		frappe.throw(_("Only the admin deletes this folder."), frappe.PermissionError)
	if not frappe.db.exists(SECTION, name):
		frappe.throw(_("The folder is not there any more."))
	all_sections = {s.name: s for s in frappe.get_all(SECTION, fields=["name", "parent_section"])}
	folders = descendants(name, all_sections)
	files = frappe.get_all(FILE, {"section": ("in", folders)}, pluck="name", order_by="version asc")
	for file in files:
		frappe.delete_doc(FILE, file, ignore_permissions=True)
	for folder in reversed(folders):  # a folder after the ones in it
		frappe.delete_doc(SECTION, folder, ignore_permissions=True)
	return {"folders": len(folders), "files": len(files)}


# --- «🔒 الصلاحيات»: who sees a folder, chosen by name (Eng. Mohamed, 22-12-2026) ---------------------
#
# The admin opens any folder's permissions and picks for each person of the team: does not see it,
# sees and downloads, or sees and uploads. A folder is seen only where the folder it is in is seen;
# uploading to a folder uploads to the folders inside it. Saving turns the folder's roles into the
# people chosen: one left out closes it to everyone not chosen. In «عروض الأسعار» the customer's
# case still says who sees what; a person chosen there sees all of it, on top.

NO_ACCESS, READ_ACCESS, UPLOAD_ACCESS = "none", "read", "upload"
NOT_TEAM = ("Administrator", "Guest")


def is_admin(user: str | None = None) -> bool:
	return bool(set(frappe.get_roles(user)) & set(ADMINS))


def _check_admin() -> None:
	if not is_admin():
		frappe.throw(_("Only the admin sets who sees a folder."), frappe.PermissionError)


def _team() -> list:
	"""The staff in the admin's order (Staff Order in the settings), the rest by the alphabet."""
	team = frappe.get_all(
		"User",
		filters={"user_type": "System User", "enabled": 1, "name": ("not in", NOT_TEAM)},
		fields=["name", "full_name"],
		order_by="full_name asc",
	)
	order = cstr(frappe.db.get_single_value("Smart Power Settings", "staff_order")).split("\n")
	order = [name.strip() for name in order if name.strip()]

	def place(user):
		return next((n for n, name in enumerate(order) if cstr(user.full_name).startswith(name)), len(order))

	return sorted(team, key=place)


def _in_quotes(name: str, all_sections: dict) -> bool:
	return any(all_sections[n].local_folder == QUOTES_FOLDER for n in _up_to(name, all_sections))


def _gate(name: str, all_sections: dict) -> str | None:
	"""The folder a person must see to be chosen on this one: the folder above it, but for a customer's
	folder in «عروض الأسعار» the folder above «عروض الأسعار» itself, as the folders between are seen
	only through what is inside them (a person chosen there could otherwise never be chosen)."""
	path = _up_to(name, all_sections)
	root = next((n for n in path if all_sections[n].local_folder == QUOTES_FOLDER), None)
	return all_sections[root or name].parent_section


def _access(right: tuple) -> str:
	return UPLOAD_ACCESS if right[1] else READ_ACCESS if right[0] else NO_ACCESS


@frappe.whitelist()
def folder_access(name: str) -> dict:
	"""The folder and, for each person of the team, what they have of it now and of the folder it
	is in (what can be chosen for them here)."""
	_check_admin()
	all_sections = sections()
	if name not in all_sections:
		frappe.throw(_("The folder is not there any more."))
	s = all_sections[name]
	chosen = {r.user: _access((1, r.can_upload)) for r in s["users"]}
	gate, in_quotes = _gate(name, all_sections), _in_quotes(name, all_sections)
	people = []
	for u in _team():
		user_rights = rights(u.name, all_sections)
		above = user_rights.get(gate, (False, False)) if gate else (True, False)
		people.append(
			{
				"user": u.name,
				"full_name": u.full_name or u.name,
				"manager": is_manager(u.name),
				"above_reads": above[0],
				"above_uploads": above[1] and not in_quotes,  # in «عروض الأسعار» uploading is not passed down
				"access": _access(user_rights.get(name, (False, False))),
				"chosen": chosen.get(u.name),
			}
		)
	return {
		"name": name,
		"section_name": s.section_name,
		"in_quotes": in_quotes,
		"restricted": cint(s.restricted),
		"admin_only": cint(s.get("admin_only")),
		"roles": [{"role": r.role, "can_upload": cint(r.can_upload)} for r in s["roles"]],
		"people": people,
	}


@frappe.whitelist(methods=["POST"])
def set_folder_access(name: str, access: dict | str, admin_only: int | str = 0) -> dict:
	"""Saves the admin's choice: access is {user: none | read | upload}. Who cannot open the folder
	above, and the managers (who see everything), are left as they are. admin_only: the folder is
	the admin's alone, the database manager's too («الملاحظات», Eng. Mohamed, 22-12-2026)."""
	_check_admin()
	access = frappe.parse_json(access) if isinstance(access, str) else access
	all_sections = sections()
	if name not in all_sections:
		frappe.throw(_("The folder is not there any more."))
	gate = _gate(name, all_sections)
	picks = {}
	for u in _team():
		if is_manager(u.name):
			continue
		if gate and not rights(u.name, all_sections).get(gate, (False,))[0]:
			continue
		pick = access.get(u.name)
		picks[u.name] = pick if pick in (READ_ACCESS, UPLOAD_ACCESS) else NO_ACCESS
	doc = frappe.get_doc(SECTION, name)
	doc.admin_only = cint(admin_only)
	if doc.admin_only:
		picks = dict.fromkeys(picks, NO_ACCESS)
	if _in_quotes(name, all_sections):
		keep = {u: a for u, a in picks.items() if a != NO_ACCESS}
	else:
		closed = NO_ACCESS in picks.values()
		doc.restricted = int(closed)
		doc.set("roles", [])
		keep = {u: a for u, a in picks.items() if a == UPLOAD_ACCESS or (closed and a == READ_ACCESS)}
	doc.set("users", [{"user": u, "can_upload": int(a == UPLOAD_ACCESS)} for u, a in keep.items()])
	doc.save()
	names = {u.name: u.full_name or u.name for u in _team()}
	said = {
		NO_ACCESS: _("Does not see it"),
		READ_ACCESS: _("Sees and downloads"),
		UPLOAD_ACCESS: _("Uploads"),
	}
	doc.add_comment("Info", "، ".join(f"{names.get(u, u)}: {said[a]}" for u, a in picks.items()))
	return folder_access(name)


def section_on_trash(doc) -> None:
	if frappe.db.exists(SECTION, {"parent_section": doc.name}) or frappe.db.exists(
		FILE, {"section": doc.name}
	):
		frappe.throw(_("Empty the section first: it still holds sections or files."))


# --- files and their versions ---------------------------------------------------------------------


def _same(doc) -> dict:
	return {"section": doc.section, "title": doc.title}


def before_insert(doc) -> None:
	doc.title = cstr(doc.title).strip()
	last = frappe.get_all(FILE, _same(doc), pluck="version", order_by="version desc", limit=1)
	doc.version = cint(last[0] if last else 0) + 1
	doc.is_latest = 1
	doc.uploaded_by = frappe.session.user
	from smart_power.sp_core.catalogue_links import carry_items

	carry_items(doc)  # a new version keeps the items it is for (22-12-2026)


def validate_file(doc) -> None:
	doc.title = cstr(doc.title).strip()
	doc.drive_link = cstr(doc.drive_link).strip() or None
	if doc.drive_link and not doc.drive_link.startswith("https://"):
		frappe.throw(_("The link on the Drive starts with https://."))
	if not doc.file and not doc.drive_link and not strip_html(cstr(doc.body)).strip():
		frappe.throw(_("Upload a file, give its link on the Drive or write the note."))
	if not doc.file and not doc.drive_link and doc.kind == KINDS[0]:
		doc.kind = NOTE
	from smart_power.sp_core.catalogue_links import tidy_kind

	tidy_kind(doc)  # a picture under the catalogues is a file; a datasheet a datasheet (22-12-2026)
	doc.audience = audience_of(doc)  # who sees it in a customer's folder (22-12-2026)
	_keep_file(doc)


def _keep_file(doc) -> None:
	"""The file made private and attached to its record; its size and content kept, and a file
	already in the section refused."""
	if not doc.file:
		doc.content_hash = None
		if not doc.drive_link:  # a file on the Drive keeps the size it was given
			doc.file_size = 0
		return
	ours = {"file_url": doc.file, "attached_to_doctype": FILE}
	mine = {"file_url": doc.file, "owner": frappe.session.user}
	name = (
		frappe.db.get_value("File", {**ours, "attached_to_name": doc.name})
		# uploaded on the page, not attached yet
		or frappe.db.get_value("File", {**mine, "attached_to_name": ("is", "not set")})
		# uploaded in the form of a record not saved yet («new-sp-library-file-1»)
		or frappe.db.get_value("File", {**mine, **ours, "attached_to_name": ("like", "new-%")})
	)
	if not name:
		frappe.throw(_("Upload the file again: it was not found."))
	file_doc = frappe.get_doc("File", name)
	doc.content_hash = file_doc.content_hash
	doc.file_size = cint(file_doc.file_size)
	there = doc.content_hash and frappe.db.get_value(
		FILE,
		{"section": doc.section, "content_hash": doc.content_hash, "name": ("!=", doc.name)},
		["title", "version"],
		as_dict=True,
	)
	if there:  # checked before the file is attached, so a refused file is not kept
		frappe.throw(
			_("This file is already in the section: {0} (version {1}).").format(
				frappe.bold(there.title), there.version
			)
		)
	if not file_doc.is_private:
		file_doc = _private_copy(file_doc)
	if file_doc.attached_to_name != doc.name:
		file_doc.attached_to_doctype = FILE
		file_doc.attached_to_name = doc.name
		file_doc.attached_to_field = "file"
		file_doc.save(ignore_permissions=True)
		doc.file = file_doc.file_url
	make_thumbnail(file_doc)


def is_image(file_url: str | None) -> bool:
	return bool(file_url) and file_url.rsplit(".", 1)[-1].lower() in IMAGE_EXTENSIONS


def has_preview(file_url: str | None) -> bool:
	"""A picture, or a PDF shown by its first page."""
	return is_image(file_url) or (bool(file_url) and file_url.rsplit(".", 1)[-1].lower() == PDF_EXTENSION)


def _bytes(file_doc) -> bytes:
	"""A file's own bytes. Frappe's get_content alone reads a small PDF or picture as a windows-1250
	text when it can: a PDF reader refuses that, and a copy saved from it is another file."""
	content = file_doc.get_content(encodings=())
	return content.encode() if isinstance(content, str) else content


def _first_page(content: bytes):
	"""A PDF's first page as a picture, by pypdfium2 (pyproject.toml); None without it."""
	try:
		import pypdfium2 as pdfium
	except ImportError:
		return None
	pdf = pdfium.PdfDocument(content)
	try:
		page = pdf[0]
		width, height = page.get_size()
		# drawn at twice the small picture's side, then made small, so the text stays sharp
		scale = 2 * THUMBNAIL_PX / max(width, height, 1)  # sp-allow-number: twice the side
		return page.render(scale=scale).to_pil()
	finally:
		pdf.close()


def make_thumbnail(file_doc) -> None:
	"""A picture's small copy, or a PDF's first page, shown beside it in the list (Eng. Mohamed,
	21-12-2026): a private file attached to the same record, so it is seen by those who see the file
	and goes with it. Made here, as Frappe's own File.make_thumbnail writes under public/ only. A
	picture or a PDF that cannot be read (a PDF with a password) keeps none."""
	if file_doc.thumbnail_url or not has_preview(file_doc.file_url):
		return
	from PIL import Image, ImageOps

	try:
		if is_image(file_doc.file_url):
			with Image.open(BytesIO(_bytes(file_doc))) as picture:
				small = ImageOps.exif_transpose(picture).convert("RGB")
		else:
			page = _first_page(_bytes(file_doc))
			if page is None:
				return
			small = page.convert("RGB")
		small.thumbnail((THUMBNAIL_PX, THUMBNAIL_PX))
		out = BytesIO()
		small.save(out, "JPEG", quality=THUMBNAIL_QUALITY)
	except Exception:
		frappe.log_error(title=f"SP Library: no small picture of {file_doc.file_url}")
		return
	stem = os.path.splitext(file_doc.file_name or "picture")[0]
	thumb = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"{stem}_small.jpg",
			"content": out.getvalue(),
			"is_private": 1,
			"attached_to_doctype": file_doc.attached_to_doctype,
			"attached_to_name": file_doc.attached_to_name,
		}
	).insert(ignore_permissions=True)
	file_doc.db_set("thumbnail_url", thumb.file_url, update_modified=False)


def _private_copy(file_doc):
	"""A file uploaded as public, kept as a private copy.

	Making the same file private would move it to private/files under the same name, and Frappe
	refuses that when a file of that name is there already: a second version uploaded under the same
	name. A new private file is given a name of its own. The public one goes, unless another record
	uses it: its record and its file on disk, which Frappe keeps because the private copy has the
	same content, so it stayed readable at /files/ (a file of a section only some roles see)."""
	copy = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": file_doc.file_name,
			"content": _bytes(file_doc),
			"is_private": 1,
		}
	).insert(ignore_permissions=True)
	if not file_doc.attached_to_name or file_doc.attached_to_name.startswith("new-"):
		public_path = file_doc.get_full_path()
		frappe.delete_doc("File", file_doc.name, ignore_permissions=True)
		shared = frappe.db.exists("File", {"file_url": file_doc.file_url})
		if not shared and os.path.exists(public_path):
			os.remove(public_path)
	return copy


def after_insert(doc) -> None:
	"""The new version is the latest; the one before stays, no longer the latest."""
	for name in frappe.get_all(FILE, {**_same(doc), "is_latest": 1, "name": ("!=", doc.name)}, pluck="name"):
		frappe.db.set_value(FILE, name, "is_latest", 0, update_modified=False)


def on_trash(doc) -> None:
	if not doc.is_latest:
		return
	previous = frappe.get_all(
		FILE, {**_same(doc), "name": ("!=", doc.name)}, pluck="name", order_by="version desc", limit=1
	)
	if previous:
		frappe.db.set_value(FILE, previous[0], "is_latest", 1, update_modified=False)


# --- the library page -----------------------------------------------------------------------------


def _row(r, section_names: dict, versions: dict) -> dict:
	return {
		**r,
		"section_name": section_names.get(r.section, ""),
		"versions": versions.get((r.section, r.title), 1),
		"creation": str(getdate(r.creation)),
		"doc_date": str(r.doc_date) if r.doc_date else "",
	}


@frappe.whitelist()
def tree() -> dict:
	"""The sections the user sees, in their order, each with its number of files and whether the
	user may upload to it, and the folder names left out of the database, which an import
	passes over."""
	all_sections = sections()
	user_rights = rights(all_sections=all_sections)
	seen = [name for name, (reads, _up) in user_rights.items() if reads]
	counts: dict = {}
	shown = frappe.get_all(
		FILE,
		{"is_latest": 1, "section": ("in", seen or [""])},
		["section", "audience", "uploaded_by", "kind", "file", "title"],
	)
	seen_file = file_seer(all_sections=all_sections)
	for r in shown:
		if seen_file(r):
			counts[r.section] = counts.get(r.section, 0) + 1
	rows = [
		{
			"name": name,
			"section_name": s.section_name,
			"parent_section": s.parent_section if s.parent_section in user_rights else None,
			"description": s.description,
			"local_folder": s.local_folder,
			"files": counts.get(name, 0),
			"can_upload": user_rights[name][1],
			# who uploads deletes, but not a customer's file: the managers only (22-12-2026)
			"can_delete": user_rights[name][1] and (is_manager() or not _in_quotes(name, all_sections)),
		}
		for name, s in all_sections.items()
		if user_rights[name][0]
	]
	left_out = frappe.get_file_json(frappe.get_app_path("smart_power", *SEED)).get("left_out", [])
	return {
		"sections": rows,
		"is_manager": is_manager(),
		"is_admin": is_admin(),
		"kinds": list(KINDS),
		"left_out": left_out,
	}


def agreed_files(names: list[str], all_sections: dict) -> set[str]:
	"""The files of the quote agreed with the customer, in the customers' folders among these
	sections (Eng. Mohamed, 24-12-2026): the sheet and the PDF uploaded for it, and each PDF of it the
	system sent (its title holds the quote's number, case_archive)."""
	folders = {all_sections[n].get("case"): n for n in names if all_sections[n].get("case")}
	if not folders:
		return set()
	out, agreed = set(), {}
	for q in frappe.get_all(
		"Quotation",
		{"sp_case": ("in", list(folders)), "sp_is_approved": 1, "docstatus": 1},
		["name", "sp_case", "sp_outside_sheet", "sp_outside_pdf"],
	):
		out |= {f for f in (q.sp_outside_sheet, q.sp_outside_pdf) if f}
		agreed[folders[q.sp_case]] = q.name
	quotes = {"section": ("in", list(agreed) or [""]), "kind": "Price Quote"}
	for r in frappe.get_all(FILE, quotes, ["name", "section", "title"]):
		if agreed[r.section] in cstr(r.title):
			out.add(r.name)
	return out


@frappe.whitelist()
def files(section: str | None = None, search: str | None = None, kind: str | None = None) -> list[dict]:
	"""The latest version of the files of a section and the sections inside it (every section the
	user sees when none), each with how many versions it has; a search looks in the title, brand,
	model and notes."""
	all_sections = sections()
	user_rights = rights(all_sections=all_sections)
	seen = [name for name, (reads, _up) in user_rights.items() if reads]
	if section:
		if not user_rights.get(section, (False, False))[0]:
			frappe.throw(_("You cannot see this section."), frappe.PermissionError)
		seen = [n for n in descendants(section, all_sections) if n in seen]
	filters = {"is_latest": 1, "section": ("in", seen or [""])}
	if kind:
		filters["kind"] = kind
	or_filters = None
	if search and search.strip():
		like = f"%{search.strip()}%"
		or_filters = {field: ("like", like) for field in ("title", "brand", "model", "notes")}
		# a catalogue is found by the name, code or model of an item it is for too (22-12-2026)
		from smart_power.sp_core.catalogue_links import files_of_items

		item_or = {f: ("like", like) for f in ("name", "item_name", "sp_model")}
		by_item = files_of_items(frappe.get_all("Item", or_filters=item_or, pluck="name"))
		if by_item:
			or_filters["name"] = ("in", list(by_item))
	rows = frappe.get_all(FILE, filters, FILE_FIELDS, or_filters=or_filters, order_by="title asc")
	# the agreed quote's files show even when a newer version of the same name took their place
	agreed = agreed_files(seen, all_sections)
	older = {**filters, "is_latest": 0, "name": ("in", list(agreed) or [""])}
	rows += frappe.get_all(FILE, older, FILE_FIELDS, or_filters=or_filters)
	rows.sort(key=lambda r: (cstr(r.title).lower(), -cint(r.is_latest)))
	shown = file_seer(all_sections=all_sections)
	rows = [r for r in rows if shown(r)]
	versions: dict = {}
	titles = list({r.title for r in rows})
	same = {"section": ("in", seen or [""]), "title": ("in", titles or [""])}
	for r in frappe.get_all(FILE, same, ["section", "title"]):
		versions[(r.section, r.title)] = versions.get((r.section, r.title), 0) + 1
	pictures = [r.file for r in rows if has_preview(r.file)] or [""]
	thumbs = dict(
		frappe.get_all(
			"File",
			{"file_url": ("in", pictures), "thumbnail_url": ("is", "set")},
			["file_url", "thumbnail_url"],
			as_list=True,
		)
	)
	names = {n: s.section_name for n, s in all_sections.items()}
	tied = {}  # the items of the price list each file is for (22-12-2026)
	on_page = {"parent": ("in", [r.name for r in rows] or [""])}
	for link in frappe.get_all("SP Library File Item", on_page, ["parent"]):
		tied[link.parent] = tied.get(link.parent, 0) + 1
	return [
		{
			**_row(r, names, versions),
			"thumb": thumbs.get(r.file),
			"items": tied.get(r.name, 0),
			"agreed": r.name in agreed,
		}
		for r in rows
	]


# a sheet's or a document's first lines, shown small beside it as a picture of what is in it
# (Eng. Mohamed, 21-12-2026); the browser writes them, so the Arabic joins as it should
PEEK_SHEETS = ("xlsx", "xlsm")
PEEK_DOCUMENTS = ("docx",)
PEEK_TEXTS = ("txt", "csv")
PEEK_LINES = 8  # sp-allow-number: lines shown small
PEEK_COLUMNS = 6  # sp-allow-number: a sheet's columns shown small
PEEK_SCAN = 60  # sp-allow-number: rows read to find the lines that are not empty
PEEK_CHARS = 60  # sp-allow-number: the letters kept of a line
PEEK_MAX_MB = 25  # sp-allow-number: a larger file is not read for it
PEEK_CACHE = "sp_library_peek"


@frappe.whitelist()
def peek(name: str) -> dict:
	"""The first lines of a file of the database: {"rows": [[cell, …], …]} of a sheet's first page,
	{"lines": […]} of a document or a text; {} for any other file or one that cannot be read. Kept by
	the file's content, so a file is read once."""
	doc = frappe.get_doc(FILE, name)
	doc.check_permission("read")
	type_ = cstr(doc.file).rsplit(".", 1)[-1].lower()
	if type_ not in (*PEEK_SHEETS, *PEEK_DOCUMENTS, *PEEK_TEXTS) or not doc.file:
		return {}
	if cint(doc.file_size) > PEEK_MAX_MB * 1024 * 1024:  # sp-allow-number: bytes in a megabyte
		return {}
	key = doc.content_hash or doc.name
	kept = frappe.cache.hget(PEEK_CACHE, key)
	if kept is not None:
		return kept
	try:
		content = _bytes(frappe.get_doc("File", {"file_url": doc.file}))
		if type_ in PEEK_SHEETS:
			found = {"rows": _sheet_rows(content)}
		elif type_ in PEEK_DOCUMENTS:
			found = {"lines": _document_lines(content)}
		else:
			text = content.decode("utf-8-sig", errors="replace")
			found = {"lines": [_cut(line) for line in text.splitlines() if line.strip()][:PEEK_LINES]}
	except Exception:
		found = {}
	frappe.cache.hset(PEEK_CACHE, key, found)
	return found


def _cut(value) -> str:
	return cstr(value).strip()[:PEEK_CHARS]


def _sheet_rows(content: bytes) -> list[list[str]]:
	from openpyxl import load_workbook

	book = load_workbook(BytesIO(content), read_only=True, data_only=True)
	try:
		out = []
		for row in book.active.iter_rows(max_row=PEEK_SCAN, max_col=PEEK_COLUMNS, values_only=True):
			cells = ["" if v is None else _cut(v) for v in row]
			while cells and not cells[-1]:  # the empty cells after the row's last one
				cells.pop()
			if cells:
				out.append(cells)
			if len(out) >= PEEK_LINES:
				break
		return out
	finally:
		book.close()


def _paragraphs(content: bytes):
	"""A Word document's paragraphs, in order, read from its XML: no library needed."""
	import html
	import re
	import zipfile

	with zipfile.ZipFile(BytesIO(content)) as docx:
		xml = docx.read("word/document.xml").decode("utf-8", errors="replace")
	for paragraph in re.findall(r"<w:p[ >].*?</w:p>", xml, flags=re.S):
		text = "".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", paragraph))
		if text.strip():
			yield html.unescape(text)


def _document_lines(content: bytes) -> list[str]:
	"""A Word document's first paragraphs, cut short."""
	out = []
	for text in _paragraphs(content):
		out.append(_cut(text))
		if len(out) >= PEEK_LINES:
			break
	return out


# a Word document shown in the database's viewer (Eng. Mohamed, 21-12-2026): the browser cannot show
# a .docx, so a press only downloaded it
SHOWN_DOCUMENTS = ("docx",)


@frappe.whitelist()
def as_html(name: str) -> dict:
	"""A Word document of the database as a page: {"html": …}, with its headings, tables, lists and
	pictures by mammoth (pyproject.toml), else its paragraphs; {} for another file or one too large.
	The page is shown in a frame that runs no script."""
	import html

	doc = frappe.get_doc(FILE, name)
	doc.check_permission("read")
	if cstr(doc.file).rsplit(".", 1)[-1].lower() not in SHOWN_DOCUMENTS:
		return {}
	if cint(doc.file_size) > PEEK_MAX_MB * 1024 * 1024:  # sp-allow-number: bytes in a megabyte
		return {}
	content = _bytes(frappe.get_doc("File", {"file_url": doc.file}))
	try:
		import mammoth

		page = mammoth.convert_to_html(BytesIO(content)).value
	except Exception:
		page = ""
	if not page.strip():
		page = "".join(f"<p>{html.escape(text)}</p>" for text in _paragraphs(content))
	return {"html": page}


@frappe.whitelist()
def versions(name: str) -> list[dict]:
	"""Every version of a file, the newest first."""
	doc = frappe.get_doc(FILE, name)
	doc.check_permission("read")
	all_sections = sections()
	names = {n: s.section_name for n, s in all_sections.items()}
	rows = frappe.get_all(FILE, _same(doc), [*FILE_FIELDS, "body"], order_by="version desc")
	shown = file_seer(all_sections=all_sections)
	rows = [r for r in rows if shown(r)]
	return [_row(r, names, {}) for r in rows]


def _title_of(file_url: str) -> str:
	"""The file's name without its extension, and without the end Frappe adds to a name already
	taken on disk (the last characters of its content hash: «catalogue.pdf» saved as
	«catalogue3f9a1c.pdf»), so a second version of «catalogue.pdf» is titled «catalogue» too."""
	row = frappe.db.get_value("File", {"file_url": file_url}, ["file_name", "content_hash"], as_dict=True)
	name = (row and row.file_name) or os.path.basename(file_url)
	stem = os.path.splitext(name)[0].strip()
	added = row and row.content_hash and row.content_hash[-FRAPPE_NAME_SUFFIX:]
	if added and len(stem) > FRAPPE_NAME_SUFFIX and stem.endswith(added):
		stem = stem[:-FRAPPE_NAME_SUFFIX].strip()
	return stem or name


@frappe.whitelist()
def add(
	section: str,
	file_urls: str,
	kind: str | None = None,
	brand: str | None = None,
	model: str | None = None,
	doc_date: str | None = None,
	notes: str | None = None,
	title: str | None = None,
) -> list[str]:
	"""Files uploaded to a section, each its own record titled by its name (or the title given, for
	one file). A title already in the section makes the file its next version."""
	urls = [u for u in json.loads(file_urls or "[]") if u]
	if not urls:
		frappe.throw(_("Choose the files to upload."))
	names = []
	for url in urls:
		record = {
			"doctype": FILE,
			"section": section,
			"title": (title if title and len(urls) == 1 else "") or _title_of(url),
			"kind": kind or KINDS[0],
			"brand": brand,
			"model": model,
			"doc_date": doc_date or None,
			"notes": notes,
			"file": url,
		}
		names.append(_insert(record, url))
	return names


def _insert(record: dict, url: str) -> str:
	"""The record saved; when it is refused, the file uploaded for it is not left behind."""
	try:
		return frappe.get_doc(record).insert().name
	except Exception:
		left = frappe.db.get_value(
			"File", {"file_url": url, "owner": frappe.session.user, "attached_to_name": ("is", "not set")}
		)
		if left:
			frappe.delete_doc("File", left, ignore_permissions=True)
		raise


@frappe.whitelist()
def add_version(name: str, file_url: str, notes: str | None = None, doc_date: str | None = None) -> str:
	"""A new version of a file: the same section, title, kind, brand and model."""
	old = frappe.get_doc(FILE, name)
	old.check_permission("read")
	record = {
		"doctype": FILE,
		**{f: old.get(f) for f in ("section", "title", "kind", "brand", "model", "item")},
		"doc_date": doc_date or None,
		"notes": notes,
		"file": file_url,
	}
	return _insert(record, file_url)


@frappe.whitelist()
def add_note(section: str, title: str, body: str, kind: str | None = None) -> str:
	"""A written note, without a file."""
	doc = frappe.get_doc(
		{"doctype": FILE, "section": section, "title": title, "body": body, "kind": kind or NOTE}
	).insert()
	return doc.name


@frappe.whitelist(methods=["POST"])
def add_link(
	section: str,
	title: str,
	drive_link: str,
	kind: str | None = None,
	doc_date: str | None = None,
	notes: str | None = None,
	local_path: str | None = None,
	file_size: int | None = None,
) -> str:
	"""A file larger than the server takes (100 MB), kept on the Drive: its record holds the link
	(Eng. Mohamed, 21-12-2026). Its title is its name with the extension, so its type is seen. The
	same link already in the section is not added again."""
	if not can_upload(section):
		frappe.throw(_("You cannot upload to this section."), frappe.PermissionError)
	link = cstr(drive_link).strip()
	there = frappe.db.get_value(FILE, {"section": section, "drive_link": link}, "title")
	if there:
		frappe.throw(_("This link is already in the section: {0}.").format(frappe.bold(there)))
	doc = frappe.get_doc(
		{
			"doctype": FILE,
			"section": section,
			"title": cstr(title).strip(),
			"drive_link": link,
			"kind": kind or KINDS[0],
			"doc_date": doc_date or None,
			"notes": notes,
			"local_path": local_path,
			"file_size": cint(file_size),
		}
	).insert(ignore_permissions=True)
	return doc.name


# --- the sections of the company's data folder ----------------------------------------------------

SEED = ("sp_core", "library_sections.json")


def seed_sections() -> int:
	"""The library's sections as the company's data folder has them (library_sections.json), on a
	site that has none yet. Returns how many were made. The folders left out (passwords, ID cards,
	the workers' papers, the people's data) have no section: they stay on the office computer."""
	if frappe.db.count(SECTION):
		return 0
	seed = frappe.get_file_json(frappe.get_app_path("smart_power", *SEED))
	made = 0

	def make(nodes: list, parent: str | None) -> None:
		nonlocal made
		for order, node in enumerate(nodes, 1):
			doc = frappe.get_doc(
				{
					"doctype": SECTION,
					"section_name": node["name"],
					"parent_section": parent,
					"sort_order": order,
					"local_folder": node.get("folder"),
					"restricted": cint(node.get("restricted")),
					"admin_only": cint(node.get("admin_only")),
					"roles": [{"role": role, "can_upload": up} for role, up in node.get("roles", [])],
				}
			).insert(ignore_permissions=True)
			made += 1
			make(node.get("children", []), doc.name)

	make(seed["sections"], None)
	return made


def arrange_sections(dropped: tuple = ()) -> list[str]:
	"""The sections as library_sections.json has them now, on a site that has them already (the main
	sections, Eng. Mohamed, 20-12-2026): each kept by its folder on the device, so its files stay with it,
	named, moved and ordered again; the new ones made. The dropped folders are deleted when empty; those
	holding files or folders stay where they are. Returns those kept."""
	seed = frappe.get_file_json(frappe.get_app_path("smart_power", *SEED))
	by_folder = {
		r.local_folder: r.name
		for r in frappe.get_all(SECTION, fields=["name", "local_folder"])
		if r.local_folder
	}

	def place(nodes: list, parent: str | None) -> None:
		for order, node in enumerate(nodes, 1):
			values = {"section_name": node["name"], "parent_section": parent, "sort_order": order}
			roles = [{"role": role, "can_upload": up} for role, up in node.get("roles", [])]
			name = by_folder.get(node.get("folder"))
			if name:
				doc = frappe.get_doc(SECTION, name)
				doc.update(values)
				if cint(node.get("restricted")) and not doc.restricted:
					doc.restricted = 1
					doc.set("roles", roles)
				doc.save(ignore_permissions=True)
			else:
				doc = frappe.get_doc(
					{
						"doctype": SECTION,
						**values,
						"local_folder": node.get("folder"),
						"restricted": cint(node.get("restricted")),
						"roles": roles,
					}
				).insert(ignore_permissions=True)
			place(node.get("children", []), doc.name)

	place(seed["sections"], None)
	kept = []
	for folder in sorted(dropped, key=lambda f: f.count("/"), reverse=True):
		name = by_folder.get(folder)
		if not name or not frappe.db.exists(SECTION, name):
			continue
		if frappe.db.exists(SECTION, {"parent_section": name}) or frappe.db.exists(FILE, {"section": name}):
			kept.append(folder)
			continue
		frappe.delete_doc(SECTION, name, ignore_permissions=True)
	return kept
