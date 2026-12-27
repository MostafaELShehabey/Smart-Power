"""«تحديث من الدرايف» (Eng. Mohamed, 26-12-2026): the price list on the system follows the Drive sheet
«لستة اسعار سمارت باور.xlsx», which stays the place he changes the prices in.

1. compare_sheet reads the whole sheet at once and returns only what differs, writing nothing:
   - prices: another price on the sheet, or one the system has not;
   - newer_here: another price, but the system's is dated after the sheet's: left out unless ticked;
   - dates: the same price with a newer date;
   - items: what the sheet has and the system has not, with a code, group, unit and brand proposed
     from the items beside it in the sheet;
   - names: an item whose name was edited in the sheet (same numbers, nearly the same words);
   - tables: a table whose discounts on the list price changed;
   - gone: on the system and no longer in the sheet: shown only, nothing is ever deleted;
   - problems: a cost price whose supplier is not on the system.
2. apply_changes saves what was ticked, a part at a time so the screen shows how far it went. Each
   line saves or shows its own error.

A row is known by its name in its tab: price list rows keep the sheet's name of their item. An item
the sheet repeats (a row per offer) counts once for each supplier, with its newest price. The file
itself is not kept: it has the cost prices.
"""

import difflib
import re
from collections import Counter

import frappe
from frappe import _
from frappe.utils import cstr, flt, getdate, today

from smart_power.permissions import can_see_cost
from smart_power.sp_quotes.outside_sheet import UnreadableSheet, item_key
from smart_power.sp_stock import price_list_api, prices
from smart_power.sp_stock.item_codes import _index, key, model_part
from smart_power.sp_stock.price_book import ITEM_FIELDS, NAME_LENGTH, ROW, TAB, TABLE, next_order, print_title
from smart_power.sp_stock.price_sheet import BTB, BTC, LIST, P1, read_book

PRICE_OF = {LIST: prices.LIST, P1: prices.COST, BTB: prices.BTB, BTC: prices.BTC}
RULES = {LIST: "rule_list", P1: "rule_p1", BTB: "rule_btb", BTC: "rule_btc"}
MAX_BYTES = 15 * 1024 * 1024  # sp-allow-number: the largest sheet read, 15 MB
SAME_NAME = 0.8  # sp-allow-number: how alike two names with the same numbers are to be one item's
MONEY, SHARE = 2, 4  # sp-allow-number: decimals of a price, and of a discount
CODE_LENGTH = 60  # sp-allow-number: the longest proposed code
SHORT_NAME = 4  # sp-allow-number: a brand shorter than this is looked for as a word of its own
UNITS = (("متر", "Meter"), ("وات", "Watt"), ("عدد", "Nos"), ("قطع", "Nos"))
NAMED_BRAND = re.compile(r"ماركة\s+([A-Za-z][A-Za-z\-]+)")
FIRST_WORD = re.compile(r"([A-Z]{5,})\b")
NOT_BRANDS = ("BATTERY", "CABLE", "HYBRID", "INVERTER", "LITHIUM", "MOTOR", "PANEL", "SOLAR", "SUBMERSIBLE")
ARABIC = re.compile("[\u0621-\u064a]{2,}")
WATT = re.compile(r"(\d{3,4})\s*وات")
HP = re.compile(r"(\d+(?:\.\d+)?)\s*(?:حصان|HP)", re.IGNORECASE)


def _check() -> None:
	frappe.has_permission("Item Price", "write", throw=True)
	if not can_see_cost():
		frappe.throw(_("The Drive price list has the cost prices."), frappe.PermissionError)


# --- the comparison --------------------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
def compare_sheet() -> dict:
	"""What the uploaded sheet (the request's `file`) has that the system has not. Writes nothing."""
	_check()
	sent = frappe.request.files.get("file") if frappe.request else None
	if not sent:
		frappe.throw(_("Choose the price list's Excel file."))
	content = sent.stream.read(MAX_BYTES + 1)
	if len(content) > MAX_BYTES:
		frappe.throw(_("The file is too large to be the price list."))
	return compare_content(content)


def compare_content(content: bytes) -> dict:
	try:
		book = read_book(content)
	except UnreadableSheet:
		frappe.throw(_("This file could not be read. Choose the price list saved as .xlsx."))
	if not book:
		frappe.throw(_("No price tables were found in this file: is it the Smart Power price list?"))
	return compare(book, system_state())


def system_state() -> dict:
	"""The price list as the system has it, in a few queries."""
	items = frappe.get_all(
		"Item",
		filters={"has_variants": 0},
		fields=[*ITEM_FIELDS, "sp_watt", "sp_hp"],
		limit_page_length=0,
	)
	rows = frappe.get_all(
		ROW,
		filters={"parenttype": TABLE},
		fields=["parent", "item_code", "supplier", "description", "idx"],
		order_by="parent asc, idx asc",
		limit_page_length=0,
	)
	fields = ["name", "tab", "title", "supplier", *RULES.values()]
	return {
		"tabs": frappe.get_all(TAB, pluck="name"),
		"tables": {t.name: t for t in frappe.get_all(TABLE, fields=fields, limit_page_length=0)},
		"rows": rows,
		"items": {i.name: i for i in items},
		"prices": price_list_api._price_rows([i.name for i in items], getdate(today())),
		"suppliers": supplier_index(),
		"brands": _index("Brand"),
		"brand_codes": dict(frappe.get_all("Brand", fields=["name", "sp_code"], as_list=True)),
		"prefixes": dict(frappe.get_all("Item Group", fields=["name", "sp_code_prefix"], as_list=True)),
	}


def supplier_index() -> dict:
	index = _index("Supplier")
	for name, shown in frappe.get_all("Supplier", fields=["name", "supplier_name"], as_list=True):
		index.setdefault(key(shown), name)
	return index


def supplier_of(text: str, index: dict) -> str | None:
	"""«El Marwa - خصم 10%» → the supplier El Marwa; None when it is not on the system."""
	for part in (text, re.split(r"\s+-\s+|-(?=\S)|\s+خصم", text)[0]):
		if part.strip() and key(part) in index:
			return index[key(part)]
	return None


def compare(book: list[dict], state: dict) -> dict:
	return _Comparison(state).run(book)


class _Comparison:
	def __init__(self, state: dict):
		self.state = state
		self.offers: dict = {}  # (item, price key, supplier) → the newest offer in the sheet
		self.new: dict = {}  # (tab, name) → an item to make
		self.problems: dict = {}
		self.names: list = []
		self.rules: list = []
		self.seen: set = set()  # (tab, item) the sheet has
		self.codes = set(state["items"])  # and the codes proposed on the way
		self.by_name: dict = {}  # tab → name → its rows on the system
		self.by_item: dict = {}  # name → the item of that name, wherever it is
		self.twins: dict = {}  # a name without its numbers → an item written so: the same, another size
		for code, item in state["items"].items():
			for name in (item.item_name, item.sp_name_ar):
				self.by_item.setdefault(item_key(name), code)
				self.twins.setdefault(_words_only(name), item)
		self.brand_words = _brand_words(state["items"].values())
		self.have: set = set()  # (table, item, supplier) of the system's rows
		self.placed: list = []  # (table, item) with one row only
		for row in state["rows"]:
			self.have.add((row.parent, row.item_code, row.supplier))
			self.placed.append((row.parent, row.item_code))
			table, item = state["tables"].get(row.parent), state["items"].get(row.item_code)
			if table and item:
				name = item_key(row.description or item.sp_name_ar or item.item_name)
				self.by_name.setdefault(table.tab, {}).setdefault(name, []).append(row)
				self.by_item.setdefault(name, row.item_code)
				self.twins.setdefault(_words_only(name), item)
		self.placed = {at for at, times in Counter(self.placed).items() if times == 1}

	def run(self, book: list[dict]) -> dict:
		for tab in book:
			self._read_tab(tab["tab"], tab["tables"])
		out = {"prices": [], "newer_here": [], "dates": []}
		for (code, price, supplier), offer in self.offers.items():
			kind, line = self._judge(code, price, supplier, offer)
			if kind:
				out[kind].append(line)
		return {
			**out,
			"items": list(self.new.values()),
			"names": self.names,
			"tables": self.rules,
			"gone": self._gone({t["tab"] for t in book}),
			"problems": list(self.problems.values()),
			"read": sum(len(t["rows"]) for tab in book for t in tab["tables"]),
		}

	# --- the sheet's rows

	def _read_tab(self, tab: str, tables: list[dict]) -> None:
		self.tab = tab
		self.sellers: dict = {}  # name → the suppliers the tab names for it
		for row in (r for t in tables for r in t["rows"]):
			self.sellers.setdefault(item_key(row["name"]), set()).add(row["supplier"])
		known = self.by_name.get(tab, {})
		renamed = self._renamed(tab, known, tables)
		last = None  # the known row above: a new item goes under it, and is of its kind
		for table in tables:
			keys = [item_key(r["name"]) for r in table["rows"]]
			found = [known.get(name) or renamed.get(name) or [] for name in keys]
			here = self._table_of(table["rows"], found)
			hits = [self._row_of(row, rows, here) for row, rows in zip(table["rows"], found, strict=True)]
			if here:
				self._read_rule(here, table)
			after = next((h for h in hits if h), None) or last
			for row, hit in zip(table["rows"], hits, strict=True):
				if hit:
					after = last = hit
					self.seen.add((tab, hit.item_code))
					main = self.state["tables"][hit.parent].supplier
					self._read_offers(hit.item_code, row, main)
					supplier = self._suppliers(hit.item_code, row, main)
					# another supplier's offer of an item that is here: a row of its own
					if (
						supplier
						and supplier != main
						and (hit.parent, hit.item_code, supplier) not in self.have
					):
						self._read_new(tab, table, row, hit.parent, hit, exists=hit.item_code)
					continue
				self._read_new(tab, table, row, here and after.parent, after)

	def _sold_by(self, hit, row: dict) -> bool:
		"""Whether a row on the system is of the supplier the sheet's row names."""
		supplier = supplier_of(row["supplier"], self.state["suppliers"]) if row["supplier"] else None
		return bool(supplier) and supplier == (hit.supplier or self.state["tables"][hit.parent].supplier)

	def _table_of(self, rows: list[dict], found: list[list]) -> str | None:
		"""The system's table of a sheet's: the one with most of its items, and of two with the same
		items (one list from two suppliers) the one of its supplier."""
		votes: Counter = Counter()
		for row, hits in zip(rows, found, strict=True):
			for parent in {h.parent for h in hits}:
				votes[parent] += 1
			for parent in {h.parent for h in hits if self._sold_by(h, row)}:
				votes[parent] += 1
		return votes.most_common(1)[0][0] if votes else None

	def _row_of(self, row: dict, hits: list, here: str | None):
		"""The system's row of a sheet's: in the same table, and of the same supplier, first."""
		return max(hits, key=lambda h: (h.parent == here, self._sold_by(h, row)), default=None)

	def _renamed(self, tab: str, known: dict, tables: list[dict]) -> dict:
		"""Names of the sheet the system has under nearly the same words and the same numbers."""
		in_sheet = {item_key(r["name"]): r["name"] for t in tables for r in t["rows"]}
		left = {name: rows for name, rows in known.items() if name not in in_sheet}
		out = {}
		for name, written in in_sheet.items():
			if name in known or not left:
				continue
			numbers = re.findall(r"\d+", name)
			alike = [n for n in left if re.findall(r"\d+", n) == numbers]
			best = difflib.get_close_matches(name, alike, n=1, cutoff=SAME_NAME)
			if best:
				rows = out[name] = left.pop(best[0])
				row = rows[0]
				old = row.description or self.state["items"][row.item_code].sp_name_ar
				self.names.append({"item_code": row.item_code, "tab": tab, "old": old, "new": written})
		return out

	def _read_rule(self, name: str, table: dict) -> None:
		"""The sheet's discounts of a table, where they are not the system's."""
		now, new = self.state["tables"][name], {}
		for price, field in RULES.items():
			if price in table["rule"] and flt(now.get(field), SHARE) != flt(table["rule"][price], SHARE):
				new[field] = flt(table["rule"][price], SHARE)
		if new and not any(r["table"] == name for r in self.rules):
			dates = [r["date"] for r in table["rows"] if r["date"]]
			line = {"table": name, "title": now.title, "tab": now.tab, "rules": new}
			line.update(old={f: flt(now.get(f), SHARE) for f in new}, date=max(dates, default=None))
			self.rules.append(line)

	def _suppliers(self, code: str | None, row: dict, table_supplier: str | None) -> str | None:
		"""Whose cost price a row has: the supplier it names, else its table's, else the item's, else
		the one whose price the system has."""
		if row["supplier"]:
			return supplier_of(row["supplier"], self.state["suppliers"])
		item = self.state["items"].get(code)
		if table_supplier or (item and item.sp_main_supplier):
			return table_supplier or item.sp_main_supplier
		known = self.state["prices"]
		found = known.get((code, prices.COST)) or known.get((code, prices.LIST)) or []
		return found[0].supplier if found else None

	def _offers_of(self, code: str | None, row: dict, table_supplier: str | None) -> list[dict]:
		supplier = self._suppliers(code, row, table_supplier)
		out = []
		for sheet_key, rate in row["prices"].items():
			price = PRICE_OF[sheet_key]
			buying = price in prices.COST_SIDE
			if buying and not supplier:
				self._no_supplier(row)
				continue
			offer = {"key": price, "supplier": supplier if buying else None}
			out.append({**offer, "rate": flt(rate, MONEY), "date": row["date"], "name": row["name"]})
		return out

	def _no_supplier(self, row: dict) -> None:
		"""One line for each supplier the system does not know, with how many items it stops."""
		at = (self.tab, row["supplier"])
		line = self.problems.setdefault(at, {"tab": self.tab, "supplier": row["supplier"], "names": []})
		if row["name"] not in line["names"]:
			line["names"].append(row["name"])

	def _read_offers(self, code: str, row: dict, table_supplier: str | None) -> None:
		for offer in self._offers_of(code, row, table_supplier):
			_keep_newest(self.offers, (code, offer["key"], offer["supplier"]), offer)

	def _judge(self, code: str, price: str, supplier: str | None, offer: dict) -> tuple:
		"""Whether an offer changes the system's price: (which list, its line)."""
		rows = self.state["prices"].get((code, price)) or []
		now = next((r for r in rows if not supplier or r.supplier == supplier), None)
		line = {
			"item_code": code,
			"name": offer["name"],
			"key": price,
			"supplier": supplier,
			"new": offer["rate"],
			"date": offer["date"],
			"old": now.price_list_rate if now else None,
			"old_date": str(now.date) if now else None,
		}
		if not now:
			return "prices", line
		newer_here = offer["date"] and getdate(now.date) > getdate(offer["date"])
		if flt(now.price_list_rate, MONEY) != offer["rate"]:
			return ("newer_here" if newer_here else "prices"), line
		if offer["date"] and getdate(now.date) < getdate(offer["date"]):
			return "dates", line
		return None, None

	def _gone(self, tabs: set) -> list[dict]:
		out = {}
		for row in self.state["rows"]:
			table, item = self.state["tables"].get(row.parent), self.state["items"].get(row.item_code)
			if table and item and table.tab in tabs and (table.tab, row.item_code) not in self.seen:
				name = row.description or item.sp_name_ar or item.item_name
				out[(table.tab, row.item_code)] = {"item_code": row.item_code, "name": name, "tab": table.tab}
		return list(out.values())

	# --- what the system has not

	def _read_new(
		self, tab: str, table: dict, row: dict, here: str | None, beside, exists: str | None = None
	) -> None:
		"""A row the system has not in this place: a new item, or one it has elsewhere."""
		name = item_key(row["name"])
		main = self.state["tables"][here].supplier if here else None
		entry = self.new.get((tab, name))
		proposal = None
		exists = exists or self.by_item.get(name)
		if not entry and not exists:
			beside_item = self.state["items"].get(beside.item_code) if beside else None
			proposal = self._proposal(row, self.twins.get(_words_only(name)) or beside_item)
			# group, brand and model make the code: an item that has it is this one, written otherwise
			exists = proposal.pop("same_as")
		elif entry and entry["exists"]:
			exists = entry["item_code"]
		supplier = self._suppliers(exists, row, main)
		if exists:  # its prices are compared like any other's
			self.seen.add((tab, exists))
			self._read_offers(exists, row, main)
			own = supplier if supplier != main else None
			if (here, exists, own) in self.have:
				return
		if not entry:
			entry = self.new[(tab, name)] = {
				"tab": tab,
				"table": here,
				"title": self.state["tables"][here].title if here else print_title(table["title"]),
				"spec_columns": None if here else table["spec_columns"],
				"after": beside.item_code if beside and here else None,
				"name": row["name"],
				"exists": bool(exists),
				# the one supplier of an item that is here is another now: its row takes the new one
				"moved": bool(exists and (here, exists) in self.placed and len(self.sellers[name]) == 1),
				"rows": {},
				"offers": {},
				**(self._existing(exists) if exists else proposal),
			}
		entry["rows"][supplier or ""] = {"supplier": supplier, "note": row["note"], "specs": row["specs"]}
		for offer in self._offers_of(exists, row, main):
			_keep_newest(entry["offers"], f"{offer['key']}|{offer['supplier'] or ''}", offer)

	def _existing(self, code: str) -> dict:
		item = self.state["items"][code]
		return {"item_code": code, "group": item.item_group, "uom": item.stock_uom, "brand": item.brand}

	def _proposal(self, row: dict, like) -> dict:
		"""An item's code, group, unit and brand: from its name, and from the item beside it."""
		brand, spelling = self._brand(row["name"])
		if not brand:
			said = {self.brand_words.get(w) for w in ARABIC.findall(item_key(row["name"]))} - {None}
			brand = said.pop() if len(said) == 1 else None
		watt, hp = WATT.search(row["name"]), HP.search(row["name"])
		watt = flt(watt[1]) if watt and like and like.sp_watt else 0
		hp = flt(hp[1]) if hp and like and like.sp_hp else 0
		model = row["model"] or (f"{watt:g}" if watt else _latin(row["name"], spelling))
		group = like.item_group if like else None
		unit = next((uom for word, uom in UNITS if word in row["unit"]), None)
		base = self._base_code(group, brand, model)
		same = base if brand and base in self.state["items"] else None
		return {
			"same_as": same,
			"item_code": base if same else self._free_code(base),
			"group": group,
			"uom": unit or (like.stock_uom if like else "Nos"),
			"category": like.sp_price_age_category if like else None,
			"brand": brand,
			"model": model[:NAME_LENGTH],
			"watt": watt,
			"hp": hp,
		}

	def _brand(self, name: str) -> tuple[str | None, str]:
		"""(the brand, how the name writes it): one of the system's by any of its spellings, else the
		word after «ماركة», else a Latin word the name starts with."""
		words, joined = [key(w) for w in re.split(r"[\s\-_/(),]+", name)], key(name)
		found = [
			s for s in self.state["brands"] if s and (s in words if len(s) < SHORT_NAME else s in joined)
		]
		if found:
			spelling = max(found, key=len)
			return self.state["brands"][spelling], spelling
		named = NAMED_BRAND.search(name) or FIRST_WORD.match(name)
		if named and named[1].upper() not in NOT_BRANDS:
			return named[1], key(named[1])
		return None, ""

	def _base_code(self, group: str | None, brand: str | None, model: str) -> str:
		prefix = self.state["prefixes"].get(group) or "ITM"
		maker = self.state["brand_codes"].get(brand) or model_part(brand or "")
		parts = [p for p in (prefix.strip().upper(), maker.strip().upper(), model_part(model)) if p]
		return "-".join(parts)[:CODE_LENGTH].strip("-.")

	def _free_code(self, base: str) -> str:
		code, n = base, 1
		while code in self.codes:
			n += 1
			code = f"{base}-{n}"
		self.codes.add(code)
		return code


def _brand_words(items) -> dict:
	"""{Arabic word: brand} for the words only one brand's items are written with: «تونج» → TONGWEI."""
	found: dict = {}
	for item in items:
		for word in set(ARABIC.findall(item_key(f"{item.sp_name_ar} {item.item_name}"))):
			found.setdefault(word, []).append(item.brand)
	return {w: b[0] for w, b in found.items() if len(b) > 1 and b[0] and len(set(b)) == 1}


def _words_only(name: str | None) -> str:
	return " ".join(re.findall(r"[^\W\d_]+", item_key(name)))


def _latin(name: str, brand: str) -> str:
	"""The Latin words and numbers of a name, without its brand: 2KW-1PH-220V."""
	words = re.findall(r"[A-Za-z0-9.]+", name)
	return "-".join(w.strip(".") for w in words if w.strip(".") and key(w) not in brand)


def _keep_newest(offers: dict, at, offer: dict) -> None:
	"""The newest offer of an item; of two of one date, the lower in the sheet."""
	now = offers.get(at)
	if not now or (offer["date"] or "") >= (now["date"] or ""):
		offers[at] = offer


# --- saving ----------------------------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
def apply_changes(changes: str, source: str | None = None) -> dict:
	"""Save a part of what compare_sheet returned: {items, names, tables, prices, dates}. Returns how
	many lines were saved and each error."""
	_check()
	changes = frappe.parse_json(changes) or {}
	reason = _("The Drive price list: {0}").format(cstr(source).strip() or today())
	steps = (
		("items", lambda line: _save_item(line, reason)),
		("names", _save_name),
		("tables", _save_rules),
		("prices", lambda line: _save_price(line["item_code"], line, line.get("new"), reason)),
	)
	saved, errors = 0, []
	for part, save in steps:
		for line in changes.get(part) or []:
			frappe.db.savepoint("sp_price_sync")
			try:
				save(frappe._dict(line))
				saved += 1
			except Exception as e:
				frappe.db.rollback(save_point="sp_price_sync")
				frappe.clear_messages()
				name = line.get("name") or line.get("new") or line.get("title")
				errors.append({"name": name, "message": cstr(e) or e.__class__.__name__})
	return {"saved": saved, "errors": errors}


def _save_price(code: str, line: dict, rate, reason: str) -> None:
	if line.get("key") not in prices.PRICE_KEYS or flt(rate) <= 0:
		frappe.throw(_("The row has no price."))
	prices.set_price(
		code,
		line["key"],
		flt(rate),
		supplier=line.get("supplier"),
		price_date=line.get("date"),
		reason=reason,
	)


def _save_item(line: dict, reason: str) -> None:
	"""A new item with its prices, in its table under the item above it in the sheet."""
	code = cstr(line.item_code).strip()
	offers = list((line.offers or {}).values())
	if not line.exists:
		_make_item(code, line, offers)
	for offer in offers:
		if not line.exists:  # an item that was here has its prices among the others
			_save_price(code, offer, offer.get("rate"), reason)
	doc = frappe.get_doc(TABLE, line.table) if line.table else _new_table(line)
	have = {(r.item_code, r.supplier or "") for r in doc.items}
	rows = list(doc.items)
	at = max((i for i, r in enumerate(rows, start=1) if r.item_code == line.after), default=len(rows))
	for row in (line.rows or {}).values():
		supplier = row.get("supplier") if row.get("supplier") != doc.supplier else None
		if line.moved:
			next(r for r in rows if r.item_code == code).supplier = supplier
			continue
		if (code, supplier or "") in have:
			continue
		new = doc.append("items", {"item_code": code, "supplier": supplier, "description": line.name})
		new.note, new.specs = row.get("note") or None, row.get("specs") or None
		doc.items.remove(new)
		rows.insert(at, new)
		at += 1
	doc.items = rows
	for idx, row in enumerate(rows, start=1):
		row.idx = idx
	doc.save()


def _make_item(code: str, line: dict, offers: list[dict]) -> None:
	if not code or not line.group:
		frappe.throw(_("The new item needs a code and a group."))
	if frappe.db.exists("Item", code):
		frappe.throw(_("The code {0} is another item's.").format(code))
	brand = cstr(line.brand).strip()
	if brand and not frappe.db.exists("Brand", brand):
		frappe.get_doc({"doctype": "Brand", "brand": brand}).insert()
	frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": code,
			"item_name": line.name[:NAME_LENGTH],
			"sp_name_ar": line.name[:NAME_LENGTH],
			"description": line.name,
			"item_group": line.group,
			"stock_uom": line.uom,
			"brand": brand or None,
			"sp_model": line.model,
			"sp_price_age_category": line.category,
			"sp_main_supplier": next((o["supplier"] for o in offers if o.get("supplier")), None),
			"sp_watt": flt(line.watt),
			"sp_hp": flt(line.hp),
		}
	).insert()


def _new_table(line: dict):
	"""The table of a new item the sheet has in a table of its own: made with the first of them, at
	the end of its tab (made too when it is new); the others find it by its title."""
	found = frappe.db.get_value(TABLE, {"tab": line.tab, "title": print_title(line.title)}, "name")
	if found:
		return frappe.get_doc(TABLE, found)
	if not frappe.db.exists(TAB, line.tab):
		frappe.get_doc({"doctype": TAB, "tab_name": line.tab, "sort_order": next_order(TAB)}).insert()
	supplier = next((r.get("supplier") for r in (line.rows or {}).values() if r.get("supplier")), None)
	return frappe.get_doc(
		{
			"doctype": TABLE,
			"tab": line.tab,
			"title": line.title,
			"supplier": supplier,
			"sort_order": next_order(TABLE, {"tab": line.tab}),
			"spec_columns": line.spec_columns,
		}
	)


def _save_name(line: dict) -> None:
	"""The sheet's new name of an item, on its rows in that tab."""
	for table in frappe.get_all(TABLE, filters={"tab": line.tab}, pluck="name"):
		doc = frappe.get_doc(TABLE, table)
		rows = [r for r in doc.items if r.item_code == line.item_code]
		for row in rows:
			row.description = line.new
		if rows:
			doc.save()


def _save_rules(line: dict) -> None:
	doc = frappe.get_doc(TABLE, line.table)
	for field, share in (line.rules or {}).items():
		if field in RULES.values():
			doc.set(field, flt(share, SHARE))
	if line.date:
		doc.discount_date = line.date
	doc.save()
