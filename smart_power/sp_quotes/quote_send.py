"""Send a quote version to the customer (SP-61).

    send_quote(quotation, print_format, channel) -> {file_url, log, warnings, mobile}

A draft version is submitted when it is first sent, so it never changes again (SP-54); a sent
version can be sent again. Every send prints a fresh PDF, keeps it as a private file on the quote
and writes a Quote Send Log row. The first send of the case moves it to "Sent to customer", which
stops the 24 h quote clock (SP-48); the requester and the follow-up owner are told, and the
follow-up owner gets a call task due after Follow-up Call After (days). A margin outside its
range is listed for the admin and never stops the send. The browser then shares the PDF to
WhatsApp (Web Share API on a phone; a download plus WhatsApp Web on a computer). A quote made
outside the system (outside_quote) goes out as its own PDF, and nothing is printed.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, get_datetime, getdate, now_datetime, today

from smart_power.rules import (
	BLOCK,
	WARN,
	RuleBlocked,
	can_override,
	evaluate,
	record_override,
	record_warning,
)
from smart_power.rules.sales import QUOTE_SEND_EVENT
from smart_power.rules.technical import technical_hits
from smart_power.sp_core.services.settings import get_value
from smart_power.sp_sales import case_archive

CASE, LOG, TASK = "SP Case", "SP Quote Send Log", "SP Task"
# «اتبعت من بره السيستم»: the customer has it already, from the user's own phone
SENT_OUTSIDE = "Sent outside"
CHANNELS = ("WhatsApp", "In person", SENT_OUTSIDE, "Other")
QUOTE_REQUEST, DRAFT_CASE, SENT_CASE = "Quote request", "Draft", "Sent to customer"
CLOSED = ("Won", "Lost")
TAKE_ACTION = "Take Request"
CALL_TASK, REQUEST_TASK, TASK_OPEN = "Follow-up Call", "Quote Request", "Open"
FALLBACK_FORMAT = "SP Quotation"


def default_print_format() -> str:
	return get_value("default_quote_print_format") or FALLBACK_FORMAT


def has_payment_terms(doc) -> bool:
	"""The quote says how it is paid: its payment terms, or the installment plan the customer chose."""
	return bool(doc.get("payment_terms_template") or doc.get("sp_payment_plan"))


def check_payment_terms(doc) -> None:
	"""A draft is not sent without its payment terms: it would print 100% on the quote date and
	the contract would get no schedule (BUG-50; owner, 2026-11-30). The tests send quotes of every
	kind, so there the check runs only where a test asks for it.
	A quote made outside the system has its terms in the customer's PDF, so it is never stopped for them
	(Eng. Mohamed, 26-12-2026): the dialog offers them, for the contract's payments."""
	if doc.get("sp_outside_pdf"):
		return
	if frappe.flags.in_test and not frappe.flags.sp_check_payment_terms:
		return
	if doc.docstatus.is_draft() and not has_payment_terms(doc):
		frappe.throw(
			_("Choose the payment terms in the Quote Builder (Payment Plans step) before sending."),
			title=_("Payment terms"),
		)


@frappe.whitelist()
def send_options(quotation: str) -> dict:
	"""What the Send dialog offers: the quote's print formats, the default one, the channels."""
	doc = frappe.get_doc("Quotation", quotation)
	doc.check_permission("read")
	formats = frappe.get_all(
		"Print Format", filters={"doc_type": "Quotation", "disabled": 0}, pluck="name", order_by="name asc"
	)
	from smart_power.sp_quotes.price_age import send_check

	return {
		"customer": doc.get("customer_name") or doc.party_name,
		"mobile": doc.get("sp_case") and frappe.db.get_value(CASE, doc.sp_case, "mobile"),
		"date": str(doc.transaction_date),
		"formats": formats,
		"default": default_print_format(),
		# a quote made outside the system is sent as the PDF it was made with
		"outside": bool(doc.get("sp_outside_pdf")),
		"channels": list(CHANNELS),
		# stale prices: a reason at Warn, no send at Block (SP-63)
		"price_age": send_check(frappe.get_doc("Quotation", quotation)),
		# a technical rule at Block stops the send, unless the admin gives a reason (SP-169)
		"technical": technical_check(frappe.get_doc("Quotation", quotation)),
		# a draft without payment terms is not sent (BUG-50)
		"payment_terms": not doc.docstatus.is_draft() or has_payment_terms(doc),
		"terms": frappe.get_all("Payment Terms Template", pluck="name", order_by="name asc"),
	}


def technical_check(doc) -> dict:
	"""For the send dialog: what stops this quote, and whether this user may pass it."""
	hits = technical_hits(doc)
	return {
		"block": [h.finding.message for h in hits if h.level == BLOCK],
		"warn": [h.finding.message for h in hits if h.level == WARN],
		"can_override": can_override(),
	}


def check_technical(doc, reason: str | None) -> None:
	"""A technical rule at Block stops the send until it is fixed or the admin gives a reason."""
	blocked = [h for h in technical_hits(doc) if h.level == BLOCK]
	if blocked and not (can_override() and (reason or "").strip()):
		frappe.throw(
			"<br>".join(frappe.utils.escape_html(h.finding.message) for h in blocked),
			RuleBlocked,
			title=_("Blocked by a business rule"),
		)


def _check_can_send(doc, case) -> None:
	from smart_power.sp_sales.quotation import can_send

	if not doc.get("sp_case"):
		frappe.throw(_("Only a quote linked to a case is sent from here."))
	if doc.docstatus.is_cancelled():
		frappe.throw(_("A cancelled quote cannot be sent."))
	if case.status in CLOSED:
		frappe.throw(
			_("Case {0} is {1}; its quotes are not sent any more.").format(case.name, _(case.status))
		)
	if not can_send(doc, case):
		frappe.throw(
			_("Only the case's followers, its quote creator or the admin can send a quote."),
			frappe.PermissionError,
		)


@frappe.whitelist(methods=["POST"])
def send_quote(
	quotation: str,
	print_format: str | None = None,
	channel: str = "WhatsApp",
	reason: str | None = None,
	payment_terms_template: str | None = None,
	sent_on: str | None = None,
) -> dict:
	"""Send a version. `reason`: why it goes out with stale prices of a Warn category (SP-63).
	`payment_terms_template`: for a draft that has none yet, picked in the send dialog.
	`sent_on`: the day the customer had a quote made outside the system, when it is only recorded here."""
	from smart_power.rules.sales import price_age_hit
	from smart_power.sp_quotes.outside_quote import customer_pdf
	from smart_power.sp_quotes.price_age import check_before_send

	doc = frappe.get_doc("Quotation", quotation)
	case = frappe.get_doc(CASE, doc.sp_case) if doc.get("sp_case") else frappe._dict()
	_check_can_send(doc, case)
	if payment_terms_template and doc.docstatus.is_draft() and not has_payment_terms(doc):
		doc.payment_terms_template = payment_terms_template  # its schedule is made as it is submitted
	check_payment_terms(doc)
	# one uploaded that the customer has already is only recorded: nothing is left to stop, and what the
	# rules say of it is listed for the admin below (Eng. Mohamed, 26-12-2026)
	if not (channel == SENT_OUTSIDE and doc.get("sp_outside_pdf")):
		check_before_send(doc, price_age_hit(doc), reason)
		check_technical(doc, reason)
	if channel not in CHANNELS:
		frappe.throw(_("Unknown channel {0}.").format(frappe.bold(channel)))
	print_format = print_format or default_print_format()
	if frappe.db.get_value("Print Format", print_format, "doc_type") != "Quotation":
		frappe.throw(_("{0} is not a quote print format.").format(frappe.bold(print_format)))
	sent_at = _sent_at(doc, channel, sent_on)

	if doc.docstatus.is_draft():
		doc.check_permission("submit")
		doc.submit()  # the version is frozen: dated today, valid from today (SP-54)

	pdf = customer_pdf(doc)
	if pdf:
		print_format = None  # made outside the system: the customer gets that PDF
	else:
		# the print works on its own copy: before_print strips the cost and the hidden lines from the
		# quote it is given, for a sender who may not see them, and the margin is checked below (BUG-37)
		printed = frappe.get_doc("Quotation", doc.name)
		pdf = frappe.get_print("Quotation", doc.name, print_format, doc=printed, as_pdf=True)
	sends = frappe.db.count(LOG, {"quotation": doc.name})
	file = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"{doc.name}-{sends + 1}.pdf",
			"attached_to_doctype": "Quotation",
			"attached_to_name": doc.name,
			"is_private": 1,
			"content": pdf,
		}
	).insert(ignore_permissions=True)
	log = frappe.get_doc(
		{
			"doctype": LOG,
			"quotation": doc.name,
			"case": doc.sp_case,
			"version": doc.get("sp_version"),
			"option_label": doc.get("sp_option_label"),
			"channel": channel,
			"print_format": print_format,
			"sent_by": frappe.session.user,
			"sent_at": sent_at,
			"file": file.name,
			"file_url": file.file_url,
		}
	).insert(ignore_permissions=True)

	mark_case_sent(case)
	notify(doc, case)
	call_task(doc, case)
	# a copy of what was sent, in the customer's folder of the database (20-12-2026)
	case_archive.queue(doc.sp_case)
	warnings = check_margin(doc, reason)
	return {
		"file_url": file.file_url,
		"file_name": file.file_name,
		"log": log.name,
		"warnings": warnings,
		"mobile": case.get("mobile"),
	}


def _sent_at(doc, channel: str, sent_on: str | None):
	"""Now, or the day the user says the customer had it (Eng. Mohamed, 26-12-2026)."""
	now = now_datetime()
	if not sent_on or channel != SENT_OUTSIDE or not doc.get("sp_outside_pdf"):
		return now
	if getdate(sent_on) > getdate(today()):
		frappe.throw(_("The day it was sent cannot be after today."))
	if getdate(sent_on) == getdate(today()):
		return now
	at = get_datetime(getdate(sent_on))
	# a send answers what came before it: one recorded after a call or another send stays after them
	for doctype, field in ((LOG, "sent_at"), ("SP Call Log", "call_time")):
		last = frappe.get_all(doctype, {"case": doc.sp_case}, pluck=field, order_by=f"{field} desc", limit=1)
		if last and get_datetime(last[0]) >= at:
			return now
	return at


def mark_case_sent(case) -> None:
	"""The first send moves the case to "Sent to customer" through its workflow (the quote clock
	stops there); a request nobody took yet is taken by the sender first. Whoever only follows the
	customer up may not take one, and its quote is made already: the request moves on by itself and
	keeps its quote creator (Eng. Mohamed, 27-12-2026)."""
	from frappe.model.workflow import apply_workflow, get_transitions

	if case.get("status") == QUOTE_REQUEST:
		if any(step.action == TAKE_ACTION for step in get_transitions(case)):
			case = apply_workflow(case, TAKE_ACTION)
		else:  # who may send was checked before (_check_can_send)
			case.db_set("status", DRAFT_CASE)
	if case.get("status") == DRAFT_CASE:
		apply_workflow(case, "Send to Customer")
	# the quote request is answered: its open tasks are done (found in SP-67's browser check)
	for name in frappe.get_all(
		TASK,
		{
			"reference_doctype": CASE,
			"reference_name": case.name,
			"task_type": REQUEST_TASK,
			"status": TASK_OPEN,
		},
		pluck="name",
	):
		frappe.db.set_value(
			TASK,
			name,
			{"status": "Done", "completed_by": frappe.session.user, "completed_on": now_datetime()},
		)


def notify(doc, case) -> None:
	from smart_power.notify import send
	from smart_power.sp_sales.followers import followers

	# the requester and every follower (the co-followers too)
	users = sorted({u for u in (case.get("requested_by"), *followers(case)) if u})
	if not users:
		return
	send(
		"quote_sent",
		users,
		# linked to the case: the requester may open the case but not the quote
		CASE,
		case.name,
		_("Quote {0} sent to {1}").format(doc.name, doc.get("customer_name") or doc.party_name),
		from_user=frappe.session.user,
	)


def call_task(doc, case) -> None:
	"""A call task for the follow-up owner, due after the follow-up delay; one open at a time."""
	owner = case.get("follow_up_owner")
	if not owner or frappe.db.exists(
		TASK,
		{"reference_doctype": CASE, "reference_name": case.name, "task_type": CALL_TASK, "status": TASK_OPEN},
	):
		return
	frappe.get_doc(
		{
			"doctype": TASK,
			"subject": _("Call {0} about quote {1}").format(
				doc.get("customer_name") or doc.party_name, doc.name
			),
			"task_type": CALL_TASK,
			"assigned_to": owner,
			"due_at": add_days(now_datetime(), cint(get_value("followup_delay_days", 0))),
			"reference_doctype": CASE,
			"reference_name": case.name,
		}
	).insert(ignore_permissions=True)


def check_margin(doc, reason: str | None = None) -> list[str]:
	"""A margin outside its range, or a stale price sent with a reason (SP-63), is listed for the
	admin; the send goes ahead."""
	from smart_power.rules.sales import PRICE_AGE_RULE, message_for_user

	messages = []
	for hit in evaluate(doc, QUOTE_SEND_EVENT):
		if hit.level == BLOCK:  # only the admin's reason gets a blocked quote this far (SP-169)
			record_override(doc, hit, reason)
		else:
			record_warning(doc, hit, reason if hit.spec.key == PRICE_AGE_RULE else None)
		messages.append(message_for_user(doc, hit))  # the margin only for who sees the cost (BUG-8)
	return messages


@frappe.whitelist()
def quote_history(case: str) -> list[dict]:
	"""Every quote version of a case (newest first) with every send and its PDF."""
	frappe.get_doc(CASE, case).check_permission("read")
	quotes = frappe.get_all(
		"Quotation",
		filters={"sp_case": case},
		fields=[
			"name",
			"sp_option_label",
			"sp_version",
			"sp_status",
			"sp_is_approved",
			"rounded_total",
			"grand_total",
			"currency",
			"transaction_date",
			"docstatus",
		],
		order_by="sp_version desc",
	)
	sends = frappe.get_all(
		LOG,
		filters={"case": case},
		fields=["quotation", "sent_at", "channel", "sent_by", "file_url"],
		order_by="sent_at desc",
	)
	by_quote = {}
	for send in sends:
		send.sent_by_name = frappe.utils.get_fullname(send.sent_by)
		by_quote.setdefault(send.quotation, []).append(send)
	for quote in quotes:
		quote.total = quote.rounded_total or quote.grand_total
		quote.sends = by_quote.get(quote.name, [])
	return quotes
