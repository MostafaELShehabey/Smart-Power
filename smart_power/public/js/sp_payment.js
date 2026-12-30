// A2 Record a customer payment (SP-114): from the station (S2) or, for a deposit before the
// station exists, from the case. It is pending until the admin confirms it. The rules are on the
// server (smart_power.sp_finance.customer_payment).
frappe.provide("smart_power");

smart_power.record_payment_dialog = async function ({ station, case_name, is_deposit }, on_done) {
	const API = "smart_power.sp_finance.customer_payment";
	const { message: opts } = await frappe.call(`${API}.payment_options`, { station, case: case_name });
	const THIRD_PARTY = "Payment Method-THIRD_PARTY";
	// cash that stays in the shop («دفتر المحل») or in the recorder's hand has no deposit receipt
	const is_cash = (account) => opts.accounts.some((a) => a.value === account && a.is_cash);
	let receipt = null; // {url, name}: chosen from the device or from the database
	const draw_receipt = () => {
		const $receipt = dialog.get_field("receipt").$wrapper.empty();
		$(`<label class="control-label"></label>`).text(__("Receipt Photo")).appendTo($receipt);
		const $row = $(`<div class="d-flex flex-wrap align-items-center" style="gap: 8px"></div>`).appendTo($receipt);
		const button = (text, press) =>
			$(`<button type="button" class="btn btn-sm btn-default"></button>`).text(text).on("click", press).appendTo($row);
		const choose = () =>
			sp.pick_file((file) => {
				receipt = file;
				draw_receipt();
			});
		if (receipt) {
			button(`🧾 ${receipt.name}`, () => sp.view_files([{ title: receipt.name, url: receipt.url }]));
			button(__("Choose Another"), choose);
		} else button(`📎 ${__("Attach the Receipt")}`, choose);
		$(`<div class="help-box small text-muted"></div>`)
			.text(opts.receipt_later ? __("You may record without it now, and attach it later.") : __("The payment is not recorded without it."))
			.appendTo($receipt);
	};
	const dialog = new frappe.ui.Dialog({
		title: is_deposit ? __("Record Deposit") : __("Record Payment"),
		fields: [
			{
				fieldname: "amount",
				fieldtype: "Currency",
				label: __("Amount"),
				reqd: 1,
				default: opts.due || undefined,
			},
			{ fieldname: "work_date", fieldtype: "Date", label: __("Date"), reqd: 1, default: frappe.datetime.get_today() },
			{
				fieldname: "method",
				fieldtype: "Link",
				label: __("Method"),
				options: "SP List Value",
				reqd: 1,
				only_select: 1, // the methods are the admin's list: none is made from here
				get_query: () => ({ filters: { list_name: "Payment Method", is_active: 1 } }),
			},
			{ fieldname: "col", fieldtype: "Column Break" },
			{
				fieldname: "receiving_account",
				fieldtype: "Select",
				label: __("Receiving Account"),
				options: [{ value: "", label: "" }].concat(opts.accounts),
				depends_on: `eval:doc.method !== "${THIRD_PARTY}"`,
				description: __("Where the money is now: an official account, the shop's ledger, or in your hand."),
				change: () => is_cash(dialog.get_value("receiving_account")) && dialog.set_value("method", opts.cash),
			},
			{ fieldname: "reference_no", fieldtype: "Data", label: __("Reference No.") },
			{
				fieldname: "receipt",
				fieldtype: "HTML",
				depends_on: (doc) => !(is_cash(doc.receiving_account) && doc.method === opts.cash),
			},
			{
				fieldname: "third_section",
				fieldtype: "Section Break",
				label: __("Paid to a Third Party"),
				depends_on: `eval:doc.method === "${THIRD_PARTY}"`,
			},
			{
				fieldname: "third_party_type",
				fieldtype: "Select",
				label: __("Payee Type"),
				options: ["", "Supplier", "Account"],
			},
			{ fieldname: "third_party", fieldtype: "Dynamic Link", label: __("Payee"), options: "third_party_type" },
		],
		primary_action_label: is_deposit ? __("Record Deposit") : __("Record Payment"),
		primary_action: async (values) => {
			const in_cash = is_cash(values.receiving_account) && values.method === opts.cash;
			if (receipt && !in_cash) values.receipt_photo = receipt.url;
			const { message: name } = await frappe.call({
				method: `${API}.record_payment`,
				args: { values: { ...values, station, case: case_name, is_deposit: is_deposit ? 1 : 0 } },
				freeze: true,
			});
			dialog.hide();
			frappe.show_alert({ message: __("{0} recorded: pending the admin's confirmation.", [name]), indicator: "orange" });
			on_done && on_done(name);
		},
	});
	draw_receipt();
	dialog.show();
};

// The receipt of a payment the admin recorded without it (Eng. Mohamed, 30-12-2026)
smart_power.attach_receipt = function (payment, on_done) {
	sp.pick_file(async (file) => {
		await frappe.call({
			method: "smart_power.sp_finance.customer_payment.attach_receipt",
			args: { name: payment, file_url: file.url },
			freeze: true,
		});
		frappe.show_alert({ message: __("The receipt is attached."), indicator: "green" });
		on_done && on_done();
	});
};
