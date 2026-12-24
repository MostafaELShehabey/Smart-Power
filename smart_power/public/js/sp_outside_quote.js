// «رفع عرض من بره السيستم» (Eng. Mohamed, 24-12-2026): a quote made outside, from its price analysis
// sheet and the customer's PDF (smart_power.sp_quotes.outside_quote). The same window from the quotes
// list and from «عروض الأسعار» in the database: pick the two files, look over what was read, then the
// draft is made. Nothing is saved before that.
//
//     sp.outside_quote.allowed()   whether the user adds one
//     sp.outside_quote.open()      the window
frappe.provide("sp.outside_quote");

(function () {
	const API = "smart_power.sp_quotes.outside_quote";
	const ROLES = ["SP Quote Creator", "SP Admin"];
	const SHEET = ".xlsx,.xlsm";
	const PDF = ".pdf";
	const NEW = "";
	const esc = (v) => frappe.utils.escape_html(String(v ?? ""));
	const money = (v) => format_number(v, null, 0);
	const num = (v) => flt(v).toLocaleString("en-US", { maximumFractionDigits: 3 }); // sp-allow-number: decimals

	sp.outside_quote.allowed = () => ROLES.some((r) => frappe.user.has_role(r));

	sp.outside_quote.open = function () {
		const dialog = new frappe.ui.Dialog({
			title: __("Add a Quote Made Outside"),
			fields: [{ fieldname: "files", fieldtype: "HTML" }],
			primary_action_label: __("Read the Sheet"),
			primary_action: async () => {
				const [sheet, pdf] = ["sheet", "pdf"].map((n) => dialog.$wrapper.find(`input[name=${n}]`)[0].files[0]);
				if (!sheet || !pdf) {
					frappe.msgprint(__("Pick the Excel sheet and the customer's PDF."));
					return;
				}
				dialog.disable_primary_action();
				try {
					const urls = { sheet: await upload(sheet), pdf: await upload(pdf) };
					const { message } = await frappe.call({
						method: `${API}.read`,
						args: urls,
						freeze: true,
						freeze_message: __("Reading the sheet…"),
					});
					dialog.hide();
					review(urls, message);
				} catch (e) {
					// a refused call has shown its own message; an upload that failed has not
					if (e instanceof Error) frappe.msgprint(esc(e.message));
				} finally {
					dialog.enable_primary_action();
				}
			},
		});
		// a button of our own: the browser's says «Choose File» in its own language
		const row = (name, label, accept) => `<div class="form-group"><div>${label}</div>
			<label class="btn btn-default btn-sm">📎 ${__("Pick the File")}
				<input type="file" name="${name}" accept="${accept}" style="display: none"></label>
			<span class="small" data-picked="${name}"></span></div>`;
		dialog.fields_dict.files.$wrapper.html(
			row("sheet", __("The price analysis sheet (Excel)"), SHEET) +
				row("pdf", __("The customer's quote (PDF)"), PDF) +
				`<p class="text-muted small">${__("Nothing is saved until you look over what was read.")}</p>`
		);
		dialog.$wrapper.find("input[type=file]").on("change", function () {
			dialog.$wrapper.find(`[data-picked=${this.name}]`).text(this.files[0] ? this.files[0].name : "");
		});
		dialog.show();
	};

	async function upload(file) {
		const form = new FormData();
		form.append("file", file, file.name);
		form.append("is_private", 1);
		const answer = await fetch("/api/method/upload_file", {
			method: "POST",
			headers: { "X-Frappe-CSRF-Token": frappe.csrf_token, Accept: "application/json" },
			body: form,
		});
		const said = await answer.json().catch(() => ({}));
		if (!answer.ok || !said.message) throw new Error(__("{0} was not uploaded. Try again.", [file.name]));
		return said.message.file_url;
	}

	// what was read: the customer, the lines and the total, to complete and confirm
	function review(urls, found) {
		const state = { table: null, customer: null, lines: [], alternatives: [], asked: 0 };
		const pick = (rows, blank) => [...(blank ? [{ value: "", label: blank }] : []), ...rows];
		const dialog = new frappe.ui.Dialog({
			title: __("Look Over the Quote"),
			size: "extra-large",
			fields: [
				{
					fieldname: "choice",
					fieldtype: "Select",
					label: __("The sheet has more than one price analysis: which one is this quote?"),
					options: found.choices.map((c) => ({
						value: String(c.index),
						label: `${c.sheet}: ${money(c.quote_total)}${c.in_pdf ? ` (${__("the total in the PDF")})` : ""}`,
					})),
					default: String(found.choices[0].index),
					hidden: found.choices.length === 1 ? 1 : 0,
					change: () => show_table(),
				},
				{ fieldname: "warnings", fieldtype: "HTML" },
				{ fieldtype: "Section Break", label: __("Customer") },
				{ fieldname: "mobile", fieldtype: "Data", label: __("Mobile"), reqd: 1, change: () => find_customer() },
				{ fieldname: "customer_name", fieldtype: "Data", label: __("Customer Name"), reqd: 1 },
				{ fieldname: "location", fieldtype: "Data", label: __("Location") },
				{ fieldtype: "Column Break" },
				{ fieldname: "case", fieldtype: "Select", label: __("Where the quote goes"), change: () => show_case() },
				{
					fieldname: "follow_up_owner",
					fieldtype: "Select",
					label: __("Follow-up Owner"),
					options: pick(found.team.map((u) => ({ value: u.name, label: u.full_name })), " "),
				},
				{
					fieldname: "channel",
					fieldtype: "Select",
					label: __("How the customer came"),
					options: found.channels.map((c) => ({ value: c, label: __(c) })),
					default: found.channels[0],
				},
				{ fieldname: "customer_note", fieldtype: "HTML" },
				{ fieldtype: "Section Break", label: __("Quote") },
				{
					fieldname: "system_type",
					fieldtype: "Select",
					label: __("System Type"),
					options: pick(found.system_types, " "),
					default: found.system_type || "",
				},
				{
					fieldname: "scope",
					fieldtype: "Select",
					label: __("Scope"),
					options: found.scopes.map((s) => ({ value: s, label: __(s) })),
					default: found.scope,
				},
				{ fieldtype: "Column Break" },
				{ fieldname: "date", fieldtype: "Date", label: __("The quote's date"), reqd: 1 },
				{
					fieldname: "payment_terms_template",
					fieldtype: "Select",
					label: __("Payment Terms"),
					options: pick(found.payment_terms.map((t) => ({ value: t, label: t })), " "),
					description: __("Needed before the quote is sent."),
				},
				{ fieldtype: "Column Break" },
				{
					fieldname: "total",
					fieldtype: "Float",
					label: __("The total in the customer's PDF"),
					reqd: 1,
					change: () => show_warnings(),
				},
				{
					fieldname: "confirmed",
					fieldtype: "Check",
					label: __("I checked the total against the PDF and it is right"),
				},
				{ fieldtype: "Section Break", label: __("The sheet's lines") },
				{ fieldname: "lines", fieldtype: "HTML" },
			],
			primary_action_label: __("Save as a Draft"),
			primary_action: async (values) => {
				if (!values.case && !values.system_type) return frappe.msgprint(__("Choose the system type first."));
				if (!values.case && !values.follow_up_owner) return frappe.msgprint(__("Choose who follows the customer up."));
				if (must_confirm() && !values.confirmed) {
					return frappe.msgprint(__("Check the quote's total against the customer's PDF, then confirm it."));
				}
				const items = (controls) =>
					Object.fromEntries(controls.map((c, i) => [i, c.get_value()]).filter(([, item]) => item));
				dialog.disable_primary_action();
				try {
					const { message } = await frappe.call({
						method: `${API}.create`,
						args: {
							...urls,
							data: {
								...values,
								choice: state.table.index,
								items: items(state.lines),
								alternative_items: items(state.alternatives),
							},
						},
						freeze: true,
						freeze_message: __("Saving the quote…"),
					});
					dialog.hide();
					frappe.show_alert({
						message: __("Quote {0} saved as a draft: {1}", [message.quotation, money(message.total)]),
						indicator: "green",
					});
					frappe.set_route("Form", "Quotation", message.quotation);
				} finally {
					dialog.enable_primary_action();
				}
			},
		});

		function show_table() {
			state.table = found.choices.find((c) => String(c.index) === dialog.get_value("choice")) || found.choices[0];
			const { header } = state.table;
			dialog.set_values({
				customer_name: header.customer_name,
				mobile: header.mobile,
				location: header.location,
				date: header.date || frappe.datetime.get_today(),
				total: state.table.quote_total,
				confirmed: 0,
			});
			draw_lines();
			show_warnings();
			find_customer();
		}

		function draw_lines() {
			const t = state.table;
			const $box = dialog.fields_dict.lines.$wrapper.empty();
			const draw = (rows, title) => {
				if (!rows.length) return [];
				if (title) $(`<h5></h5>`).text(title).appendTo($box);
				const $table = $(`<table class="table table-bordered table-sm"><thead><tr>
					<th>${__("Line in the sheet")}</th><th>${__("Item in the price list")}</th><th>${__("Quantity")}</th>
					<th>${__("Cost")}</th><th>${__("Price")}</th><th>${__("Total")}</th></tr></thead><tbody></tbody></table>`);
				$table.appendTo($("<div class='table-responsive'></div>").appendTo($box));
				return rows.map((line) => {
					const $row = $(`<tr><td></td><td style="min-width: 260px"></td><td>${num(line.qty)}</td>
						<td>${num(line.cost)}</td><td>${num(line.rate)}</td><td>${money(line.amount)}</td></tr>`);
					$row.children().first().text(line.item_name);
					const $cell = $row.children().eq(1);
					const control = frappe.ui.form.make_control({
						parent: $cell,
						df: { fieldtype: "Link", options: "Item", fieldname: "item", placeholder: __("Not in the price list") },
						only_input: true,
						render_input: true,
					});
					if (line.item_code) control.set_value(line.item_code);
					else $row.css("background", "var(--yellow-50, #fffbe6)");
					line.closest.forEach((code) =>
						$(`<a class="small d-block" href="#"></a>`)
							.text(`↩ ${found.item_names[code] || code}`)
							.attr("title", __("Choose this item"))
							.on("click", (e) => {
								e.preventDefault();
								control.set_value(code);
							})
							.appendTo($cell)
					);
					$row.appendTo($table.find("tbody"));
					return control;
				});
			};
			state.lines = draw(t.lines);
			state.alternatives = draw(t.alternatives, __("Alternatives: on the quote, outside its total"));
			$(`<p class="text-muted"></p>`)
				.text(__("Cost {0}, lines' total {1}.", [money(t.cost), money(t.total)]))
				.appendTo($box);
		}

		function show_warnings() {
			const t = state.table;
			if (!t) return;
			const total = flt(dialog.get_value("total"));
			const near = found.near;
			const said = [];
			if (Math.abs(total - t.total) > near) {
				said.push(
					__("The lines of the sheet make {0} and the total is {1}: the difference is {2}. Check that every line was read.", [ // sp-allow-number: placeholders
						money(t.total),
						money(total),
						money(total - t.total),
					])
				);
			}
			if (t.broken.length) {
				said.push(__("These lines have an error instead of a number in the sheet, and were not read: {0}. Fix them in Excel and upload it again.", [t.broken.join("، ")]));
			}
			if (t.in_pdf === false) said.push(__("This total was not found in the PDF: is it the same quote?"));
			if (t.in_pdf === null) said.push(__("The PDF's text cannot be read, so the total was not compared with it."));
			const loose = t.lines.filter((l) => !l.item_code).length;
			if (loose) said.push(__("{0} lines are not in the price list by the same name: pick their item, or leave them as written.", [loose]));
			dialog.fields_dict.warnings.$wrapper.html(
				said.map((s) => `<div class="alert alert-warning small">${esc(s)}</div>`).join("")
			);
			dialog.set_df_property("confirmed", "hidden", must_confirm() ? 0 : 1);
		}

		// the sheet, its lines and the PDF do not all say the total that is written
		function must_confirm() {
			const t = state.table;
			const typed = Math.abs(flt(dialog.get_value("total")) - t.quote_total) > found.near;
			return t.differs || t.in_pdf === false || typed;
		}

		async function find_customer() {
			const mobile = dialog.get_value("mobile") || "";
			const asked = ++state.asked;
			let known = { cases: [], others: 0 };
			if (mobile) known = (await frappe.call({ method: `${API}.customer_of`, args: { mobile } })).message;
			if (asked !== state.asked) return; // another mobile was typed meanwhile
			state.customer = known;
			dialog.set_df_property(
				"case",
				"options",
				pick(
					known.cases.map((c) => ({
						value: c.name,
						label: c.total
							? __("A new version of {0} ({1})", [c.name, money(c.total)])
							: __("On the open request {0}", [c.name]),
					})),
					__("A new request")
				)
			);
			dialog.set_value("case", NEW);
			if (known.customer) dialog.set_value("customer_name", known.customer_name);
			dialog.set_df_property("customer_name", "read_only", known.customer ? 1 : 0);
			dialog.set_value("follow_up_owner", known.owner || "");
			dialog.set_df_property("follow_up_owner", "read_only", known.owner && !frappe.user.has_role("SP Admin") ? 1 : 0);
			const said = [];
			if (!mobile) said.push(__("The sheet has no mobile: write it."));
			else if (!known.valid) said.push(__("This is not a valid Egyptian mobile."));
			else if (known.customer) said.push(__("This customer is already on the system."));
			else said.push(__("A new customer: they are added with the quote."));
			if (known.cases.length) said.push(__("They have an open request: for a change to the same quote, choose it."));
			if (known.others) said.push(__("They have {0} open requests with a colleague.", [known.others]));
			dialog.fields_dict.customer_note.$wrapper.html(`<p class="text-muted small">${said.map(esc).join("<br>")}</p>`);
			show_case();
		}

		// a new version keeps its request's own data
		function show_case() {
			const on_case = !!dialog.get_value("case");
			["follow_up_owner", "channel", "system_type", "location"].forEach((f) =>
				dialog.set_df_property(f, "hidden", on_case ? 1 : 0)
			);
		}

		dialog.show();
		show_table();
	}
})();
