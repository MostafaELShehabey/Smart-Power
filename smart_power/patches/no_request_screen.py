"""No request screen (Eng. Mohamed, 28-12-2026): the customer's file is in «عروض الأسعار», and the guides
that opened the requests' list open it. A guide's words are changed only where they are still the
seed's: what the admin wrote stays."""

import frappe

OLD, NEW = "List/SP Case", "sp-quotes-register"
TASK = "SP User Guide Task"
STEPS = (
	("افتح الحالة ← «عمل العقد».", "افتح ملف العميل من «عروض الأسعار» ← «إنشاء العقد»."),
	(
		"افتح الحالة.\nغيّر المرحلة (مهتم، عرض مرسل، كسب، خسارة).\nاكتب السبب عند الخسارة.",  # noqa: RUF001
		"افتح ملف العميل من «عروض الأسعار».\n"
		"سجّل المتابعة، أو اضغط «قفل العرض» عند القبول أو الرفض.\nاكتب السبب عند الرفض.",  # noqa: RUF001
	),
	(
		"افتح «عروض الأسعار»: الطلبات الجديدة فوق، والأقدم أولها.",
		"افتح «عروض الأسعار» ثم الشهر: الطلبات الجديدة أول ما فيه.",
	),
)


def execute():
	for row in frappe.get_all(TASK, {"screen": ("in", (OLD, NEW))}, ["name", "steps"]):
		steps = row.steps or ""
		for old, new in STEPS:
			steps = steps.replace(old, new)
		frappe.db.set_value(TASK, row.name, {"screen": NEW, "steps": steps})
