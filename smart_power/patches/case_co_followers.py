"""Co-followers on a case (9-12-2026): the case workflow's steps that only the follow-up owner
could take are open to the co-followers too. Only the seeded condition is changed: a step the
admin rewrote in the Workflow Builder is left as it is. The existing cases get their owner's
share (100%) and an empty index."""

import frappe

WORKFLOW, CASE = "SP Case", "SP Case"
OLD = "doc.follow_up_owner == frappe.session.user"
NEW = 'doc.follow_up_owner == frappe.session.user or ("|" + frappe.session.user + "|") in (doc.co_followers_index or "")'


def execute():
	if frappe.db.exists("Workflow", WORKFLOW):
		rows = frappe.get_all(
			"Workflow Transition",
			{"parenttype": "Workflow", "parent": WORKFLOW, "condition": OLD},
			pluck="name",
		)
		for name in rows:
			frappe.db.set_value("Workflow Transition", name, "condition", NEW, update_modified=False)
		if rows:
			frappe.clear_cache(doctype=CASE)
	frappe.db.sql(
		"update `tabSP Case` set follow_up_share = 100 where ifnull(follow_up_share, 0) = 0"
		" and not exists (select 1 from `tabSP Case Follower` f where f.parenttype = 'SP Case'"
		" and f.parent = `tabSP Case`.name)"
	)
