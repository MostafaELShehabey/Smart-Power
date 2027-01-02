"""مكتبة سمارت باور (Smart Power Library): sections, versions, notes and who sees what (12-12-2026)."""

import json
import os
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from smart_power.sp_core import library as lib
from smart_power.sp_core.file_view import as_html
from smart_power.tests.utils import make_user


def make_section(name, parent=None, restricted=0, roles=()):
	return frappe.get_doc(
		{
			"doctype": lib.SECTION,
			"section_name": name,
			"parent_section": parent,
			"restricted": restricted,
			"roles": [{"role": role, "can_upload": up} for role, up in roles],
		}
	).insert(ignore_permissions=True)


def uploaded(content, file_name="catalogue.txt"):
	"""A file uploaded by the current user and not yet attached, as the page's uploader leaves it."""
	return frappe.get_doc(
		{"doctype": "File", "file_name": file_name, "content": content, "is_private": 0}
	).insert(ignore_permissions=True)


def urls(prefix: bytes) -> str:
	"""One new file, uploaded, as the page sends it."""
	return json.dumps([uploaded(prefix + b" " + frappe.generate_hash().encode()).file_url])


class TestLibrary(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.designer = make_user("sp.lib.designer@example.com", ("system_designer",))
		cls.accountant = make_user("sp.lib.accountant@example.com", ("accountant",))
		cls.camelia = make_user("sp.lib.camelia@example.com", ("lead_intake",))
		tag = frappe.generate_hash(length=6)
		cls.main = make_section(f"_Solar {tag}").name
		cls.catalogues = make_section("Catalogues", cls.main, roles=[("SP System Designer", 1)]).name
		cls.panels = make_section("Panels", cls.catalogues).name
		cls.accounts = make_section(
			f"_Supplier accounts {tag}", restricted=1, roles=[("SP Accountant", 1)]
		).name

	def tearDown(self):
		frappe.set_user("Administrator")

	def test_a_file_of_the_same_title_is_its_next_version(self):
		first = lib.add(self.panels, urls(b"v1"))[0]
		second = lib.add(self.panels, urls(b"v2"))[0]
		one, two = frappe.get_doc(lib.FILE, first), frappe.get_doc(lib.FILE, second)
		self.assertEqual((one.title, two.title), ("catalogue", "catalogue"))
		self.assertEqual(two.version, one.version + 1)
		self.assertFalse(one.is_latest)
		self.assertTrue(two.is_latest)
		# the file is private and belongs to its record
		attached = frappe.db.get_value(
			"File", {"file_url": two.file}, ["is_private", "attached_to_doctype", "attached_to_name"]
		)
		self.assertEqual(attached, (1, lib.FILE, two.name))
		shown = [r for r in lib.files(self.panels) if r["title"] == "catalogue"]
		self.assertEqual([(r["version"], r["versions"]) for r in shown], [(two.version, two.version)])
		frappe.delete_doc(lib.FILE, second)  # deleting the latest: the one before is the latest again
		self.assertTrue(frappe.db.get_value(lib.FILE, first, "is_latest"))

	def test_a_picture_is_shown_by_its_small_copy(self):
		from io import BytesIO

		from PIL import Image

		out = BytesIO()
		Image.new("RGB", (800, 600), "#1f4678").save(out, "PNG")  # sp-allow-number: a picture's size
		name = lib.add(self.panels, json.dumps([uploaded(out.getvalue(), "panel label.png").file_url]))[0]
		record = frappe.get_doc(lib.FILE, name)
		row = next(r for r in lib.files(self.panels) if r["name"] == name)
		self.assertTrue(row["thumb"])
		small = frappe.get_doc("File", {"file_url": row["thumb"]})
		# private and with the picture's record, so only those who see the picture see it
		self.assertEqual((small.is_private, small.attached_to_name), (1, record.name))
		with Image.open(small.get_full_path()) as picture:
			self.assertLessEqual(max(picture.size), lib.THUMBNAIL_PX)
		other = lib.add(self.panels, urls(b"t"))[0]
		text = next(r for r in lib.files(self.panels) if r["name"] == other)
		self.assertIsNone(text["thumb"])  # a file that is not a picture has none

	def test_a_pdf_is_shown_by_its_first_page(self):
		from PIL import Image

		from smart_power.tests.test_quote_send import blank_pdf

		pdf = blank_pdf() + b"%" + frappe.generate_hash().encode()  # a comment after the end: still read
		name = lib.add(self.panels, json.dumps([uploaded(pdf, "datasheet.pdf").file_url]))[0]
		row = next(r for r in lib.files(self.panels) if r["name"] == name)
		self.assertTrue(row["thumb"])
		# the private copy is the file uploaded, byte for byte
		with open(frappe.get_doc("File", {"file_url": row["file"]}).get_full_path(), "rb") as kept:
			self.assertEqual(kept.read(), pdf)
		with Image.open(frappe.get_doc("File", {"file_url": row["thumb"]}).get_full_path()) as page:
			self.assertEqual(page.format, "JPEG")

	def test_a_sheet_and_a_document_are_shown_by_their_first_lines(self):
		import io
		import zipfile

		from openpyxl import Workbook

		book = Workbook()
		book.active.append(["SETTING ABB ONGRID", None, "P1"])
		book.active.append([])  # an empty row is left out
		book.active.append(["الجهد", 380])
		sheet = io.BytesIO()
		book.save(sheet)
		name = lib.add(self.panels, json.dumps([uploaded(sheet.getvalue(), "setting.xlsx").file_url]))[0]
		self.assertEqual(lib.peek(name)["rows"][:2], [["SETTING ABB ONGRID", "", "P1"], ["الجهد", "380"]])
		document = io.BytesIO()
		with zipfile.ZipFile(document, "w") as docx:
			first, empty = "<w:p><w:r><w:t>عرض سعر</w:t></w:r></w:p>", "<w:p></w:p>"
			body = first + empty + "<w:p><w:r><w:t>INVT &amp; ABB</w:t></w:r></w:p>"
			xml = f'<w:document xmlns:w="w"><w:body>{body}</w:body></w:document>'
			docx.writestr("word/document.xml", xml)
		name = lib.add(self.panels, json.dumps([uploaded(document.getvalue(), "offer.docx").file_url]))[0]
		self.assertEqual(lib.peek(name), {"lines": ["عرض سعر", "INVT & ABB"]})

	def test_a_word_document_is_shown_as_a_page(self):
		import io
		import zipfile

		w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
		rels = "http://schemas.openxmlformats.org/package/2006/relationships"
		office = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
		document = io.BytesIO()
		with zipfile.ZipFile(document, "w") as docx:
			docx.writestr(
				"[Content_Types].xml",
				'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
				'<Default Extension="rels"'
				' ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
				'<Default Extension="xml" ContentType="application/xml"/></Types>',
			)
			docx.writestr(
				"_rels/.rels",
				f'<Relationships xmlns="{rels}">'
				f'<Relationship Id="r1" Type="{office}" Target="word/document.xml"/></Relationships>',
			)
			body = "<w:p><w:r><w:t>عرض سعر</w:t></w:r></w:p><w:p><w:r><w:t>INVT &amp; ABB</w:t></w:r></w:p>"
			xml = f'<w:document xmlns:w="{w}"><w:body>{body}</w:body></w:document>'
			docx.writestr("word/document.xml", xml)
		name = lib.add(self.panels, json.dumps([uploaded(document.getvalue(), "offer.docx").file_url]))[0]
		page = as_html(frappe.db.get_value(lib.FILE, name, "file"))["html"]
		self.assertIn("<p>عرض سعر</p>", page)
		self.assertIn("INVT &amp; ABB", page)
		other = lib.add(self.panels, urls(b"not a document"))[0]
		self.assertEqual(
			as_html(frappe.db.get_value(lib.FILE, other, "file")), {}
		)  # a text is not made a page

	def test_a_folder_is_made_where_its_maker_uploads(self):
		frappe.db.set_value(lib.SECTION, self.catalogues, "local_folder", "solar/Catalogues")
		frappe.set_user(self.designer)  # uploads to the catalogues
		name = lib.new_folder("  INVT  ", self.panels)
		folder = frappe.get_doc(lib.SECTION, name)
		self.assertEqual((folder.section_name, folder.parent_section), ("INVT", self.panels))
		self.assertTrue(lib.can_upload(name))  # files go into it as into the folder it is in
		self.assertTrue(lib.add(name, urls(b"invt")))
		self.assertRaises(frappe.ValidationError, lib.new_folder, "INVT", self.panels)  # there already
		self.assertRaises(frappe.ValidationError, lib.new_folder, "a/b", self.panels)
		under = lib.new_folder("GD170", self.catalogues)
		self.assertEqual(frappe.db.get_value(lib.SECTION, under, "local_folder"), "solar/Catalogues/GD170")
		self.assertRaises(frappe.PermissionError, lib.new_folder, "Main", None)  # a main one: the manager's
		self.assertRaises(frappe.PermissionError, lib.new_folder, "x", self.accounts)  # not his
		frappe.set_user(self.camelia)
		self.assertRaises(frappe.PermissionError, lib.new_folder, "y", self.panels)  # reads, not uploads

	def test_a_folder_is_deleted_with_what_is_in_it_by_the_manager(self):
		folder = lib.new_folder("Old offers", self.catalogues)
		inner = lib.new_folder("2025", folder)
		lib.add(folder, urls(b"one"))
		lib.add(inner, urls(b"two"))
		lib.add(inner, urls(b"two again"))  # its next version
		frappe.set_user(self.designer)  # uploads there, deletes nothing
		self.assertRaises(frappe.PermissionError, lib.delete_folder, folder)
		frappe.set_user("Administrator")
		self.assertEqual(lib.delete_folder(folder), {"folders": 2, "files": 3})
		for name in (folder, inner):
			self.assertFalse(frappe.db.exists(lib.SECTION, name))
		self.assertFalse(frappe.db.exists(lib.FILE, {"section": ("in", [folder, inner])}))
		self.assertTrue(frappe.db.exists(lib.SECTION, self.catalogues))  # the one it was in stays

	def test_the_suppliers_lists_are_arranged_by_the_company_then_the_year(self):
		from smart_power.sp_core import supplier_lists as lists

		root = make_section("_Lists " + frappe.generate_hash(length=6), self.main).name
		old, new, closed = (make_section(year, root).name for year in ("2025", "2026", "2024"))
		frappe.db.set_value(lib.SECTION, closed, "restricted", 1)  # its own permissions: it stays
		kept = make_section("شركة ألف", closed).name
		a25, a26 = make_section("شركة ألف", old).name, make_section("الف", new).name
		b25, b26 = make_section("باء (أحمد)", old).name, make_section("باء", new).name
		c25, c26 = make_section("جيم شمس", old).name, make_section("جيم ري", new).name
		file = lib.add(a25, urls(b"list"))[0]
		with patch.object(lists, "LISTS_FOLDER", "_sp test lists"):
			frappe.db.set_value(lib.SECTION, root, "local_folder", "_sp test lists")
			frappe.db.set_value(lib.SECTION, a25, "local_folder", "_sp test lists/2025/شركة ألف")
			said = lists.plan()
			company = {r["name"]: r["company"] for r in said["rows"]}
			self.assertEqual((company[a25], company[b25]), (company[a26], company[b26]))
			self.assertNotEqual(company[c25], company[c26])
			self.assertEqual((said["kept"], kept in company), (["2024"], False))
			company[c25] = company[c26] = company[b26]  # the admin says they are one
			frappe.set_user(self.designer)
			self.assertRaises(frappe.PermissionError, lists.arrange, company)
			frappe.set_user("Administrator")
			self.assertEqual(lists.arrange(company), {"moved": 6, "companies": 2})
			self.assertEqual(lists.plan()["rows"], [])

		def at(name):
			return lib.sections()[name]

		self.assertEqual((at(a25).section_name, at(a26).section_name), ("2025", "2026"))
		self.assertEqual(at(a25).parent_section, at(a26).parent_section)
		self.assertEqual(at(at(a25).parent_section).section_name, "الف")
		self.assertEqual(at(a25).local_folder, "_sp test lists/2025/شركة ألف")  # an import finds it
		self.assertEqual(frappe.db.get_value(lib.FILE, file, "section"), a25)
		self.assertEqual(at(c25).parent_section, b25)  # a second one of the company in the year
		self.assertFalse(frappe.db.exists(lib.SECTION, old) or frappe.db.exists(lib.SECTION, new))
		self.assertEqual(at(kept).parent_section, closed)

	def test_a_file_too_large_is_kept_by_its_link_on_the_drive(self):
		link = "https://drive.google.com/file/d/" + frappe.generate_hash(length=20) + "/view"
		size = 212515368  # sp-allow-number: bytes, a file larger than the server takes
		name = lib.add_link(self.panels, "station video.mp4", link, file_size=size)
		doc = frappe.get_doc(lib.FILE, name)
		self.assertEqual((doc.drive_link, doc.file, doc.file_size), (link, None, size))
		self.assertEqual(doc.kind, lib.KINDS[0])  # a file, not a note
		self.assertRaises(frappe.ValidationError, lib.add_link, self.panels, "again.mp4", link)  # there
		self.assertRaises(frappe.ValidationError, lib.add_link, self.panels, "x.mp4", "drive.google.com/x")
		frappe.set_user(self.camelia)  # reads the panels, uploads nothing
		self.assertRaises(frappe.PermissionError, lib.add_link, self.panels, "y.mp4", link + "y")

	def test_a_deep_folder_of_the_device_has_its_whole_path(self):
		deep = "solar/" + "/".join(["a folder with a long name"] * 8)  # sp-allow-number: past 140
		section = {"doctype": lib.SECTION, "section_name": "Deep", "parent_section": self.panels}
		name = frappe.get_doc({**section, "local_folder": deep}).insert(ignore_permissions=True).name
		self.assertEqual(frappe.db.get_value(lib.SECTION, name, "local_folder"), deep)

	def test_an_upload_leaves_no_public_copy(self):
		public = uploaded(b"bank account " + frappe.generate_hash().encode(), "account.txt")
		path = public.get_full_path()
		record = frappe.get_doc(lib.FILE, lib.add(self.accounts, json.dumps([public.file_url]))[0])
		self.assertTrue(record.file.startswith("/private/files/"))
		self.assertFalse(frappe.db.exists("File", {"file_url": public.file_url}))
		self.assertFalse(os.path.exists(path))  # not readable at /files/ any more

	def test_a_name_frappe_renamed_on_disk_keeps_its_title(self):
		taken = uploaded(b"one " + frappe.generate_hash().encode(), "price list.txt")
		again = uploaded(b"two " + frappe.generate_hash().encode(), "price list.txt")
		self.assertNotEqual(again.file_name, taken.file_name)  # Frappe ends it with its content hash
		self.assertEqual(lib._title_of(again.file_url), "price list")
		self.assertEqual(lib._title_of(taken.file_url), "price list")

	def test_the_same_file_twice_is_refused_and_not_left_behind(self):
		content = b"same " + frappe.generate_hash().encode()
		lib.add(self.panels, json.dumps([uploaded(content, "a.txt").file_url]))
		again = uploaded(content, "b.txt")
		self.assertRaises(frappe.ValidationError, lib.add, self.panels, json.dumps([again.file_url]))
		self.assertFalse(frappe.db.exists("File", again.name))

	def test_a_note_without_a_file(self):
		name = lib.add_note(self.panels, "Fronius string sizing", "<p>16 panels a string at most</p>")
		self.assertEqual(frappe.db.get_value(lib.FILE, name, "kind"), lib.NOTE)
		self.assertRaises(frappe.ValidationError, lib.add_note, self.panels, "Empty", "<p> </p>")

	def test_who_sees_and_uploads(self):
		rights = lib.rights(self.camelia)
		self.assertEqual(rights[self.main], (True, False))  # a main section: everyone reads
		self.assertEqual(rights[self.panels], (True, False))
		self.assertEqual(rights[self.accounts], (False, False))  # closed: its roles only
		# the designer uploads where the section it is in lets them
		self.assertEqual(lib.rights(self.designer)[self.panels], (True, True))
		self.assertEqual(lib.rights(self.designer)[self.main], (True, False))
		self.assertEqual(lib.rights(self.accountant)[self.accounts], (True, True))

		frappe.set_user(self.camelia)
		self.assertNotIn(self.accounts, [s["name"] for s in lib.tree()["sections"]])
		self.assertRaises(frappe.PermissionError, lib.files, self.accounts)
		self.assertRaises(frappe.PermissionError, lib.add, self.panels, json.dumps([uploaded(b"x").file_url]))
		frappe.set_user(self.designer)
		name = lib.add(self.panels, json.dumps([uploaded(frappe.generate_hash().encode()).file_url]))[0]
		self.assertTrue(name)

		frappe.set_user("Administrator")
		hidden = lib.add_note(self.accounts, "Bank of the supplier", "<p>account</p>")
		frappe.set_user(self.camelia)
		self.assertNotIn(hidden, frappe.get_list(lib.FILE, pluck="name"))
		self.assertFalse(frappe.has_permission(lib.FILE, "read", hidden))
		frappe.set_user(self.accountant)
		self.assertIn(hidden, frappe.get_list(lib.FILE, pluck="name"))

	def test_a_section_cannot_be_inside_itself(self):
		section = frappe.get_doc(lib.SECTION, self.main)
		section.parent_section = self.panels
		self.assertRaises(frappe.ValidationError, section.save)

	def test_only_the_database_manager_uploads_where_no_role_is_given(self):
		"""Eng. Mohamed, 15-12-2026: he and Eng. Amira upload; the catalogue role no longer does."""
		keeper = make_user("sp.lib.keeper@example.com", ("database_manager",))
		catalog = make_user("sp.lib.catalog@example.com", ("catalog_manager",))
		self.assertTrue(lib.is_manager(keeper))
		self.assertFalse(lib.is_manager(catalog))
		self.assertTrue(lib.can_upload(self.accounts, keeper))
		self.assertFalse(lib.can_upload(self.panels, catalog))
		seed = frappe.get_file_json(frappe.get_app_path("smart_power", *lib.SEED))
		given = []

		def walk(nodes):
			for node in nodes:
				given.extend(role for role, up in node.get("roles", []) if up)
				walk(node.get("children", []))

		walk(seed["sections"])
		# but the suppliers' papers, added and deleted by Aya (Eng. Mohamed, 22-12-2026)
		self.assertEqual(given, ["SP Catalog Manager"])

	def test_the_seed_leaves_the_private_folders_out(self):
		seed = frappe.get_file_json(frappe.get_app_path("smart_power", *lib.SEED))
		folders = []

		def walk(nodes):
			for node in nodes:
				folders.append(node["folder"])
				walk(node.get("children", []))

		walk(seed["sections"])
		for left in seed["left_out"]:
			self.assertFalse([f for f in folders if f.split("/")[0] == left], left)
		self.assertEqual(len(seed["sections"]), 10)  # sp-allow-number: the main sections (22-12-2026)
		self.assertNotIn("لستة اسعار موردين", folders)  # put there by mistake, gone since 21-12-2026
		private = (
			"أرقام حساب موردين",
			"أرقام حسابات سمارت باور",
			"اوراق العاملين سمارت باور",
			"أوراق المكتب والمحل",
		)
		for folder in private:
			self.assertTrue(self.node(seed["sections"], folder)["restricted"], folder)

	def node(self, nodes, folder):
		for node in nodes:
			if node["folder"] == folder:
				return node
			found = self.node(node.get("children", []), folder)
			if found:
				return found

	def test_the_sections_are_arranged_again_and_an_empty_dropped_folder_goes(self):
		tag = frappe.generate_hash(length=6)
		empty = make_section(f"_Dropped {tag}")
		full = make_section(f"_Dropped full {tag}")
		frappe.db.set_value(lib.SECTION, empty.name, "local_folder", f"_dropped {tag}")
		frappe.db.set_value(lib.SECTION, full.name, "local_folder", f"_dropped full {tag}")
		make_section("Inside", full.name)
		kept = lib.arrange_sections((f"_dropped {tag}", f"_dropped full {tag}"))
		self.assertFalse(frappe.db.exists(lib.SECTION, empty.name))
		self.assertEqual(kept, [f"_dropped full {tag}"])
		solar = frappe.db.get_value(lib.SECTION, {"local_folder": "solar"})
		templates = frappe.db.get_value(
			lib.SECTION, {"local_folder": "نماذج"}, ["parent_section", "section_name"]
		)
		self.assertEqual(templates, (solar, "النماذج"))

	def test_the_admin_chooses_who_sees_a_folder_by_name(self):
		folder = make_section("Settings", self.main, roles=[("SP System Designer", 1)]).name
		inside = make_section("ABB", folder).name
		access = {self.designer: "read", self.camelia: "upload"}  # the accountant is left out
		lib.set_folder_access(folder, json.dumps(access))
		doc = frappe.get_doc(lib.SECTION, folder)
		self.assertTrue(doc.restricted)  # one left out: only the chosen see it
		self.assertEqual(doc.roles, [])  # its roles became the people chosen
		self.assertEqual({(r.user, r.can_upload) for r in doc.users}, {(self.designer, 0), (self.camelia, 1)})
		for user, right in ((self.designer, (True, False)), (self.camelia, (True, True))):
			self.assertEqual(lib.rights(user)[folder], right)
			self.assertEqual(lib.rights(user)[inside], right)  # what is inside it goes with it
		self.assertEqual(lib.rights(self.accountant)[folder], (False, False))
		shown = {p["user"]: p["access"] for p in lib.folder_access(folder)["people"]}
		self.assertEqual(shown[self.camelia], "upload")
		# who uploads deletes; who reads does not
		file = frappe.get_doc(lib.FILE, lib.add(inside, urls(b"abb"))[0])
		self.assertTrue(frappe.has_permission(lib.FILE, "delete", file, user=self.camelia))
		self.assertFalse(frappe.has_permission(lib.FILE, "delete", file, user=self.designer))
		frappe.set_user(self.designer)  # anyone but the admin is refused
		self.assertRaises(frappe.PermissionError, lib.folder_access, folder)

	def test_the_staff_are_in_the_admins_order(self):
		folder = make_section("Settings", self.main).name
		for user, name in (
			(self.designer, "_B Two"),
			(self.camelia, "_A Three"),
			(self.accountant, "_C One"),
		):
			frappe.db.set_value("User", user, "full_name", name)
		frappe.db.set_single_value("Smart Power Settings", "staff_order", "_C\n _B \n\n")
		shown = [p["user"] for p in lib.folder_access(folder)["people"]]
		self.assertEqual(shown[:2], [self.accountant, self.designer])
		self.assertIn(self.camelia, shown[2:])  # not in the order: after them

	def test_a_folder_for_the_admin_only_is_closed_to_the_database_manager_too(self):
		amira = make_user("sp.lib.amira@example.com", ("database_manager",))
		notes = make_section("Notes", self.main).name
		inside = make_section("2026", notes).name
		lib.set_folder_access(notes, json.dumps({}), admin_only=1)
		self.assertEqual(lib.rights(amira)[inside], (False, False))
		self.assertEqual(lib.rights("Administrator")[inside], (True, True))
		file = frappe.get_doc(lib.FILE, lib.add(inside, urls(b"note"))[0])
		self.assertFalse(frappe.has_permission(lib.FILE, "read", file, user=amira))

	def test_a_customer_file_is_deleted_by_the_managers_only(self):
		root = make_section("Quotes", self.main)
		root.db_set("local_folder", lib.QUOTES_FOLDER)
		folder = make_section("Customer", root.name).name
		lib.set_folder_access(folder, json.dumps({self.camelia: "upload"}))
		file = frappe.get_doc(lib.FILE, lib.add(folder, urls(b"station"))[0])
		self.assertTrue(frappe.has_permission(lib.FILE, "write", file, user=self.camelia))
		self.assertFalse(frappe.has_permission(lib.FILE, "delete", file, user=self.camelia))
