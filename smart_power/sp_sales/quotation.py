"""Quotation rules for Smart Power (SP-54).

A Smart Power quote belongs to an SP Case: its customer is the case's customer, and every
saved or submitted version marks an action on the case (for the inactivity rule, SP-71).

Versions are separate Quotations on the same case, numbered v1, v2 …. "New Version" copies a
quote into a new draft; "Approve Version" marks the submitted version the customer accepted
and records it on the case (the contract is made from it, SP-74).
"""

import frappe
from frappe import _
from frappe.model.docstatus import DocStatus
from frappe.query_builder import DocType
from frappe.query_builder.functions import Max
from frappe.utils import add_days, flt, getdate, today

from smart_power.sp_core.services.settings import get_value
from smart_power.sp_sales.case import touch

CASE = "SP Case"
PCT = 100
APPROVE_ROLES = ("SP Admin", "System Manager")
WON = "Won"
CLOSED_STATUSES = (WON, "Lost")
SUBMITTED, CANCELLED = DocStatus.submitted(), DocStatus.cancelled()
DRAFT, SENT, NEEDS_REPRICING, APPROVED, SUPERSEDED, LOST, EXPIRED = (
	"Draft",
	"Sent",
	"Needs repricing",
	"Approved",
	"Superseded",
	"Lost",
	"Expired",
)


def validate(doc, method=None) -> None:
	"""Quotation validate hook."""
	if not doc.get("sp_case"):
		frappe.throw(_("Choose the case this quote belongs to."), frappe.MandatoryError)
	check_case(doc)
	if not doc.get("sp_quote_creator"):
		doc.sp_quote_creator = frappe.db.get_value(CASE, doc.sp_case, "quote_creator")
	# a quote made outside the system keeps the date and the validity its PDF says
	if doc.get("_action") == "submit" and not doc.get("sp_outside_pdf"):
		# sending a version: it is dated today and valid for Quote Validity (days) from today
		doc.transaction_date = today()
		doc.valid_till = None
	set_valid_till(doc)
	from smart_power.sp_quotes.discounts import apply_discounts

	apply_discounts(doc)  # SP-68: before the margin, which the discount lowers
	set_cost_and_profit(doc)
	set_optional_lines(doc)
	check_option_label(doc)
	doc.sp_status = status_of(doc, sending=doc.get("_action") == "submit")


def status_of(doc, sending: bool = False, case_status: str | None = None) -> str:
	"""Draft, Sent, Needs repricing, Approved, Superseded, Lost or Expired."""
	case_status = case_status or frappe.db.get_value(CASE, doc.sp_case, "status")
	submitted = sending or doc.docstatus == SUBMITTED
	if case_status == LOST:
		return LOST
	if not submitted:
		return DRAFT
	# the deposit fixes the prices (decision 55): after it, a flag no longer counts
	if doc.get("sp_needs_repricing") and not doc.get("sp_superseded") and case_status != WON:
		return NEEDS_REPRICING
	if doc.get("sp_is_approved"):
		return APPROVED
	if doc.get("sp_superseded"):
		return SUPERSEDED
	if doc.get("valid_till") and getdate(doc.valid_till) < getdate(today()):
		return EXPIRED
	return SENT


def refresh_status(quotation: str) -> str:
	"""Recompute a quote's status after something outside the quote changed."""
	doc = frappe.get_doc("Quotation", quotation)
	status = status_of(doc)
	if status != doc.get("sp_status"):
		doc.db_set("sp_status", status, update_modified=False)
	return status


def refresh_case_quotes(case: str) -> None:
	"""When a case is lost or reopened, its quotes follow."""
	for name in frappe.get_all("Quotation", {"sp_case": case, "docstatus": ("<", CANCELLED)}, pluck="name"):
		refresh_status(name)


def expire_quotes() -> None:
	"""Daily: sent versions past Valid Till become Expired (then SP-170's job flags them)."""
	for name in frappe.get_all(
		"Quotation",
		{"sp_status": SENT, "docstatus": SUBMITTED, "valid_till": ("<", today())},
		pluck="name",
	):
		refresh_status(name)


def set_cost_and_profit(doc) -> None:
	"""Cost per line from the P1 Cost list when empty; line profit, total cost, profit, margin.

	Only for quotes of a case, so ERPNext's own quotations are left as they are. Who may see
	these fields is SP-35's rule (cost roles only).
	"""
	if not doc.get("sp_case"):
		return
	from smart_power.sp_stock.prices import COST, latest_price

	total_cost = 0.0
	for row in doc.items:
		if not flt(row.get("sp_cost")) and row.item_code:
			price = latest_price(row.item_code, COST, on_date=doc.transaction_date)
			row.sp_cost = flt(price.rate) * flt(row.conversion_factor or 1) if price else 0
		line_cost = flt(row.sp_cost) * flt(row.qty)
		row.sp_line_profit = flt(row.net_amount or row.amount) - line_cost
		total_cost += line_cost
	net = flt(doc.net_total)
	doc.sp_total_cost = total_cost
	doc.sp_profit = net - total_cost
	doc.sp_margin_pct = doc.sp_profit / net * PCT if net else 0


def set_optional_lines(doc) -> None:
	"""Optional lines (SP-59): their own amount and cost, never part of the quote's totals.

	They sit in their own table, so ERPNext's totals, the cost and the margin never see them.
	"""
	from smart_power.sp_stock.prices import COST, latest_price

	for row in doc.get("sp_optional_lines") or []:
		if not row.qty:
			row.qty = 1
		row.amount = flt(row.qty) * flt(row.rate)
		if not flt(row.sp_cost) and row.item_code:
			price = latest_price(row.item_code, COST, on_date=doc.transaction_date)
			row.sp_cost = flt(price.rate) if price else 0


def set_valid_till(doc) -> None:
	"""An empty Valid Till comes from Quote Validity (days) in Smart Power Settings; the
	quote_validity rule caps it at the maximum."""
	days = get_value("validity_days")
	if not doc.get("valid_till") and days and doc.get("transaction_date"):
		doc.valid_till = add_days(doc.transaction_date, int(days))


def before_insert(doc, method=None) -> None:
	"""Number the version: one more than the case's highest. The first quote is option A."""
	if doc.get("sp_case"):
		if not doc.get("sp_option_label"):
			doc.sp_option_label = option_labels()[0]
		quotation = DocType("Quotation")
		highest = (
			frappe.qb.from_(quotation)
			.select(Max(quotation.sp_version))
			.where(quotation.sp_case == doc.sp_case)
			.run()[0][0]
		)
		doc.sp_version = int(highest or 0) + 1


def _lines(doc) -> list:
	return [(r.item_code, flt(r.qty), flt(r.rate)) for r in doc.get("items") or []]


def before_update_after_submit(doc, method=None) -> None:
	"""A sent version of a case never changes its lines, not even through ERPNext's Update Items
	(SP-61): the customer holds that PDF. Changes go into a new version."""
	if not doc.get("sp_case"):
		return
	before = doc.get_doc_before_save()
	if before and _lines(before) != _lines(doc):
		frappe.throw(
			_("Version {0} was sent and its lines cannot change. Make a new version.").format(doc.name),
			title=_("Sent version"),
		)


@frappe.whitelist()
def update_child_qty_rate(
	parent_doctype: str, trans_items: str, parent_doctype_name: str, child_docname: str = "items"
):
	"""ERPNext's "Update Items", refused on a case's quote (its sent lines never change, SP-61);
	every other document goes on to ERPNext unchanged."""
	from erpnext.controllers.accounts_controller import update_child_qty_rate as erpnext_update

	if parent_doctype == "Quotation" and frappe.db.get_value("Quotation", parent_doctype_name, "sp_case"):
		frappe.throw(
			_("Version {0} was sent and its lines cannot change. Make a new version.").format(
				parent_doctype_name
			),
			title=_("Sent version"),
		)
	return erpnext_update(parent_doctype, trans_items, parent_doctype_name, child_docname)


def before_cancel(doc, method=None) -> None:
	"""A sent version is never cancelled or amended: the customer can still go back to it.
	Make a new version instead (tech plan section 3 rule 7)."""
	if doc.get("sp_case"):
		frappe.throw(
			_("A sent version cannot be cancelled. Make a new version instead."), title=_("Not allowed")
		)


def after_insert(doc, method=None) -> None:
	"""Version 1 is its own first version; later versions carry it over from new_version."""
	if doc.get("sp_case") and not doc.get("sp_root"):
		doc.db_set("sp_root", doc.name, update_modified=False)


def on_update(doc, method=None) -> None:
	if doc.get("sp_case"):
		touch(doc.sp_case)


def check_case(doc) -> None:
	"""The quote is for the case's customer."""
	if not doc.get("sp_case"):
		return
	customer = frappe.db.get_value(CASE, doc.sp_case, "customer")
	if doc.quotation_to != "Customer" or doc.party_name != customer:
		frappe.throw(
			_("This quote is for {0}, but case {1} is for customer {2}.").format(
				frappe.bold(doc.party_name), frappe.bold(doc.sp_case), frappe.bold(customer)
			),
			title=_("Wrong customer"),
		)


@frappe.whitelist(methods=["POST"])
def new_version(quotation: str) -> str:
	"""Copy a quote of a case into a new draft version, dated today."""
	source = frappe.get_doc("Quotation", quotation)
	source.check_permission("read")
	if not source.get("sp_case"):
		frappe.throw(_("Only a quote linked to a case has versions."))
	frappe.has_permission("Quotation", "create", throw=True)
	doc = frappe.copy_doc(source, ignore_no_copy=False)  # no flags or approval carried over
	# a new version is always an editable draft (Frappe's copy_doc keeps docstatus under tests)
	doc.docstatus = DocStatus.draft()
	for row in doc.get_all_children():
		row.docstatus = DocStatus.draft()
	doc.sp_previous_version = source.name
	doc.sp_root = source.get("sp_root") or source.name
	doc.sp_option_label = source.get("sp_option_label")
	doc.transaction_date = today()
	doc.valid_till = None
	doc.insert()
	return doc.name


def option_labels() -> list[str]:
	"""The option labels in order (A, B, C), from the Option field."""
	field = frappe.get_meta("Quotation").get_field("sp_option_label")
	return [o.strip() for o in (field.options or "").split("\n") if o.strip()]


def check_option_label(doc) -> None:
	"""One label per alternative on a case: the versions of option B all say B (SP-59)."""
	if not (doc.get("sp_case") and doc.get("sp_option_label") and doc.get("sp_root")):
		return
	quotation = DocType("Quotation")
	clash = (
		frappe.qb.from_(quotation)
		.select(quotation.name)
		.where(quotation.sp_case == doc.sp_case)
		.where(quotation.sp_option_label == doc.sp_option_label)
		.where(quotation.sp_root != doc.sp_root)
		.where(quotation.name != doc.name)
		.where(quotation.docstatus < CANCELLED)
		.limit(1)
		.run()
	)
	if clash:
		frappe.throw(
			_("Option {0} is already another alternative on case {1} ({2}).").format(
				frappe.bold(doc.sp_option_label), doc.sp_case, clash[0][0]
			),
			title=_("Option taken"),
		)


@frappe.whitelist(methods=["POST"])
def new_option(quotation: str) -> str:
	"""Copy a quote of a case into a full alternative with the next free label (B, then C):
	another brand or inverter, priced on its own. Its versions follow it (SP-59)."""
	source = frappe.get_doc("Quotation", quotation)
	source.check_permission("read")
	if not source.get("sp_case"):
		frappe.throw(_("Only a quote linked to a case has options."))
	frappe.has_permission("Quotation", "create", throw=True)
	used = set(
		frappe.get_all(
			"Quotation",
			{"sp_case": source.sp_case, "docstatus": ("<", CANCELLED)},
			pluck="sp_option_label",
		)
	)
	free = [label for label in option_labels() if label not in used]
	if not free:
		frappe.throw(
			_("Case {0} already has options {1}.").format(source.sp_case, ", ".join(option_labels()))
		)
	doc = frappe.copy_doc(source, ignore_no_copy=False)
	doc.docstatus = DocStatus.draft()
	for row in doc.get_all_children():
		row.docstatus = DocStatus.draft()
	doc.sp_option_label = free[0]
	doc.sp_previous_version = None
	doc.sp_root = None  # a new alternative is its own first version
	doc.transaction_date = today()
	doc.valid_till = None
	doc.insert()
	return doc.name


@frappe.whitelist(methods=["POST"])
def approve_version(quotation: str, reason: str | None = None) -> str:
	"""Mark the submitted version the customer accepted, and record it on the case."""
	doc = frappe.get_doc("Quotation", quotation)
	if not doc.get("sp_case"):
		frappe.throw(_("Only a quote linked to a case can be the approved version."))
	if not doc.docstatus.is_submitted():
		frappe.throw(_("Submit the quote before approving it."))
	case = frappe.db.get_value(
		CASE,
		doc.sp_case,
		["name", "status", "follow_up_owner", "quote_creator", "accepted_quotation"],
		as_dict=True,
	)
	if not _can_approve(case):
		frappe.throw(
			_("Only the admin and whoever follows up the quote mark the agreed quote."),
			frappe.PermissionError,
		)
	if case.status in CLOSED_STATUSES:
		frappe.throw(
			_("Case {0} is {1}; its approved version cannot change.").format(doc.sp_case, _(case.status))
		)
	# approved at its old prices: the daily check stops (SP-170)
	honored = doc.get("sp_needs_repricing") or _expired(doc)
	check_can_approve(doc, reason)
	for other in frappe.get_all(
		"Quotation", {"sp_case": doc.sp_case, "sp_is_approved": 1, "name": ("!=", doc.name)}, pluck="name"
	):
		frappe.db.set_value("Quotation", other, "sp_is_approved", 0)
		refresh_status(other)
	doc.db_set({"sp_is_approved": 1, "sp_needs_repricing": 0, "sp_old_price_honored": 1 if honored else 0})
	refresh_status(doc.name)
	frappe.db.set_value(CASE, doc.sp_case, "accepted_quotation", doc.name)
	show_agreed(doc.sp_case)
	touch(doc.sp_case)
	return doc.name


def _expired(doc) -> bool:
	return bool(doc.get("valid_till") and getdate(doc.valid_till) < getdate(today()))


def check_can_approve(doc, reason: str | None = None) -> None:
	"""An expired version, or one that needs repricing, is not approved: make a new version. The
	old-price rule's level decides whether the admin may honor it with a reason (SP-170): the
	customer may come back to an older version after its validity (Eng. Mohamed, 24-12-2026)."""
	if _expired(doc) and not doc.get("sp_needs_repricing"):
		doc.sp_needs_repricing = 1  # not saved: what the rule reads
		doc.sp_repricing_note = _("expired on {0}").format(frappe.format(doc.valid_till, "Date"))
	if doc.get("sp_needs_repricing"):
		from smart_power.sp_quotes.repricing import honor_old_price

		honor_old_price(doc, reason)


def show_agreed(case: str) -> None:
	"""The agreed version of a case stays in the quotes list beside the newest one."""
	from smart_power.sp_sales.quote_list import refresh_latest

	of_case = {"sp_case": case, "sp_root": ("is", "set")}
	for root in set(frappe.get_all("Quotation", of_case, pluck="sp_root")):
		refresh_latest(root)


def agreed_onload(doc, method=None) -> None:
	"""Quotation onload: whether this user marks the agreed quote, and which one it is (the other
	versions of the customer say so too)."""
	if not doc.get("sp_case"):
		return
	case = frappe.db.get_value(
		CASE, doc.sp_case, ["name", "status", "follow_up_owner", "accepted_quotation"], as_dict=True
	)
	if not case:
		return
	doc.set_onload("sp_can_agree", _can_approve(case) and case.status not in CLOSED_STATUSES)
	agreed = case.accepted_quotation
	if agreed and agreed != doc.name:
		version = frappe.db.get_value("Quotation", agreed, "sp_version")
		doc.set_onload("sp_agreed", {"name": agreed, "version": version})


def mark_needs_repricing(quotation: str, note: str) -> None:
	"""Flag a quote whose prices changed or that expired before the deposit (SP-170's job)."""
	frappe.db.set_value("Quotation", quotation, {"sp_needs_repricing": 1, "sp_repricing_note": note})
	refresh_status(quotation)


def _can_approve(case) -> bool:
	"""The admin and who follows up the quote (its owner or a co-follower), not its creator
	(Eng. Mohamed, 24-12-2026)."""
	user = frappe.session.user
	if user == "Administrator" or set(APPROVE_ROLES) & set(frappe.get_roles(user)):
		return True
	from smart_power.sp_sales.followers import is_follower

	return is_follower(case.name, user)


def can_handle(case) -> bool:
	"""Who sends a quote of the case and discounts it: its quote creator too, who does not mark the
	agreed one."""
	return frappe.session.user == case.quote_creator or _can_approve(case)


def can_send(doc, case) -> bool:
	"""Whoever made this quote, whoever follows the customer up, and the admin (Eng. Mohamed, 26-12-2026)."""
	return frappe.session.user == doc.get("sp_quote_creator") or can_handle(case)
