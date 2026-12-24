"""A quote is closed by its creator too, not only by whoever follows it up (Eng. Mohamed, 24-12-2026):
the case workflow's «Mark Lost» for the case's own quote creator, and the two reasons he named. A step
the admin took out of the workflow is not put back."""

import frappe

WORKFLOW, CREATOR, LOST = "SP Case", "SP Quote Creator", "Mark Lost"
# a quote may be made before its request is taken, and closed then too
STATES = ("Quote request", "Draft", "Sent to customer", "Follow-up")
VALUE, REASONS, CODES = "SP List Value", "Lost Reason", ("REFUSED", "APOLOGISED")


def execute():
	from smart_power.sp_core.setup.seed import _clean, defaults

	for row in defaults()["list_values"]:
		key = {"list_name": row["list_name"], "code": row["code"]}
		if row["list_name"] == REASONS and row["code"] in CODES and not frappe.db.exists(VALUE, key):
			frappe.get_doc({"doctype": VALUE, "is_active": 1, **_clean(row)}).insert(ignore_permissions=True)
	if not frappe.db.exists("Workflow", WORKFLOW):
		return
	workflow = frappe.get_doc("Workflow", WORKFLOW)
	steps = [(t.state, t.allowed) for t in workflow.transitions if t.action == LOST]
	added = False
	for state in STATES:
		if (state, CREATOR) in steps or state not in [s for s, _allowed in steps]:
			continue
		workflow.append(
			"transitions",
			{
				"state": state,
				"action": LOST,
				"next_state": "Lost",
				"allowed": CREATOR,
				"allow_self_approval": 1,
				"condition": "doc.quote_creator == frappe.session.user",
			},
		)
		added = True
	if added:
		workflow.save(ignore_permissions=True)
