"""The PUMP quote request (Eng. Mohamed, 9-12-2026):

- the water level reads «منسوب المياه الساكنة (العمق الاستاتيكي)» and the pump depth «عمق الطلمبة
  المقترح» (only where the admin kept the seeded label);
- the pump power is picked from the pumps' powers in the price list (Pump HP);
- a new optional «التصرف المطلوب» right after the power; with it the power is not required, and
  the pump design picks the smallest pump that gives that flow;
- the pump template's power input stops being required (a new published version).
"""

import frappe

from smart_power.sp_quotes.calc_templates import hp_optional
from smart_power.sp_sales.quote_request import LIST_VALUE, PUMP_HP, SYSTEM_TYPE_LIST

HP, FLOW, LEVEL, DEPTH = "hp", "required_flow_m3h", "water_level_m", "pump_depth_m"
RELABEL = {
	LEVEL: (
		("منسوب المياه (متر)",),
		"Static Water Level (m)",
		"منسوب المياه الساكنة (العمق الاستاتيكي) (متر)",
	),
	DEPTH: (("عمق الطلمبة (متر)",), "Proposed Pump Depth (m)", "عمق الطلمبة المقترح (متر)"),
}
FLOW_ROW = {
	"fieldname": FLOW,
	"label": "Required Flow (m³/h)",
	"label_ar": "التصرف المطلوب (م³/ساعة)",
	"fieldtype": "Float",
	"reqd": 0,
}


def execute():
	name = frappe.db.get_value(LIST_VALUE, {"list_name": SYSTEM_TYPE_LIST, "code": "PUMP"})
	if name:
		_request_fields(frappe.get_doc(LIST_VALUE, name))
	hp_optional()


def _request_fields(doc) -> None:
	rows = doc.get("request_fields") or []
	if not rows:
		return
	for row in rows:
		seeded = RELABEL.get(row.fieldname)
		if seeded and (row.label_ar or "") in seeded[0]:
			row.label, row.label_ar = seeded[1], seeded[2]
		if row.fieldname == HP and row.fieldtype in ("Float", "Int"):
			row.fieldtype = PUMP_HP
			row.reqd_unless = FLOW
	if not any(r.fieldname == FLOW for r in rows):
		at = next((r.idx for r in rows if r.fieldname == HP), len(rows))
		new = doc.append("request_fields", FLOW_ROW)
		doc.request_fields.remove(new)
		doc.request_fields.insert(at, new)
		for idx, row in enumerate(doc.request_fields, start=1):
			row.idx = idx
	doc.flags.ignore_permissions = True
	doc.save()
