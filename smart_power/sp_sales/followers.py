"""Co-followers on a case (Eng. Mohamed, 9-12-2026): a customer is often followed up by two or
three colleagues, not one.

The follow-up owner stays the case owner (the hand over, the call tasks and the station's sales
owner follow them). Whoever takes the quote request picks the co-followers too, in order
(follower 2, 3 …), from the whole team (10-12-2026: a colleague picked gets the follow-up
role). A co-follower does on the case
what the follow-up owner does: sees it and its customer, moves it through the workflow, logs
calls, approves a version, says the customer intends to proceed. The sale splits between the
follow-up owner and the co-followers: equally unless shares are typed.

    validate(doc)           the rows, the shares and the index (from SP Case validate)
    check_follower(user)    an active member of the team; gives them the follow-up role
    followers(case)         the follow-up owner and the co-followers of a case (a doc or a name)
    is_follower(case, user)
    cases_of(user)          the cases a user follows up, as owner or co-follower
    sql_is_follower(alias, user_sql)   the same test in SQL, for the permission queries

After the case is opened only the admin changes the co-followers.
"""

import frappe
from frappe import _
from frappe.utils import flt

CASE, FOLLOWER = "SP Case", "SP Case Follower"
TABLE, INDEX, SHARE = "co_followers", "co_followers_index", "follow_up_share"
FOLLOWUP_ROLE = "SP Customer Followup"
SYSTEM_USER = "System User"  # the team (a customer's or supplier's portal login never follows up)
ADMIN_ROLES = ("SP Admin", "System Manager")
SEP = "|"
PERCENT = 100
DIGITS = 2  # sp-allow-number: a share's decimals


def validate(doc) -> None:
	"""Drop the empty, repeated and owner rows; check each co-follower; split the shares."""
	_check_who_changes(doc)
	seen, rows = {doc.follow_up_owner}, []
	for row in doc.get(TABLE) or []:
		if not row.user or row.user in seen:
			continue
		seen.add(row.user)
		rows.append(row)
	before = None if doc.is_new() else doc.get_doc_before_save()
	had = {r.user for r in (before.get(TABLE) if before else None) or []}
	for i, row in enumerate(rows, 1):
		row.idx = i
		# only the newly picked are checked: a colleague who left keeps the old cases saveable
		if row.user not in had:
			check_follower(row.user)
	doc.set(TABLE, rows)
	_split_shares(doc)
	doc.set(INDEX, (SEP + SEP.join(r.user for r in rows) + SEP) if rows else "")


def _check_who_changes(doc) -> None:
	if doc.is_new() or doc.flags.ignore_permissions or _is_admin():
		return
	before = doc.get_doc_before_save()
	old = [(r.user, flt(r.share_pct)) for r in (before.get(TABLE) if before else None) or []]
	new = [(r.user, flt(r.share_pct)) for r in doc.get(TABLE) or [] if r.user]
	if old != new:
		frappe.throw(_("Only the admin changes the co-followers of an open case."), frappe.PermissionError)


def _is_admin() -> bool:
	user = frappe.session.user
	return user == "Administrator" or bool(set(ADMIN_ROLES) & set(frappe.get_roles(user)))


def check_follower(user: str) -> None:
	"""Any active member of the team may follow a customer up (10-12-2026): one picked without
	the follow-up role gets it, so the case's workflow, calls and hand over open to them."""
	enabled, user_type = frappe.db.get_value("User", user, ["enabled", "user_type"]) or (0, None)
	if not enabled or user_type != SYSTEM_USER:
		frappe.throw(_("{0} is not an active user.").format(frappe.bold(user)))
	if FOLLOWUP_ROLE not in frappe.get_roles(user):
		member = frappe.get_doc("User", user)
		member.flags.ignore_permissions = True
		member.add_roles(FOLLOWUP_ROLE)


def _split_shares(doc) -> None:
	"""Shares typed on no row: equal parts, the owner takes what the rounding leaves. Typed on
	some: the empty rows take nothing, the owner takes the rest."""
	rows = doc.get(TABLE) or []
	if rows and not any(flt(r.share_pct) for r in rows):
		part = flt(PERCENT / (len(rows) + 1), DIGITS)
		for row in rows:
			row.share_pct = part
	given = sum(flt(r.share_pct) for r in rows)
	if any(flt(r.share_pct) < 0 for r in rows) or given > PERCENT:
		frappe.throw(_("The co-followers' shares must be between 0 and 100% in all."))
	doc.set(SHARE, flt(PERCENT - given, DIGITS))


def followers(case) -> list[str]:
	"""The follow-up owner first, then the co-followers in order."""
	if isinstance(case, str):
		owner = frappe.db.get_value(CASE, case, "follow_up_owner")
		co = frappe.get_all(FOLLOWER, {"parenttype": CASE, "parent": case}, pluck="user", order_by="idx asc")
	else:
		owner, co = case.get("follow_up_owner"), [r.user for r in case.get(TABLE) or [] if r.user]
	return [u for u in [owner, *co] if u]


def is_follower(case, user: str | None = None) -> bool:
	return (user or frappe.session.user) in followers(case)


def cases_of(user: str) -> list[str]:
	"""The cases the user follows up, as the owner or a co-follower."""
	owned = frappe.get_all(CASE, {"follow_up_owner": user}, pluck="name")
	shared = frappe.get_all(FOLLOWER, {"parenttype": CASE, "user": user}, pluck="parent")
	return sorted(set(owned) | set(shared))


def sql_is_follower(alias: str, user_sql: str) -> str:
	"""SQL: the case under alias is followed up by the user (an escaped value)."""
	return (
		f"({alias}.follow_up_owner = {user_sql} or exists (select 1 from `tabSP Case Follower` f"
		f" where f.parenttype = 'SP Case' and f.parent = {alias}.name and f.user = {user_sql}))"
	)
