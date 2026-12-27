// «رفع عرض من بره السيستم» (Eng. Mohamed, 24-12-2026): a quote made outside, from its price analysis
// sheet and the customer's PDF (smart_power.sp_quotes.outside_quote). The same window from the quotes
// list and from «عروض الأسعار» in the database: pick the customer's folder of the device, whole (what is
// used most; Eng. Mohamed, 26-12-2026), or the two files alone; look over what was read, then the draft is
// made. Nothing is saved before that. The rest of the folder goes to the customer's folder after it.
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
	const REGISTER = "sp-quotes-register";
	const SKIPPED = /^(desktop\.ini|thumbs\.db|\.ds_store)$|^~\$/i; // the system's own files, never uploaded
	const AT_ONCE = 3; // sp-allow-number: files uploaded together
	const ANALYSIS = /تحليل/;
	const OFFER = /عرض|مقايسة/;
	const NOT_OFFER = /تحليل|كتالوج|قواعد|شهاد|datasheet|data sheet|catalog|curve/i;
	const esc = (v) => frappe.utils.escape_html(String(v ?? ""));
	const money = (v) => format_number(v, null, 0);
	const num = (v) => flt(v).toLocaleString("en-US", { maximumFractionDigits: 3 }); // sp-allow-number: decimals

	sp.outside_quote.allowed = () => ROLES.some((r) => frappe.user.has_role(r));

	const ends = (file, types) => types.split(",").some((type) => file.name.toLowerCase().endsWith(type));
	// a file of a folder by its place in it: «صور الموقع/1.jpg»
	const place = (file) => (file.webkitRelativePath || file.name).split("/").slice(file.webkitRelativePath ? 1 : 0).join("/");
	// «تحليل سعر أحمد - …» and «عرض سعر أحمد - …» are of one quote: the same name after its first words
	const quote_name = (file) =>
		file.name
			.replace(/\.[^.]+$/, "")
			.replace(/^\s*(مقايسة و)?(تحليل|عرض)\s+(ال)?سعر\s*-?\s*/, "")
			.trim();

	// the folder's sheets or PDFs, the likeliest first: named as one, not deep in the folder, the newest
	function likeliest(files, score) {
		const at = (file) => score(file) * 10 - place(file).split("/").length; // sp-allow-number: the name counts more than the depth
		return [...files].sort((a, b) => at(b) - at(a) || b.lastModified - a.lastModified);
	}
	const sheets_of = (files) => likeliest(files.filter((f) => ends(f, SHEET)), (f) => (ANALYSIS.test(f.name) ? 1 : 0));
	const pdfs_of = (files, sheet) =>
		likeliest(files.filter((f) => ends(f, PDF)), (f) => {
			if (NOT_OFFER.test(f.name)) return -1;
			const same = sheet && quote_name(sheet) === quote_name(f);
			return (OFFER.test(f.name) ? 1 : 0) + (same ? 1 : 0);
		});

	sp.outside_quote.open = function () {
		const picked = { sheet: null, pdf: null, name: "", files: [], ticks: {} };
		const dialog = new frappe.ui.Dialog({
			title: __("Add a Quote Made Outside"),
			fields: [{ fieldname: "files", fieldtype: "HTML" }],
			primary_action_label: __("Read the Sheet"),
			primary_action: async () => {
				const { sheet, pdf } = picked;
				if (!sheet || !pdf) {
					frappe.msgprint(__("Pick the Excel sheet and the customer's PDF."));
					return;
				}
				const rest = $box
					.find("[data-file]:checked")
					.toArray()
					.map((box) => picked.files[cint(box.dataset.file)]);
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
					review(urls, message, { name: picked.name, rest });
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
			<bdi class="small" data-picked="${name}"></bdi></div>`;
		const $box = dialog.fields_dict.files.$wrapper;
		$box.html(
			`<div class="frappe-card p-3 mb-3" style="border: 2px solid #f2a23a">
				<div class="mb-2"><b>${__("The customer's folder, whole")}</b></div>
				<label class="btn btn-primary">📁 ${__("Pick the Customer's Folder")}
					<input type="file" name="folder" webkitdirectory multiple style="display: none"></label>
				<div data-folder></div>
			</div>
			<div class="mb-2"><b>${__("Or the two files only")}</b></div>` +
				row("sheet", __("The price analysis sheet (Excel)"), SHEET) +
				row("pdf", __("The customer's quote (PDF)"), PDF) +
				`<p class="text-muted small">${__("Nothing is saved until you look over what was read.")}</p>`
		);
		const show_picked = () =>
			["sheet", "pdf"].forEach((n) => $box.find(`[data-picked=${n}]`).text(picked[n] ? picked[n].name : ""));

		$box.find("input[name=sheet], input[name=pdf]").on("change", function () {
			if (!this.files[0]) return;
			picked[this.name] = this.files[0];
			show_picked();
			draw_folder();
		});
		$box.find("input[name=folder]").on("change", function () {
			const files = Array.from(this.files).filter((f) => !SKIPPED.test(f.name));
			if (!files.length) return;
			picked.name = files[0].webkitRelativePath.split("/")[0];
			picked.files = files;
			picked.ticks = {}; // what the user ticked or not, kept when another sheet is chosen
			picked.sheet = sheets_of(files)[0] || null;
			picked.pdf = pdfs_of(files, picked.sheet)[0] || null;
			show_picked();
			draw_folder();
			this.value = ""; // the same folder may be picked again, after a file is put in it
		});

		// what is in the folder: which sheet and which PDF the quote is, and the rest that goes with it
		function draw_folder() {
			const $folder = $box.find("[data-folder]").empty();
			if (!picked.files.length) return;
			$(`<div class="mt-2"></div>`)
				.append(document.createTextNode("📁 "), $("<bdi></bdi>").text(picked.name))
				.append(document.createTextNode(` (${__("{0} files", [picked.files.length])})`))
				.appendTo($folder);
			const which = (name, label, files, none) => {
				$(`<div class="mt-2"></div>`).text(label).appendTo($folder);
				if (!files.length) {
					$(`<div class="text-danger small"></div>`).text(none).appendTo($folder);
					return;
				}
				const $select = $(`<select class="form-control"></select>`).appendTo($folder);
				if (!files.includes(picked[name])) $("<option value=''></option>").appendTo($select);
				files.forEach((f, i) => $("<option></option>").val(String(i)).text(place(f)).appendTo($select));
				$select.val(files.includes(picked[name]) ? String(files.indexOf(picked[name])) : "");
				$select.on("change", () => {
					picked[name] = files[$select.val()] || null;
					show_picked();
					draw_folder();
				});
			};
			const pick_below = __("It is not in the folder: pick it below.");
			which("sheet", __("The price analysis sheet (Excel)"), sheets_of(picked.files), pick_below);
			which("pdf", __("The customer's quote (PDF)"), pdfs_of(picked.files, picked.sheet), pick_below);
			const rest = picked.files.map((f, i) => [f, i]).filter(([f]) => f !== picked.sheet && f !== picked.pdf);
			if (!rest.length) return;
			$(`<div class="mt-3"></div>`).text(__("Uploaded with the quote to the customer's file:")).appendTo($folder);
			const $list = $(`<div class="border rounded p-2" style="max-height: 200px; overflow-y: auto"></div>`).appendTo($folder);
			const max = frappe.boot.max_file_size;
			rest.forEach(([file, i]) => {
				const large = max && file.size > max;
				// a PDF of the analysis shows the cost to whoever opens the PDFs: only if it is chosen
				const cost = ends(file, PDF) && ANALYSIS.test(file.name);
				const $line = $(`<label class="d-block small mb-1"><input type="checkbox" data-file="${i}"> <bdi></bdi></label>`);
				$line.find("bdi").text(place(file));
				$line
					.find("input")
					.prop({ checked: picked.ticks[i] ?? (!large && !cost), disabled: large })
					.on("change", (e) => (picked.ticks[i] = e.target.checked));
				const note = large ? __("Too large for the server") : cost ? __("It has the cost: whoever opens the customer's PDFs would see it") : "";
				if (note) $(`<span class="text-danger"></span>`).text(` - ${note}`).appendTo($line);
				$list.append($line);
			});
		}
		dialog.show();
	};

	// the rest of the customer's folder, to their file; a file of a folder in it is named with that folder's
	// name. One that is refused does not stop the others: they are said at the end
	async function upload_rest(quotation, files) {
		const failed = [];
		let done = 0;
		let next = 0;
		let adding = Promise.resolve(); // put in the folder one after the other
		const title = __("Uploading the Customer's Folder");
		const one = async (file) => {
			const url = await upload(file, place(file).split("/").join(" - "));
			const args = {
				name: quotation,
				file_urls: JSON.stringify([url]),
				doc_date: frappe.datetime.obj_to_str(new Date(file.lastModified)),
			};
			const add = () => frappe.call({ method: "smart_power.sp_sales.quotes_register.add_files", args });
			const added = adding.then(add);
			adding = added.catch(() => {});
			await added;
		};
		const worker = async () => {
			while (next < files.length) {
				const file = files[next++];
				try {
					await one(file);
				} catch {
					failed.push(place(file));
				}
				done += 1;
				frappe.show_progress(title, done, files.length, __("{0} of {1} files. Keep the page open.", [done, files.length]));
			}
		};
		frappe.show_progress(title, 0, files.length, __("{0} of {1} files. Keep the page open.", [0, files.length]));
		await Promise.all(Array.from({ length: AT_ONCE }, worker));
		frappe.hide_progress();
		sp.outside_quote.just_saved = quotation;
		$(document).trigger("sp_quote_files", [quotation]);
		if (!failed.length) {
			frappe.show_alert({ message: __("The customer's folder was uploaded: {0} files", [files.length]), indicator: "green" });
			return;
		}
		frappe.msgprint({
			title: __("Files of the folder that were not uploaded"),
			indicator: "orange",
			message: `<p>${__("The quote is saved. Add these from «Add Files» in the customer's file:")}</p><ul>${failed
				.map((name) => `<li><bdi>${esc(name)}</bdi></li>`)
				.join("")}</ul>`,
		});
	}

	async function upload(file, name = file.name) {
		const form = new FormData();
		form.append("file", file, name);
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
	function review(urls, found, folder) {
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
					description: __("They are in the customer's PDF. Pick them here too if the contract's payments are to follow them."),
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
			primary_action_label: __("Save the Quote"),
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
						message: __("Quote {0} is saved and ready to send: {1}", [message.quotation, money(message.total)]),
						indicator: "green",
					});
					// the customer's file, where it is sent from: it asks whether the customer has the quote
					// already, once the folder is uploaded
					if (!folder.rest.length) sp.outside_quote.just_saved = message.quotation;
					if ((frappe.boot.page_info || {})[REGISTER]) frappe.set_route(REGISTER, "quote", message.quotation);
					else frappe.set_route("Form", "Quotation", message.quotation);
					if (folder.rest.length) upload_rest(message.quotation, folder.rest);
				} finally {
					dialog.enable_primary_action();
				}
			},
		});

		function show_table() {
			state.table = found.choices.find((c) => String(c.index) === dialog.get_value("choice")) || found.choices[0];
			const { header } = state.table;
			dialog.set_values({
				customer_name: header.customer_name || folder.name,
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
