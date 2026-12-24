"""One screen for the quotes (Eng. Mohamed, 24-12-2026): the requests' queue is the top of «عروض الأسعار»,
so its own page goes, and the guides that open it open the register. A guide's words are changed only
where they are still the seed's: what the admin wrote stays."""

import frappe

OLD, NEW = "sp-quote-queue", "sp-quotes-register"
TASK = "SP User Guide Task"
WORDS = {
	"task": ("إعداد عرض سعر من الطابور", "إعداد عرض سعر من عروض الأسعار"),
	"steps": (
		"افتح «طابور طلبات عروض الأسعار» واختر الأقدم.\nافتح «منشئ عروض الأسعار» واختر القالب",  # noqa: RUF001
		"افتح «عروض الأسعار»: الطلبات الجديدة فوق، والأقدم أولها.\nاضغط «بدء عرض السعر» واختر القالب",  # noqa: RUF001
	),
}


def execute():
	for row in frappe.get_all(TASK, {"screen": OLD}, ["name", *WORDS]):
		words = {field: (row[field] or "").replace(*pair) for field, pair in WORDS.items()}
		frappe.db.set_value(TASK, row.name, {"screen": NEW, **words})
	# the menu that linked to it is the app's own file, already without it
	frappe.delete_doc("Page", OLD, force=True, ignore_permissions=True, ignore_missing=True)
