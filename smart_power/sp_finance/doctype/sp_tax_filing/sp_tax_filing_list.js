// The taxes' file (20-12-2026): a filing past its last day and still Due is red.
frappe.listview_settings["SP Tax Filing"] = {
	add_fields: ["status", "due_date"],
	get_indicator(doc) {
		if (doc.status === "Paid") return [__("Paid"), "green", "status,=,Paid"];
		if (doc.status === "Filed") return [__("Filed"), "blue", "status,=,Filed"];
		if (doc.due_date < frappe.datetime.get_today()) return [__("Late"), "red", "status,=,Due"];
		return [__("Due"), "orange", "status,=,Due"];
	},
};
