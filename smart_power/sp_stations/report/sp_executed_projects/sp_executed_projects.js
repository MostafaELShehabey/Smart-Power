// Copyright (c) 2026, Smart Power and contributors
// For license information, please see license.txt

// The executed projects, with where the execution and the money of each stand (Eng. Mohamed, 26-12-2026)
const SP_EP_COLORS = { "Paid in Full": "green", Overdue: "red", "Still Owing": "orange" };

frappe.query_reports["SP Executed Projects"] = {
	filters: [
		{ fieldname: "year", label: __("Finished in Year"), fieldtype: "Int" },
		{
			fieldname: "money",
			label: __("Financial Status"),
			fieldtype: "Select",
			options: [{ value: "", label: "" }, ...Object.keys(SP_EP_COLORS).map((value) => ({ value, label: __(value) }))],
		},
		{ fieldname: "under_way", label: __("The Projects Under Way Too"), fieldtype: "Check" },
	],
	formatter(value, row, column, data, default_formatter) {
		const shown = default_formatter(value, row, column, data);
		const color = column.fieldname === "money" && data && SP_EP_COLORS[data.money_key];
		return color ? `<span class="indicator-pill ${color}">${shown}</span>` : shown;
	},
};
