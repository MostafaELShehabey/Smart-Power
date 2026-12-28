// Sales dialogs shared by the case and the customer record (SP-67 F3, SP-50).
//   sp.sales.log_call_dialog(case, on_done)   log a call on a case; a "Lost" result asks
//                                              for the lost reason next
//   sp.sales.lost_dialog(case, note, on_done, title)
window.sp = window.sp || {};
sp.sales = sp.sales || {};

sp.sales.log_call_dialog = function (case_name, on_done) {
	let saving = false;
	const dialog = new frappe.ui.Dialog({
		title: __("Log a Follow-up"),
		fields: [
			{
				fieldname: "result",
				fieldtype: "Link",
				label: __("Result"),
				options: "SP List Value",
				reqd: 1,
				get_query: () => ({ filters: { list_name: "Call Result", is_active: 1 } }),
			},
			{ fieldname: "note", fieldtype: "Small Text", label: __("What Was Said") },
			{
				fieldname: "next_call_at",
				fieldtype: "Datetime",
				label: __("Next Follow-up"),
				description: __("Becomes a task for whoever follows the customer up."),
			},
		],
		primary_action_label: __("Save"),
		primary_action: async (values) => {
			if (saving) return; // a second press while the recording goes up
			saving = true;
			let message;
			try {
				// saved while it still records: the last words are in the note first
				await voice.stop();
				values.note = dialog.get_value("note");
				const url = await voice.upload(case_name);
				({ message } = await frappe.call({
					method: "smart_power.sp_sales.followup.log_call",
					args: { case: case_name, ...values, voice: url },
					freeze: true,
				}));
			} finally {
				saving = false;
			}
			dialog.hide();
			if (message && message.lost) {
				sp.sales.lost_dialog(case_name, values.note, on_done);
			} else if (on_done) {
				on_done();
			}
		},
	});
	const voice = new sp.voice.Note(dialog.get_field("note"));
	dialog.on_hide = () => voice.close();
	dialog.show();
	return dialog;
};

sp.sales.lost_dialog = function (case_name, note, on_done, title) {
	const dialog = new frappe.ui.Dialog({
		title: title || __("Mark Lost"),
		fields: [
			{
				fieldname: "lost_reason",
				fieldtype: "Link",
				label: __("Lost Reason"),
				options: "SP List Value",
				reqd: 1,
				get_query: () => ({ filters: { list_name: "Lost Reason", is_active: 1 } }),
			},
			{ fieldname: "lost_note", fieldtype: "Small Text", label: __("Lost Note"), default: note },
		],
		primary_action_label: title || __("Mark Lost"),
		primary_action: async (values) => {
			await frappe.call({
				method: "smart_power.sp_sales.followup.mark_lost",
				args: { case: case_name, ...values },
				freeze: true,
			});
			dialog.hide();
		},
	});
	dialog.on_hide = () => on_done && on_done();
	dialog.show();
	return dialog;
};

// Q1 "Duplicate for Customer" (SP-64): the quote's lines into a new case for another customer,
// as its first draft version. From the quote form and the quotes list.
sp.sales.duplicate_quote = function (quotation) {
	const d = new frappe.ui.Dialog({
		title: __("Duplicate for Customer"),
		fields: [
			{
				fieldname: "customer",
				label: __("Customer"),
				fieldtype: "Link",
				options: "Customer",
				reqd: 1,
				description: __("A new case is opened for this customer with a draft copy of {0}.", [quotation]),
			},
		],
		primary_action_label: __("Duplicate for Customer"),
		primary_action: async ({ customer }) => {
			const { message } = await frappe.call({
				method: "smart_power.sp_sales.quote_list.duplicate_for_customer",
				args: { name: quotation, customer },
				freeze: true,
			});
			d.hide();
			frappe.show_alert({ message: __("Case {0} opened with draft {1}.", [message.case, message.quotation]), indicator: "green" });
			frappe.set_route("Form", "Quotation", message.quotation);
		},
	});
	d.show();
};

// "Intends to proceed" (SP-70): the option the customer took becomes the approved version, the
// admin gets a technical review task and the projects managers are told. The case is won when
// the deposit on that version is confirmed. From the follow-up board (a drop on Won) and the case.
sp.sales.intends_to_proceed = async function (case_name, on_done, title) {
	const { message: options } = await frappe.call("smart_power.sp_sales.board.won_options", { case: case_name });
	if (!options || !options.length) {
		frappe.msgprint(__("Send a quote before saying the customer will go ahead."));
		return;
	}
	const label = (q) =>
		`${q.name} · ${__("Option")} ${q.sp_option_label || "A"} · ${__("Version")} ${q.sp_version || ""} · ${format_currency(
			q.total,
			q.currency
		)}`;
	const approved = options.find((q) => q.sp_is_approved) || options[0];
	const dialog = new frappe.ui.Dialog({
		title: title || __("Intends to Proceed"),
		fields: [
			{
				fieldname: "quotation",
				fieldtype: "Select",
				label: __("The option the customer took"),
				reqd: 1,
				options: options.map((q) => ({ value: q.name, label: label(q) })),
				default: approved.name,
			},
			{ fieldname: "note", fieldtype: "Small Text", label: __("Note for the technical review") },
			{
				fieldname: "explain",
				fieldtype: "HTML",
				options: `<p class="text-muted small">${frappe.utils.escape_html(
					__("The case is won when the deposit on this version is confirmed.")
				)}</p>`,
			},
		],
		primary_action_label: title || __("Intends to Proceed"),
		primary_action: async (values) => {
			await frappe.call({
				method: "smart_power.sp_sales.board.intends_to_proceed",
				args: { case: case_name, quotation: values.quotation, note: values.note || null },
				freeze: true,
			});
			dialog.hide();
			frappe.show_alert({ message: __("The admin has a technical review task."), indicator: "green" });
			if (on_done) on_done();
		},
	});
	dialog.show();
};

// Send a quote version (SP-61, SP-63): from the quote form and the Quote Builder.
const SP_SEND_API = "smart_power.sp_quotes.quote_send";
const SP_SENT_OUTSIDE = "Sent outside";

// `already`: the customer has it, sent before from the user's own WhatsApp: only confirmed here
// (Eng. Mohamed, 26-12-2026)
sp.sales.send_quote = async function (quotation, docstatus, on_done, already) {
	const { message: opts } = await frappe.call(`${SP_SEND_API}.send_options`, { quotation });
	// a draft says how it is paid before it goes out (BUG-50): asked for here (Eng. Mohamed, 26-12-2026)
	const ask_terms = opts.payment_terms === false;
	if (ask_terms && !opts.outside && !opts.terms.length) {
		frappe.msgprint({
			title: __("Payment terms"),
			message: __("Choose the payment terms in the Quote Builder (Payment Plans step) before sending."),
			indicator: "orange",
		});
		return;
	}
	// one uploaded that the customer has: no rule stops recording it, the admin sees what they say
	const recorded = already && opts.outside;
	const had_it = __("The customer had it before it was recorded here.");
	const price_age = (!recorded && opts.price_age) || {};
	const technical = (!recorded && opts.technical) || {};
	const dialog = new frappe.ui.Dialog({
		title: already ? __("Sent to the Customer") : docstatus === 0 ? __("Send to Customer") : __("Send Again"),
		fields: [
			{
				fieldname: "print_format",
				fieldtype: "Select",
				label: __("Print Format"),
				options: opts.formats,
				default: opts.default,
				reqd: 1,
				hidden: opts.outside || already ? 1 : 0, // made outside the system: its own PDF goes
			},
			{
				fieldname: "channel",
				fieldtype: "Select",
				label: __("Channel"),
				options: opts.channels.map((c) => ({ value: c, label: __(c) })),
				default: already ? SP_SENT_OUTSIDE : "WhatsApp",
				reqd: 1,
				hidden: already ? 1 : 0,
			},
			{
				fieldname: "mobile",
				fieldtype: "Data",
				label: __("WhatsApp Number"),
				default: opts.mobile,
				description: __("Change the number, or empty it to pick the name in WhatsApp itself."),
				depends_on: "eval:doc.channel === 'WhatsApp'",
				hidden: already ? 1 : 0,
			},
			{
				fieldname: "sent_on",
				fieldtype: "Date",
				label: __("Sent On"),
				default: opts.outside ? opts.date : frappe.datetime.get_today(),
				reqd: already ? 1 : 0,
				hidden: already && opts.outside ? 0 : 1, // one made here is dated the day it is sent
			},
			...(ask_terms && opts.terms.length
				? [
						{
							fieldname: "payment_terms_template",
							fieldtype: "Select",
							label: __("Payment Terms"),
							options: ["", ...opts.terms],
							description: opts.outside
								? __("They are in the customer's PDF. Pick them here too if the contract's payments are to follow them.")
								: __("The contract's payments follow them."),
							reqd: opts.outside ? 0 : 1, // the PDF says them already (Eng. Mohamed, 26-12-2026)
						},
				  ]
				: []),
			{
				fieldname: "note",
				fieldtype: "HTML",
				options: `<p class="text-muted small">${frappe.utils.escape_html(
					already
						? __("You confirm that {0} has this quote. It is marked as sent, and this version cannot be edited afterwards.", [
								opts.customer,
						  ])
						: opts.outside
						? __("The customer gets the PDF that was uploaded with the quote. Sending freezes this version.")
						: docstatus === 0
						? __("Sending freezes this version: it cannot be edited afterwards.")
						: __("A new PDF is made and logged for this send.")
				)}</p>`,
			},
			...sp_quote_price_age_fields(price_age),
			...sp_quote_technical_fields(technical, (price_age.warn || []).length > 0),
		],
		primary_action_label: already ? `✔ ${__("I Confirm, It Was Sent")}` : __("Send"),
		primary_action: async ({ mobile, sent_on, ...values }) => {
			if (already) values.sent_on = sent_on;
			if (recorded) values.reason = had_it;
			dialog.hide();
			const { message: r } = await frappe.call({
				method: `${SP_SEND_API}.send_quote`,
				args: { quotation, ...values, reason: values.reason || null },
				freeze: true,
				freeze_message: already ? __("Saving the quote…") : __("Making the PDF…"),
			});
			(r.warnings || []).forEach((w) => frappe.show_alert({ message: w, indicator: "orange" }, 10)); // sp-allow-number: seconds on screen
			frappe.show_alert({ message: __("Quote sent"), indicator: "green" });
			await sp_quote_share({ ...r, mobile }, values.channel, quotation);
			if (on_done) on_done();
		},
	});
	dialog.show();
	// it went out before: why it did needs no typing
	if (already && dialog.fields_dict.reason) {
		dialog.set_value("reason", had_it);
	}
	// a stale price of a Block category: the quote is not sent until the price is updated
	if ((price_age.block || []).length) dialog.get_primary_btn().prop("disabled", true);
	// a technical rule at Block: only the admin can pass it, with a reason (SP-169)
	if ((technical.block || []).length && !technical.can_override) {
		dialog.get_primary_btn().prop("disabled", true);
	}
};

// technical rules at send (SP-169): a red banner at Block, an orange one at Warn
function sp_quote_technical_fields(technical, has_reason) {
	const esc = frappe.utils.escape_html;
	const banner = (name, kind, rows) => ({
		fieldname: name,
		fieldtype: "HTML",
		options: `<div class="alert alert-${kind} small">${rows.map(esc).join("<br>")}</div>`,
	});
	const fields = [];
	const blocked = technical.block || [];
	if (blocked.length) {
		fields.push(banner("technical_block", "danger", blocked));
		if (technical.can_override && !has_reason) {
			fields.push({ fieldname: "reason", fieldtype: "Small Text", label: __("Reason for overriding"), reqd: 1 });
		}
	}
	if ((technical.warn || []).length) fields.push(banner("technical_warn", "warning", technical.warn));
	return fields;
}

// stale prices at send (SP-63): a red banner naming them at Block, a reason at Warn
function sp_quote_price_age_fields(price_age) {
	const esc = frappe.utils.escape_html;
	const names = (rows) =>
		rows
			.map(
				(r) =>
					`${r.item_name} (${__("price of {0}, limit {1} days", [
						frappe.datetime.str_to_user(r.price_date),
						r.max_days,
					])})`
			)
			.join(", ");
	if ((price_age.block || []).length) {
		return [
			{
				fieldname: "price_block",
				fieldtype: "HTML",
				options: `<div class="alert alert-danger small">${esc(
					__("Send is stopped: update these prices first: {0}", [names(price_age.block)])
				)}</div>`,
			},
		];
	}
	if ((price_age.warn || []).length) {
		return [
			{
				fieldname: "price_warn",
				fieldtype: "HTML",
				options: `<div class="alert alert-warning small">${esc(
					__("Old prices on this quote: {0}", [names(price_age.warn)])
				)}</div>`,
			},
			{
				fieldname: "reason",
				fieldtype: "Small Text",
				label: __("Reason to send with old prices"),
				reqd: 1,
				description: __("Listed for the admin with the quote."),
			},
		];
	}
	return [];
}

async function sp_quote_share(r, channel, quotation) {
	if (channel === SP_SENT_OUTSIDE) return; // the customer has it already: only recorded
	const blob = await (await fetch(r.file_url, { credentials: "same-origin" })).blob();
	const file = new File([blob], r.file_name, { type: "application/pdf" });
	// a phone: share the PDF straight to WhatsApp (or any app the user picks)
	if (channel === "WhatsApp" && sp.on_phone() && navigator.canShare && navigator.canShare({ files: [file] })) {
		try {
			await navigator.share({ files: [file], title: quotation });
			return;
		} catch (e) {
			// the user closed the share sheet: fall back to the download below
		}
	}
	// a computer: a message with its link on the customer's number, or the PDF attached by hand
	if (channel === "WhatsApp") return sp.send_by_whatsapp(file, r.mobile, r.file_url);
	const link = document.createElement("a");
	link.href = URL.createObjectURL(blob);
	link.download = r.file_name;
	link.click();
}

// Whatever opens a customer's request opens the customer's file in «عروض الأسعار» (Eng. Mohamed,
// 28-12-2026: no request screen). `instead`: in place of the request's form, which is then not in the
// way back. A user without that page keeps the form. Returns whether the file opened.
sp.sales.open_case = function (case_name, instead) {
	if (!(frappe.boot.page_info || {})["sp-quotes-register"]) {
		if (!instead) frappe.set_route("Form", "SP Case", case_name);
		return false;
	}
	if (instead) frappe.route_flags.replace_route = true;
	frappe.set_route("sp-quotes-register", "case", case_name);
	return true;
};

// The questions of a kind of station as form fields: the new request's, and the change of its data.
sp.sales.request_fields = function (fields, loads) {
	const label = (f) => (frappe.boot.lang === "ar" && f.label_ar ? f.label_ar : __(f.label || f.fieldname));
	const column = (fieldname, fieldtype, text, more) => ({ fieldname, fieldtype, label: text, in_list_view: 1, ...more });
	return fields.map((f) =>
		f.fieldtype === "Load Table"
			? {
					fieldname: "loads",
					fieldtype: "Table",
					label: label(f),
					reqd: f.reqd,
					in_place_edit: true,
					data: loads || [],
					fields: [
						column("device", "Data", __("Device"), { reqd: 1 }),
						column("qty", "Int", __("Qty"), { default: 1 }),
						column("watts", "Float", __("Watts")),
						column("day_hours", "Float", __("Day Hours")),
						column("night_hours", "Float", __("Night Hours")),
					],
			  }
			: {
					fieldname: f.fieldname,
					fieldtype: f.fieldtype,
					options: f.options,
					// required unless another field is filled: the pump power, when the flow is given
					reqd: f.reqd && !f.reqd_unless ? 1 : 0,
					mandatory_depends_on: f.reqd && f.reqd_unless ? `eval:!doc.${f.reqd_unless}` : undefined,
					label: label(f),
			  }
	);
};

// The owner changes only with a reason, kept in the owner history (SP-46; the admin).
sp.sales.reassign = function (case_name, on_done) {
	const dialog = new frappe.ui.Dialog({
		title: __("Reassign"),
		fields: [
			{
				fieldname: "owner_field",
				fieldtype: "Select",
				label: __("Owner"),
				reqd: 1,
				default: "follow_up_owner",
				options: [
					{ value: "follow_up_owner", label: __("Follow-up Owner") },
					{ value: "quote_creator", label: __("Quote Creator") },
					{ value: "requested_by", label: __("Requested By") },
				],
			},
			{ fieldname: "to_user", fieldtype: "Link", label: __("To"), options: "User" },
			{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
		],
		primary_action_label: __("Reassign"),
		primary_action: async (values) => {
			await frappe.call({
				method: "smart_power.sp_sales.case.reassign",
				args: { case: case_name, ...values },
				freeze: true,
			});
			dialog.hide();
			on_done();
		},
	});
	dialog.show();
};

// F5 Hand over (SP-69): the follow-up owner gives the customer to a colleague at once, no approval. The
// open call tasks and the board card move with it; the admin uses Reassign instead.
sp.sales.hand_over = async function (case_name, on_done) {
	const { message: opts } = await frappe.call("smart_power.sp_sales.followup.hand_over_options", { case: case_name });
	if (!opts.allowed) return;
	const dialog = new frappe.ui.Dialog({
		title: __("Hand over"),
		fields: [
			{ fieldname: "to_user", fieldtype: "Select", label: __("To"), reqd: 1, options: opts.users },
			{ fieldname: "note", fieldtype: "Small Text", label: __("Note") },
		],
		primary_action_label: __("Hand over"),
		primary_action: async (values) => {
			await frappe.call({
				method: "smart_power.sp_sales.followup.hand_over",
				args: { case: case_name, ...values },
				freeze: true,
			});
			dialog.hide();
			frappe.show_alert({ message: __("The case is handed over."), indicator: "green" });
			on_done();
		},
	});
	dialog.show();
};

// The contract (Sales Order) and the station, made once from the approved version (SP-74).
sp.sales.make_contract = function (case_name, version) {
	frappe.confirm(__("Make the contract (Sales Order) and the station from the approved version {0}?", [version]), async () => {
		const { message: result } = await frappe.call({
			method: "smart_power.sp_stations.contract.make_contract",
			args: { case: case_name },
			freeze: true,
		});
		frappe.set_route("Form", "Sales Order", result.sales_order);
	});
};
