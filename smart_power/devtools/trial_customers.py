"""Remove the customers entered to try the system, before the real start (Eng. Mohamed, 24-12-2026).

The first 19 cases, their customers, and everything made from them: quotes, stations, contracts,
payments, invoices, stock movements, purchases and ledger entries. Never run by a migrate, never
callable from the desk: a developer runs it on the server, in two steps.

    bench --site <site> execute smart_power.devtools.trial_customers.run
        lists what would be deleted and what stands in the way; deletes nothing
    bench --site <site> execute smart_power.devtools.trial_customers.run
        --kwargs "{'confirm': 'DELETE 412'}"
        with the words the list ended with: backs up the site with its files, then deletes

It stops, deleting nothing, when:
- one of the cases was opened after CUTOFF (another site, or the numbering started again), or one of
  the customers has another case;
- a record left on the site still points to one that would go, or a record that would go belongs to
  another customer, case, station or project too;
- the list changed since it was read (the number in `confirm`).

The supplier orders, receipts and invoices, the winch entries, the vehicle bookings and the custodies
of these stations go too: they were a trial as well (Eng. Mohamed, 24-12-2026). `linked_work: 0`
keeps them, and lists them as what stands in the way. The audit log always stays.
"""

import frappe
from frappe.utils import get_datetime

CASES = tuple(f"CS-2026-{n:05d}" for n in range(1, 20))
CUTOFF = "2026-12-11 00:00:00"
CASE, CUSTOMER, STATION, PROJECT = "SP Case", "Customer", "SP Station", "Project"

# deleted when they point to a record that goes
DELETED = {
	CASE,
	CUSTOMER,
	STATION,
	PROJECT,
	"Lead",
	"Contact",
	"Address",
	"Quotation",
	"SP Quote Send Log",
	"SP Call Log",
	"SP Site Survey",
	"SP Chassis Calc",
	"SP Library Section",
	"SP Library File",
	"SP Customer Payment",
	"Sales Order",
	"Sales Invoice",
	"Payment Entry",
	"Journal Entry",
	"SP Commissioning",
	"SP Warranty",
	"SP Change Order",
	"SP Service Ticket",
	"Task",
	"Warehouse",
	"Material Request",
	"Stock Entry",
	"Delivery Note",
	"Serial No",
}
LINKED_WORK = {
	"Purchase Order",
	"Purchase Receipt",
	"Purchase Invoice",
	"SP Vehicle Booking",
	"SP Field Entry",
	"SP Field Review",
	"SP Reopen Request",
	"SP Custody",
	"SP Custody Settlement",
}
# what a record that goes made: it goes with it, though it points to nothing of the customer's
MADE = {"Journal Entry", "Payment Entry", "Stock Entry"}
# a record that goes may name only these when they go too
OWNERS = (CASE, CUSTOMER, STATION, PROJECT)
# the notes and tasks on a record: {doctype: (type field, name field)}
NOTES = {
	"Comment": ("reference_doctype", "reference_name"),
	"Communication": ("reference_doctype", "reference_name"),
	"Version": ("ref_doctype", "docname"),
	"ToDo": ("reference_type", "reference_name"),
	"Tag Link": ("document_type", "document_name"),
	"DocShare": ("share_doctype", "share_name"),
	"View Log": ("reference_doctype", "reference_name"),
	"Workflow Action": ("reference_doctype", "reference_name"),
	"Notification Log": ("document_type", "document_name"),
	"SP Task": ("reference_doctype", "reference_name"),
	"SP Review Item": ("reference_doctype", "reference_name"),
	"SP Rule Hit": ("reference_doctype", "reference_name"),
	"SP Rule Override Log": ("reference_doctype", "reference_name"),
	"SP Edit Reason Log": ("reference_doctype", "reference_name"),
	"SP Serial Photo": ("reference_doctype", "reference_name"),
}
# the entries a voucher made: {doctype: (type field, name field)}
LEDGERS = {
	"GL Entry": ("voucher_type", "voucher_no"),
	"Payment Ledger Entry": ("voucher_type", "voucher_no"),
	"Advance Payment Ledger Entry": ("voucher_type", "voucher_no"),
	"Stock Ledger Entry": ("voucher_type", "voucher_no"),
	"Stock Reservation Entry": ("voucher_type", "voucher_no"),
	"Serial and Batch Bundle": ("voucher_type", "voucher_no"),
	"Repost Item Valuation": ("voucher_type", "voucher_no"),
}
STAYS = {"SP Audit Log", "Activity Log", "Access Log", "Deleted Document", "Error Log", "File"}
BIN, SLE, WAREHOUSE = "Bin", "Stock Ledger Entry", "Warehouse"


def run(confirm: str | None = None, linked_work: int = 1) -> dict:
	"""List the trial customers' records, or delete them when `confirm` is the list's last words."""
	found, problems = collect(linked_work=bool(linked_work))
	total = sum(len(names) for names in found.values())
	words = f"DELETE {total}"
	for doctype, names in sorted(found.items()):
		print(f"{doctype}: {len(names)}")
		if doctype not in NOTES:
			print("    " + ", ".join(sorted(names)))
	for problem in sorted(problems):
		print("STOPS IT: " + problem)
	result = {"found": found, "problems": sorted(problems), "confirm": words, "deleted": False}
	if not total:
		print("Nothing to delete.")
	elif problems:
		print("Nothing is deleted until these are settled.")
		if confirm:
			raise frappe.ValidationError("Nothing was deleted: " + "; ".join(sorted(problems)))
	elif not confirm:
		print(f"Nothing was deleted. To delete, pass confirm: '{words}'")
	elif confirm != words:
		raise frappe.ValidationError(f"Nothing was deleted: the list is now {words}. Read it again.")
	else:
		backup()
		delete(found)
		result["deleted"] = True
		print(f"Deleted {total} records.")
	return result


def backup() -> None:
	from frappe.utils.backups import new_backup

	made = new_backup(ignore_files=False, force=True)
	print(f"Backup: {made.backup_path_db}")


# --- what goes ------------------------------------------------------------------------------------


def collect(linked_work: bool = False) -> tuple[dict[str, set], set[str]]:
	"""({doctype: names that go}, what stands in the way)."""
	allowed = DELETED | (LINKED_WORK if linked_work else set())
	found: dict[str, set] = {}
	problems: set[str] = set()
	cases = frappe.get_all(CASE, {"name": ("in", CASES)}, ["name", "customer", "creation"])
	for case in cases:
		if get_datetime(case.creation) >= get_datetime(CUTOFF):
			problems.add(f"{CASE} {case.name} was opened on {case.creation}: not one of the trial cases")
	if problems or not cases:
		return found, problems

	waiting = [(CASE, c.name) for c in cases] + [(CUSTOMER, c.customer) for c in cases if c.customer]
	while waiting:
		new: dict[str, set] = {}
		for doctype, name in waiting:
			if name not in found.get(doctype, set()):
				new.setdefault(doctype, set()).add(name)
		waiting = []
		for doctype, names in new.items():
			found.setdefault(doctype, set()).update(names)
		for doctype, names in new.items():
			for owner, name in pointing_to(doctype, names):
				if owner == CASE and name not in CASES:
					# a real request of the same customer, opened since
					problems.add(f"{CASE} {name} is not a trial case, and its {doctype} would go")
				elif owner in allowed:
					waiting.append((owner, name))
				elif owner not in NOTES and owner not in LEDGERS and owner not in STAYS and owner != BIN:
					problems.add(f"{owner} {name} points to a {doctype} that would go")
			waiting += made_by(doctype, names)
	problems |= shared(found)
	add_notes(found)
	return found, problems


def pointing_to(doctype: str, names: set) -> list[tuple[str, str]]:
	"""The records (a child row's parent) with a link to one of these."""
	from frappe.model.dynamic_links import get_dynamic_links
	from frappe.model.rename_doc import get_link_fields

	fields = [(f.parent, f.fieldname, None) for f in get_link_fields(doctype)]
	fields += [(f.parent, f.fieldname, f.options) for f in get_dynamic_links()]
	out = set()
	for table, fieldname, type_field in set(fields):
		meta = frappe.get_meta(table)
		if meta.issingle:
			if frappe.db.get_single_value(table, fieldname) in names and (
				not type_field or frappe.db.get_single_value(table, type_field) == doctype
			):
				out.add((table, table))
			continue
		if not frappe.db.table_exists(table) or not frappe.db.has_column(table, fieldname):
			continue
		filters = {fieldname: ("in", list(names))}
		if type_field:
			filters[type_field] = doctype
		columns = ["parenttype", "parent"] if meta.istable else ["name"]
		for row in frappe.get_all(table, filters, columns):
			out.add((row.parenttype, row.parent) if meta.istable else (table, row.name))
	return sorted((o, n) for o, n in out if o and n)


def links_of(doctype: str, names: set, targets) -> list[tuple[str, str, str]]:
	"""(record, target doctype, its name) for the links to `targets` on these and their rows."""
	out = []
	meta = frappe.get_meta(doctype)
	for table in [doctype, *[f.options for f in meta.get_table_fields()]]:
		for field in frappe.get_meta(table).get("fields", {"fieldtype": "Link"}):
			if field.options not in targets or not frappe.db.has_column(table, field.fieldname):
				continue
			key = "name" if table == doctype else "parent"
			filters = {key: ("in", list(names)), field.fieldname: ("is", "set")}
			if table != doctype:
				filters["parenttype"] = doctype
			for row in frappe.get_all(table, filters, [f"{key} as record", f"{field.fieldname} as target"]):
				out.append((row.record, field.options, row.target))
	return out


def made_by(doctype: str, names: set) -> list[tuple[str, str]]:
	return [(target, name) for _record, target, name in links_of(doctype, names, MADE)]


def shared(found: dict) -> set[str]:
	"""The records that go but are another customer's, case's, station's or project's too, and a
	serial number the trial purchases did not bring in."""
	out = set()
	for doctype, names in found.items():
		for record, owner, name in links_of(doctype, names, OWNERS):
			if name not in found.get(owner, set()):
				out.add(f"{doctype} {record} is for {owner} {name} too")
	people = {d: found[d] for d in ("Contact", "Address") if d in found}
	for doctype, names in people.items():
		rows = frappe.get_all(
			"Dynamic Link",
			{"parenttype": doctype, "parent": ("in", list(names))},
			["parent", "link_doctype", "link_name"],
		)
		for r in rows:
			if r.link_name not in found.get(r.link_doctype, set()):
				out.add(f"{doctype} {r.parent} is for {r.link_doctype} {r.link_name} too")
	for r in frappe.get_all(
		"Serial No",
		{"name": ("in", list(found.get("Serial No", set())) or [""])},
		["name", "reference_doctype", "reference_name"],
	):
		if r.reference_name not in found.get(r.reference_doctype, set()):
			out.add(f"Serial No {r.name} came from {r.reference_doctype} {r.reference_name}, which stays")
	return out


def add_notes(found: dict) -> None:
	"""The comments, tasks and flags on these records, and on those tasks and flags."""
	waiting = {d: set(names) for d, names in found.items()}
	while waiting:
		new: dict[str, set] = {}
		for doctype, names in waiting.items():
			for note, (type_field, name_field) in NOTES.items():
				filters = {type_field: doctype, name_field: ("in", list(names))}
				rows = set(frappe.get_all(note, filters, pluck="name")) - found.get(note, set())
				if rows:
					new.setdefault(note, set()).update(rows)
		for note, names in new.items():
			found.setdefault(note, set()).update(names)
		waiting = new


# --- deleting -------------------------------------------------------------------------------------


def delete(found: dict) -> None:
	"""The rows themselves go, not a cancel and a delete of each: a sent quote and a confirmed
	payment refuse to be cancelled, rightly, and a cancel leaves its reversed entries behind."""
	from frappe.utils.nestedset import rebuild_tree

	files = [
		name
		for doctype, names in found.items()
		for name in frappe.get_all(
			"File", {"attached_to_doctype": doctype, "attached_to_name": ("in", list(names))}, pluck="name"
		)
	]
	moved = set()
	for doctype, names in found.items():
		where = {"voucher_type": doctype, "voucher_no": ("in", list(names))}
		moved |= {(r.item_code, r.warehouse) for r in frappe.get_all(SLE, where, ["item_code", "warehouse"])}
		for table in ("Sales Order", "Purchase Order", "Material Request"):
			if doctype == table:  # what was reserved, ordered or asked for there
				rows = frappe.get_all(
					f"{table} Item", {"parent": ("in", list(names))}, ["item_code", "warehouse"]
				)
				moved |= {(r.item_code, r.warehouse) for r in rows if r.item_code and r.warehouse}
	for doctype, names in found.items():
		for ledger, (type_field, name_field) in LEDGERS.items():
			if frappe.db.table_exists(ledger):
				entries = frappe.get_all(
					ledger, {type_field: doctype, name_field: ("in", list(names))}, pluck="name"
				)
				_delete_rows(ledger, set(entries))
	gone = found.get(WAREHOUSE, set())
	if gone:
		frappe.db.delete(BIN, {"warehouse": ("in", list(gone))})
	for doctype, names in found.items():
		_delete_rows(doctype, names)
	for name in files:
		frappe.delete_doc("File", name, ignore_permissions=True, force=True)
	for doctype in found:
		if frappe.get_meta(doctype).is_tree:
			rebuild_tree(doctype)
	restock({pair for pair in moved if pair[1] not in gone})
	frappe.clear_cache()


def _delete_rows(doctype: str, names: set) -> None:
	if not names:
		return
	for field in frappe.get_meta(doctype).get_table_fields():
		if frappe.db.table_exists(field.options):
			frappe.db.delete(field.options, {"parenttype": doctype, "parent": ("in", list(names))})
	frappe.db.delete(doctype, {"name": ("in", list(names))})


def restock(pairs: set) -> None:
	"""The stores that stay, counted again without the deleted movements."""
	from erpnext.stock.stock_balance import repost_stock

	for item_code, warehouse in sorted(pairs):
		if frappe.db.exists(SLE, {"item_code": item_code, "warehouse": warehouse, "is_cancelled": 0}):
			repost_stock(item_code, warehouse, allow_zero_rate=True, allow_negative_stock=True)
		else:
			repost_stock(item_code, warehouse, only_bin=True)
