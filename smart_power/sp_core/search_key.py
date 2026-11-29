"""One spelling for search (SP-41): Arabic written several ways matches the same text.

"احمد" finds "أحمد": the forms of alef, the taa marbuta, the alef maqsura and the hamza seats
become one letter, tatweel and diacritics go, letters are lower-cased and spaces made single.
Customer and Item keep the result in `sp_search_key`, computed on save, so a search can use it.
"""

import re

import frappe

# one letter for each set of written forms (the letters are meant)
LETTERS = str.maketrans(
	{
		"أ": "ا",  # noqa: RUF001
		"إ": "ا",  # noqa: RUF001
		"آ": "ا",  # noqa: RUF001
		"ٱ": "ا",  # noqa: RUF001
		"ة": "ه",  # noqa: RUF001
		"ى": "ي",
		"ؤ": "و",
		"ئ": "ي",
		"ـ": "",  # tatweel
	}
)
DIACRITICS = re.compile("[ً-ْٰ]")  # harakat, tanween, shadda, sukun, dagger alef


def normalize(text: str | None) -> str:
	"""The searchable form of a text."""
	text = DIACRITICS.sub("", (text or "").translate(LETTERS))
	return re.sub(r"\s+", " ", text).strip().casefold()


def key_of(*parts) -> str:
	"""A record's search key: its searchable texts, normalised, in one line."""
	return " | ".join(normalize(str(p)) for p in parts if p)


def set_customer_key(doc, method=None) -> None:
	"""Customer validate: its name, mobiles and code in one searchable line."""
	doc.sp_search_key = key_of(doc.customer_name, doc.get("sp_mobile"), doc.get("sp_mobile_2"), doc.name)


def set_item_key(doc, method=None) -> None:
	"""Item validate: its code, name and Arabic name in one searchable line."""
	doc.sp_search_key = key_of(doc.item_code, doc.item_name, doc.get("sp_name_ar"), doc.get("sp_model"))


def set_supplier_key(doc, method=None) -> None:
	"""Supplier validate: its name and other spellings in one searchable line (BUG-44)."""
	doc.sp_search_key = key_of(doc.name, doc.supplier_name, *(doc.get("sp_aliases") or "").split(","))


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def supplier_query(
	doctype: str, txt: str, searchfield: str, start: int, page_len: int, filters: dict | list | None
) -> list[tuple]:
	"""The supplier link search (BUG-44): «اعمار» finds «إعمار», and an other spelling finds the
	supplier. The typed text is matched in one spelling against the supplier's search key."""
	conditions = filters if isinstance(filters, dict | list) else {}
	if isinstance(conditions, dict):
		conditions = {**conditions, "disabled": 0}
	else:
		conditions = [*conditions, ["Supplier", "disabled", "=", 0]]
	rows = frappe.get_list(
		"Supplier",
		filters=conditions,
		or_filters=[
			["name", "like", f"%{txt}%"],
			["supplier_name", "like", f"%{txt}%"],
			["sp_search_key", "like", f"%{normalize(txt)}%"],
		],
		fields=["name", "supplier_name", "supplier_group"],
		order_by="supplier_name asc",
		limit_start=start,
		limit_page_length=page_len,
	)
	return [(r.name, r.supplier_name if r.supplier_name != r.name else r.supplier_group) for r in rows]


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def party_query(
	doctype: str, txt: str, searchfield: str, start: int, page_len: int, filters: dict | str | None = None
) -> list:
	"""ERPNext's supplier and customer search on purchase and sales forms (BUG-45), plus the
	records whose search key holds the typed text in one spelling: «اعمار» finds «إعمار», and a
	supplier's other spelling finds it. ERPNext's matches and order come first."""
	from erpnext.controllers.queries import get_fields
	from erpnext.controllers.queries import party_query as erpnext_party_query
	from erpnext.stock.doctype.company_restriction.company_restriction import get_restriction_criterion
	from frappe.query_builder import DocType

	parsed = frappe.parse_json(filters) if filters else {}
	rows = list(erpnext_party_query(doctype, txt, searchfield, start, page_len, dict(parsed)))
	key = normalize(txt)
	if not key or start or len(rows) >= page_len or not frappe.get_meta(doctype).has_field("sp_search_key"):
		return rows
	company = parsed.pop("company", None)
	name_field = {"Customer": "customer_name", "Supplier": "supplier_name"}[doctype]
	party = DocType(doctype)
	query = (
		frappe.qb.get_query(
			doctype,
			fields=get_fields(doctype, ["name", name_field]),
			filters=parsed,
			ignore_permissions=False,
		)
		.where(party.docstatus < 2)  # sp-allow-number: not cancelled
		.where(party.sp_search_key.like(f"%{key}%"))
		.limit(page_len)
	)
	if company:
		query = query.where(get_restriction_criterion(doctype, [company]))
	found = {row[0] for row in rows}
	extra = [row for row in query.run() if row[0] not in found]
	return rows + extra[: page_len - len(rows)]
