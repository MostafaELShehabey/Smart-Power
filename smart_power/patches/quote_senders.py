"""Whoever made the quote and whoever follows the customer up both send it (Eng. Mohamed, 26-12-2026).
The send dialog let the follower through, and the case workflow then stopped them: its «Send to
Customer» was the quote creator's and the admin's only. A step the admin changed is left as it is."""

import frappe

from smart_power.sp_core.workflows import seed_transitions

WORKFLOW, STATE, SEND = "SP Case", "Draft", "Send to Customer"
CREATOR, BEFORE = "SP Quote Creator", "doc.quote_creator == frappe.session.user"


def execute():
	if not frappe.db.exists("Workflow", WORKFLOW):
		return
	workflow = frappe.get_doc("Workflow", WORKFLOW)
	there = {t.allowed: t for t in workflow.transitions if (t.state, t.action) == (STATE, SEND)}
	if not there:
		return
	changed = False
	for step in seed_transitions(WORKFLOW):
		if (step["state"], step["action"]) != (STATE, SEND):
			continue
		mine = there.get(step["allowed"])
		if not mine:
			workflow.append("transitions", step)
			changed = True
		elif step["allowed"] == CREATOR and mine.condition == BEFORE:
			mine.condition = step["condition"]
			changed = True
	if changed:
		workflow.save(ignore_permissions=True)
