// «ملف الموردين» (Eng. Mohamed, 1-1-2027): one screen for the suppliers, as their folders on his computer. A
// year, the companies in it, and in each company two things: its statement, line by line as the company's own
// sheet, and its orders with their photos. An order made on the computer is uploaded, takes a number, and
// enters the statement once its goods are confirmed as supplied (smart_power.sp_finance.supplier_file,
// smart_power.sp_stock.supply_orders).
//
//     sp-suppliers                          this year's companies
//     sp-suppliers/<year>                   a year's
//     sp-suppliers/<year>/<supplier>        a company's file; /orders opens its orders
const SP_SU = "sp-suppliers";
const SP_SU_API = "smart_power.sp_finance.supplier_file";
const SP_SU_ORDERS = "smart_power.sp_stock.supply_orders";
const SP_SU_PAY = "smart_power.sp_finance.supplier_payment";
const SP_SU_WAITING = "Not Supplied Yet";
const SP_SU_HALF = 0.5; // sp-allow-number: less than half a pound is a rounding
const SP_SU_EMPTY_ROWS = 3; // sp-allow-number: the lines a new table of items opens with
const SP_SU_COLOURS = {
	"Not Supplied Yet": "orange",
	Supplied: "green",
	Draft: "gray",
	Sent: "blue",
	"Partly received": "orange",
	Received: "green",
	Closed: "gray",
};
// [kind, what its part is called, its button]
const SP_SU_FILES = [
	["Supply Order", "The Order", "📎"],
	["Loading Photo", "Photos of the Loading", "📷"],
	["Store Receipt", "The Store's Receipt", "📥"],
	["Supplier Invoice", "The Supplier's Invoice", "🧾"],
	["Other File", "Other Files", "📁"],
];
const SP_SU_IMAGE = /^(jpe?g|png|gif|webp|bmp)$/;
const SP_SU_SHEET = /\.xls[xm]$/i;

frappe.pages[SP_SU].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Suppliers File"), single_column: true });
	wrapper.sp_suppliers = new SPSuppliers(page);
};

frappe.pages[SP_SU].on_page_show = function (wrapper) {
	if (wrapper.sp_suppliers) wrapper.sp_suppliers.show();
};

class SPSuppliers {
	constructor(page) {
		this.page = page;
		this.search = "";
		this.open = new Set(); // the orders opened on the screen stay open when it is drawn again
		$(`<style>
			.sp-su-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 12px 0; }
			.sp-su-bar .btn { font-weight: bold; }
			.sp-su-bar .btn.btn-default.active { background: #1f4678; color: #fff; }
			.sp-su-tabs .btn { font-size: 16px; padding: 8px 22px; }
			.sp-su-box { border: 1px solid var(--border-color); border-radius: 8px; margin-bottom: 14px; overflow-x: auto; }
			.sp-su-head { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; padding: 10px 16px; font-weight: bold;
				color: #1f4678; background: var(--subtle-fg); border-inline-start: 4px solid #f2a23a; }
			.sp-su-head.sp-su-press { cursor: pointer; }
			.sp-su-head .sp-su-end { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-inline-start: auto; }
			.sp-su table { margin: 0; }
			.sp-su table th { white-space: nowrap; }
			.sp-su table td { vertical-align: middle; }
			.sp-su table tfoot td { font-weight: bold; background: var(--subtle-fg); }
			.sp-su .sp-su-what { min-width: 220px; }
			.sp-su-row { cursor: pointer; }
			.sp-su .indicator-pill { white-space: nowrap; }
			.sp-su-small { color: var(--text-muted); font-size: 12px; font-weight: normal; }
			.sp-su-sums { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 10px; margin: 12px 0; }
			.sp-su-sums > div { border: 1px solid var(--border-color); border-radius: 8px; padding: 12px 16px; }
			.sp-su-sums span { color: var(--text-muted); font-weight: bold; }
			.sp-su-sums b { display: block; font-size: 24px; line-height: normal; color: #1f4678; }
			.sp-su .sp-su-owed, .sp-su-sums b.sp-su-owed { color: #c0392b; }
			.sp-su .sp-su-paid, .sp-su-sums b.sp-su-paid { color: #1e7e34; }
			.sp-su tr.sp-su-less td { background: var(--bg-orange); }
			.sp-su-in { padding: 10px 16px; }
			.sp-su-part { display: flex; align-items: center; gap: 10px; font-weight: bold; color: #1f4678; margin: 12px 0 6px; }
			.sp-su-photos { display: flex; flex-wrap: wrap; gap: 8px; }
			.sp-su-photos > div { position: relative; width: 104px; }
			.sp-su-photos .sp-su-open { width: 104px; height: 78px; padding: 0; border: 1px solid var(--border-color); border-radius: 6px;
				overflow: hidden; background: var(--subtle-fg); font-size: 26px; }
			.sp-su-photos img { width: 100%; height: 100%; object-fit: cover; pointer-events: none; }
			.sp-su-photos .sp-su-off { position: absolute; top: 2px; inset-inline-end: 2px; padding: 0 6px; }
			.sp-su-photos small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
			.sp-su-items input { min-width: 70px; }
			.sp-su-items td:first-child input { min-width: 240px; }
			.sp-su-items td { padding: 3px !important; }
		</style>`).appendTo(page.main);
		this.$body = $(`<div class="sp-su"></div>`).appendTo(page.main);
	}

	show() {
		const [, year, supplier, tab] = frappe.get_route();
		if (supplier) return this.show_company(supplier, year, tab);
		return this.show_year(year);
	}

	async get(method, args) {
		// only the last screen asked for is drawn: an answer that comes late is left
		const asked = (this.asked = {});
		const { message } = await frappe.call({ method: `${SP_SU_API}.${method}`, args });
		return asked === this.asked ? message : null;
	}

	async post(method, args) {
		const { message } = await frappe.call({ method, args, type: "POST", freeze: true });
		return message;
	}

	// --- a year's companies ------------------------------------------------------------------------

	async show_year(year) {
		this.page.clear_inner_toolbar();
		this.page.set_title(__("Suppliers File"));
		const data = await this.get("companies", { year: cint(year) || null });
		if (!data) return;
		if (frappe.model.can_create("Supplier")) {
			this.page.add_inner_button(`＋ ${__("Add a Company")}`, () => frappe.new_doc("Supplier"));
		}
		this.$body.empty();
		this.year_buttons(data.years, data.year, (y) => [String(y)]);
		if (data.rights.statement) {
			const owed = data.companies.reduce((t, c) => t + Math.max(c.balance, 0), 0);
			const ours = data.companies.reduce((t, c) => t + Math.max(-c.balance, 0), 0);
			const $sums = $(`<div class="sp-su-sums"></div>`).appendTo(this.$body);
			this.tile($sums, __("Owed to the Suppliers"), owed, "sp-su-owed");
			if (ours > SP_SU_HALF) this.tile($sums, __("Ours with the Suppliers"), ours, "sp-su-paid");
		}
		const $search = $(`<input type="search" class="form-control mb-3">`)
			.attr("placeholder", __("Search by the company's name"))
			.val(this.search)
			.appendTo(this.$body);
		const $list = $("<div></div>").appendTo(this.$body);
		const draw = () => this.draw_companies($list.empty(), data);
		$search.on("input", () => {
			this.search = $search.val().trim();
			draw();
		});
		draw();
	}

	draw_companies($list, { companies, rights, year }) {
		const found = companies.filter((c) => !this.search || c.title.toLowerCase().includes(this.search.toLowerCase()));
		const $count = $(`<span class="sp-su-small"></span>`).text(__("Companies: {0}", [found.length]));
		const $box = this.box($list, `${__("The Companies")} - ${year}`, $count);
		if (!found.length) return this.none($box, __("No company is found."));
		const heads = ["Company's Name", "Supply Orders", "Awaiting Supply"];
		if (rights.statement) heads.push("Last Movement", "Balance");
		const $table = this.table(heads).appendTo($box);
		found.forEach((c) => {
			const $tr = $(`<tr class="sp-su-row"></tr>`).appendTo($table.find("tbody"));
			this.cell($tr).append("📁 ", $("<b></b>").text(c.title));
			this.cell($tr, c.orders ? String(c.orders) : "");
			const $waiting = this.cell($tr);
			if (c.waiting) this.pill(String(c.waiting), "orange").appendTo($waiting);
			if (rights.statement) {
				this.cell($tr, c.last && frappe.datetime.str_to_user(c.last), true);
				this.balance(this.cell($tr), c.balance);
			}
			$tr.on("click", () => frappe.set_route(SP_SU, String(year), c.name));
		});
	}

	year_buttons(years, now, route) {
		const $years = $(`<div class="sp-su-bar"></div>`).appendTo(this.$body);
		years.forEach((y) =>
			$(`<button type="button" class="btn btn-default"></button>`)
				.toggleClass("active", y === now)
				.text(String(y))
				.on("click", () => frappe.set_route(SP_SU, ...route(y)))
				.appendTo($years)
		);
	}

	// --- a company's file --------------------------------------------------------------------------

	async show_company(name, year, tab) {
		this.page.clear_inner_toolbar();
		const c = await this.get("company", { supplier: name, year: cint(year) || null });
		if (!c) return;
		this.page.set_title(`${c.title} - ${c.year}`);
		this.page.add_inner_button(__("Back to the Suppliers"), () => frappe.set_route(SP_SU, String(c.year)));
		if (frappe.model.can_read("Supplier")) {
			this.page.add_inner_button(__("The Company's Data"), () => frappe.set_route("Form", "Supplier", c.name));
		}
		const orders = c.rights.orders && (tab === "orders" || !c.statement);
		this.$body.empty();
		this.year_buttons(c.years, c.year, (y) => [String(y), c.name, ...(orders ? ["orders"] : [])]);
		const $tabs = $(`<div class="sp-su-bar sp-su-tabs"></div>`).appendTo(this.$body);
		const button = (label, active, ...route) =>
			$(`<button type="button" class="btn btn-default"></button>`)
				.toggleClass("active", active)
				.text(label)
				.on("click", () => frappe.set_route(SP_SU, String(c.year), c.name, ...route))
				.appendTo($tabs);
		if (c.statement) button(`🧾 ${__("Account Statement")}`, !orders);
		if (c.rights.orders) {
			const waiting = c.orders.filter((o) => o.status === SP_SU_WAITING).length;
			const $orders = button(`📦 ${__("Supply Orders")}`, orders, "orders");
			if (waiting) $orders.append(" ", this.pill(String(waiting), "orange"));
		}
		if (orders) this.draw_orders(c);
		else if (c.statement) this.draw_statement(c);
	}

	again(c) {
		const [page, year, supplier] = frappe.get_route();
		if (page === SP_SU && supplier === c.name && cint(year) === c.year) return this.show();
	}

	// --- its statement -----------------------------------------------------------------------------

	draw_statement(c) {
		const s = c.statement;
		const $sums = $(`<div class="sp-su-sums"></div>`).appendTo(this.$body);
		this.tile($sums, __("Opening Balance of the Year"), s.opening);
		this.tile($sums, __("Total Supplied"), s.goods);
		this.tile($sums, __("Total Paid to It"), s.paid, "sp-su-paid");
		const ours = s.balance < 0;
		this.tile($sums, ours ? __("Balance Ours") : __("Balance We Owe"), Math.abs(s.balance), ours ? "sp-su-paid" : "sp-su-owed");

		const $do = $(`<span class="sp-su-end"></span>`);
		const button = (label, press, look = "btn-default") =>
			$(`<button type="button" class="btn btn-sm"></button>`).addClass(look).text(label).on("click", press).appendTo($do);
		if (c.rights.record) {
			button(`💰 ${__("Record Payment")}`, () => this.pay(c), "btn-primary");
			button(`＋ ${__("Add a Line")}`, () => this.add_entry(c));
		}
		button(`🖨 ${__("Print or Send")}`, () => this.show_pdf(c));
		const $box = this.box(this.$body, `${__("Account Statement")} - ${c.title} - ${c.year}`, $do);
		const heads = ["No.", "Date", "Description", "Unit", "Quantity", "Unit Price", "Total", "Payment", "Balance"];
		const $table = this.table(heads).appendTo($box);
		const $rows = $table.find("tbody");
		if (Math.abs(s.carried) > SP_SU_HALF) {
			const $tr = $("<tr></tr>").appendTo($rows);
			this.cell($tr).attr("colspan", 2); // sp-allow-number: the number and the date
			this.cell($tr, __("Carried from the Year Before")).css("font-weight", "bold");
			this.cell($tr).attr("colspan", 5); // sp-allow-number: the columns up to the balance
			this.money(this.cell($tr), s.carried).css("font-weight", "bold");
		}
		s.rows.forEach((r) => this.statement_row($rows, c, r));
		if (!s.rows.length) {
			$("<tr></tr>")
				.append($(`<td class="text-muted"></td>`).attr("colspan", heads.length).text(__("Nothing in this year yet.")))
				.appendTo($rows);
		}
		const $total = $("<tr></tr>").appendTo($("<tfoot></tfoot>").appendTo($table));
		this.cell($total, __("Total")).attr("colspan", 6); // sp-allow-number: the columns before the money
		this.money(this.cell($total), s.goods + s.opening);
		this.money(this.cell($total), s.paid);
		this.money(this.cell($total), s.balance);
		s.pending.forEach((p) =>
			$(`<div class="sp-su-in"></div>`)
				.text(
					`⏳ ${p.what}: ${this.sum(p.amount)} - ${frappe.datetime.str_to_user(p.date)} - ${__("Waits for the admin's confirmation, not counted yet")}`
				)
				.appendTo($box)
		);
	}

	statement_row($rows, c, r) {
		const $tr = $("<tr></tr>").toggleClass("sp-su-less", r.amount < 0).appendTo($rows);
		this.cell($tr, String(r.number), true);
		this.cell($tr, frappe.datetime.str_to_user(r.date), true);
		const $what = this.cell($tr).addClass("sp-su-what").append($("<bdi></bdi>").text(r.what).toggleClass("sp-su-paid", !!r.payment));
		const link = (label, press) =>
			$(`<a href="#" class="sp-su-small"></a>`)
				.text(label)
				.on("click", (e) => {
					e.preventDefault();
					press();
				})
				.appendTo($("<div></div>").appendTo($what));
		if (r.order) {
			link(__("Supply Order No. {0}", [`${r.order.number} / ${r.order.year}`]), () => {
				this.open.add(r.order.name);
				frappe.set_route(SP_SU, String(r.order.year), c.name, "orders");
			});
		}
		if (r.doc && frappe.model.can_read(r.doc[0])) link(r.doc[1], () => frappe.set_route("Form", ...r.doc));
		if (r.url) link(`📎 ${__("The Payment's Receipt")}`, () => sp.view_files([{ title: r.what, url: r.url }]));
		if (r.can_delete) {
			link(`🗑 ${__("Delete")}`, () =>
				frappe.confirm(__("Delete this line from the statement: {0}?", [frappe.utils.escape_html(r.what)]), async () => {
					await this.post(`${SP_SU_API}.delete_entry`, { entry: r.entry });
					this.again(c);
				})
			);
		}
		this.cell($tr, r.uom);
		const goods = r.qty !== undefined && r.qty !== null;
		this.cell($tr, goods ? format_number(r.qty, null, r.qty % 1 ? 2 : 0) : "", true); // sp-allow-number: 5.59 tons
		this.money(this.cell($tr), goods ? r.rate : null);
		this.money(this.cell($tr), r.amount || (goods ? 0 : null));
		this.money(this.cell($tr).addClass("sp-su-paid"), r.payment || null);
		this.money(this.cell($tr), r.balance).css("font-weight", "bold");
	}

	async show_pdf(c) {
		const { message: made } = await frappe.call({
			method: `${SP_SU_API}.make`,
			type: "POST",
			args: { supplier: c.name, year: c.year },
			freeze: true,
			freeze_message: __("Making the PDF…"),
		});
		const bytes = Uint8Array.from(atob(made.content), (ch) => ch.charCodeAt(0));
		const file = new File([bytes], made.file_name, { type: "application/pdf" });
		const url = URL.createObjectURL(file);
		const send = () => {
			sp.viewer.close();
			sp.send_file(file, c.mobile);
		};
		sp.view_files([
			{
				title: made.file_name,
				url,
				type: "pdf",
				actions: [
					[`🖨 ${__("Print")}`, ($viewer) => sp.viewer.print($viewer, url)],
					[`📤 ${__("Send to the Company")}`, send],
				],
			},
		]);
	}

	add_entry(c) {
		const day = c.year === new Date().getFullYear() ? frappe.datetime.get_today() : `${c.year}-12-31`;
		const goods = `doc.kind !== "Opening Balance"`;
		const dialog = new frappe.ui.Dialog({
			title: __("Add a Line to the Statement of {0}", [c.title]),
			fields: [
				{
					fieldname: "kind",
					fieldtype: "Select",
					label: __("Kind"),
					reqd: 1,
					options: [
						{ value: "Deduction", label: __("Discount or return: taken off what we owe") },
						{ value: "Addition", label: __("A charge: added to what we owe") },
						{ value: "Opening Balance", label: __("Opening Balance of the Year") },
					],
					default: "Deduction",
					onchange: () => {
						if (dialog.get_value("kind") === "Opening Balance") dialog.set_value("entry_date", `${c.year}-01-01`);
					},
				},
				{ fieldname: "entry_date", fieldtype: "Date", label: __("Date"), reqd: 1, default: day },
				{ fieldname: "description", fieldtype: "Data", label: __("Description"), depends_on: `eval:${goods}`, mandatory_depends_on: `eval:${goods}` },
				{ fieldname: "uom", fieldtype: "Data", label: __("Unit"), depends_on: `eval:${goods}` },
				{ fieldname: "qty", fieldtype: "Float", label: __("Quantity"), default: 1, depends_on: `eval:${goods}` },
				{
					fieldname: "rate",
					fieldtype: "Currency",
					label: __("The Price, or the Balance"),
					reqd: 1,
					description: __("An opening balance that is ours with the company is written with a minus."),
				},
			],
			primary_action_label: __("Save"),
			primary_action: async (values) => {
				await this.post(`${SP_SU_API}.save_entry`, { values: { ...values, supplier: c.name } });
				dialog.hide();
				this.again(c);
			},
		});
		dialog.show();
	}

	async pay(c) {
		const { message: options } = await frappe.call(`${SP_SU_PAY}.payment_options`, { supplier: c.name });
		let photo = null;
		const dialog = new frappe.ui.Dialog({
			title: __("Pay {0}", [c.title]),
			fields: [
				{ fieldname: "amount", fieldtype: "Currency", label: __("Amount"), reqd: 1 },
				{ fieldname: "account", fieldtype: "Select", label: __("Pay From"), options: options.accounts, reqd: 1 },
				{ fieldname: "posting_date", fieldtype: "Date", label: __("Date"), default: frappe.datetime.get_today(), reqd: 1 },
				{ fieldname: "reference_no", fieldtype: "Data", label: __("Payment Reference"), reqd: 1 },
				{ fieldname: "receipt", fieldtype: "Button", label: __("Attach Receipt") },
				{ fieldname: "receipt_name", fieldtype: "HTML" },
			],
			primary_action_label: c.rights.admin ? __("Record Payment") : __("Send for Confirmation"),
			primary_action: async (values) => {
				if (!photo) return frappe.msgprint(__("Attach the payment receipt."));
				const { amount, account, posting_date, reference_no } = values;
				await this.post(`${SP_SU_API}.pay`, {
					values: { amount, account, posting_date, reference_no, supplier: c.name, company: options.company, receipt_photo: photo },
				});
				dialog.hide();
				const said = c.rights.admin ? __("The payment is in the statement.") : __("Payment sent to the admin for confirmation");
				frappe.show_alert({ message: said, indicator: "green" });
				this.again(c);
			},
		});
		dialog.fields_dict.receipt.input.onclick = () =>
			new frappe.ui.FileUploader({
				allow_multiple: false,
				restrictions: { allowed_file_types: ["image/*", "application/pdf"] },
				make_attachments_public: false,
				on_success: (file) => {
					photo = file.file_url;
					dialog.fields_dict.receipt_name.$wrapper.html(`<p class="small text-success">${frappe.utils.escape_html(file.file_name)}</p>`);
				},
			});
		dialog.show();
	}

	// --- its orders --------------------------------------------------------------------------------

	draw_orders(c) {
		const $bar = $(`<div class="sp-su-bar"></div>`).appendTo(this.$body);
		$(`<button type="button" class="btn btn-primary"></button>`)
			.text(`📎 ${__("Upload a Supply Order")}`)
			.on("click", () => this.order_dialog(c))
			.appendTo($bar);
		if (frappe.model.can_create("Purchase Order")) {
			$(`<button type="button" class="btn btn-default"></button>`)
				.text(`＋ ${__("Make an Order on the System")}`)
				.on("click", () => frappe.new_doc("Purchase Order", { supplier: c.name }))
				.appendTo($bar);
		}
		if (!c.orders.length) this.none(this.box(this.$body, __("Supply Orders")), __("No supply orders in this year yet."));
		c.orders.forEach((o) => this.draw_order(c, o));
	}

	draw_order(c, o) {
		const waiting = o.status === SP_SU_WAITING;
		const title = o.system ? o.name : __("Supply Order No. {0}", [`${o.number} / ${o.year}`]);
		const $end = $(`<span class="sp-su-end"></span>`);
		if (o.total) this.money($("<span></span>").appendTo($end), o.total);
		this.pill(o.status, SP_SU_COLOURS[o.status]).appendTo($end);
		const $box = this.box(this.$body, title, $end);
		const $head = $box.find(".sp-su-head").addClass("sp-su-press");
		const said = [frappe.datetime.str_to_user(o.date), o.subject, o.station].filter(Boolean).join(" · ");
		$(`<span class="sp-su-small"></span>`).append($("<bdi></bdi>").text(said)).insertBefore($end);
		if (o.system) return $head.on("click", () => frappe.set_route("Form", "Purchase Order", o.name));
		const $in = $(`<div class="sp-su-in"></div>`).appendTo($box);
		if (waiting) this.open.add(o.name);
		$in.toggle(this.open.has(o.name));
		$head.on("click", () => {
			const shown = !this.open.has(o.name);
			if (shown) this.open.add(o.name);
			else this.open.delete(o.name);
			$in.toggle(shown);
		});
		this.draw_order_actions($in, c, o, waiting);
		if (o.items.length) {
			const $table = this.table(["No.", "Item", "Unit", "Quantity", "Unit Price", "Total"]).appendTo($in);
			o.items.forEach((r, i) => {
				const $tr = $("<tr></tr>").appendTo($table.find("tbody"));
				this.cell($tr, String(i + 1), true);
				this.cell($tr).append($("<bdi></bdi>").text(r.item));
				this.cell($tr, r.uom);
				this.cell($tr, format_number(r.qty, null, r.qty % 1 ? 2 : 0), true); // sp-allow-number: 5.59 tons
				this.money(this.cell($tr), r.rate || null);
				this.money(this.cell($tr), r.amount || null);
			});
		}
		if (o.note) $(`<div class="mt-2"></div>`).text(`${__("Note")}: ${o.note}`).appendTo($in);
		SP_SU_FILES.forEach((kind) => this.draw_files($in, c, o, kind));
	}

	draw_order_actions($in, c, o, waiting) {
		const $bar = $(`<div class="sp-su-bar" style="margin-top: 0"></div>`).appendTo($in);
		const button = (label, press, look = "btn-default") =>
			$(`<button type="button" class="btn btn-sm"></button>`).addClass(look).text(label).on("click", press).appendTo($bar);
		if (waiting) {
			button(`✔ ${__("The Goods Were Supplied")}`, () => this.confirm_dialog(c, o), "btn-primary");
			button(`✎ ${__("Edit")}`, () => this.order_dialog(c, o));
		} else {
			$(`<span class="sp-su-paid"></span>`)
				.text(`✔ ${__("Supplied on {0}, confirmed by {1}", [frappe.datetime.str_to_user(o.supplied_on), o.confirmed_by])}`)
				.appendTo($bar);
		}
		if (o.can_undo) {
			button(__("Undo the Confirmation"), () =>
				frappe.confirm(__("Take the order off the statement to correct it?"), async () => {
					await this.post(`${SP_SU_ORDERS}.undo_confirm`, { order: o.name });
					this.again(c);
				})
			);
		}
		if (o.can_delete) {
			button(`🗑 ${__("Delete")}`, () =>
				frappe.confirm(__("Delete Supply Order No. {0} with its files?", [`${o.number} / ${o.year}`]), async () => {
					await this.post(`${SP_SU_ORDERS}.delete_order`, { order: o.name });
					this.again(c);
				})
			);
		}
	}

	draw_files($in, c, o, [kind, label, sign]) {
		const files = o.files.filter((f) => f.kind === kind);
		const $part = $(`<div class="sp-su-part"></div>`).text(`${sign} ${__(label)}`).appendTo($in);
		$(`<button type="button" class="btn btn-xs btn-default"></button>`)
			.text(`＋ ${__("Attach")}`)
			.on("click", () =>
				sp.customer_file.upload(`${SP_SU_ORDERS}.add_files`, { order: o.name, kind }, () => {
					this.open.add(o.name);
					this.again(c);
				})
			)
			.appendTo($part);
		if (!files.length) return;
		const $photos = $(`<div class="sp-su-photos"></div>`).appendTo($in);
		files.forEach((f, i) => {
			const $file = $("<div></div>").appendTo($photos);
			const $button = $(`<button type="button" class="sp-su-open"></button>`)
				.attr({ title: f.title, "aria-label": f.title })
				.on("click", () => sp.view_files(files, i))
				.appendTo($file);
			if (SP_SU_IMAGE.test(f.type)) $(`<img alt="" loading="lazy">`).attr("src", f.url).appendTo($button);
			else $button.text(/^xls/.test(f.type) ? "📊" : "📄");
			$("<small></small>").append($("<bdi></bdi>").text(f.title)).appendTo($file);
			if (!f.can_remove) return;
			$(`<button type="button" class="btn btn-xs btn-default sp-su-off">✕</button>`)
				.attr("title", __("Delete"))
				.on("click", () =>
					frappe.confirm(__("Delete the file {0}?", [frappe.utils.escape_html(f.title)]), async () => {
						await this.post(`${SP_SU_ORDERS}.remove_file`, { order: o.name, row: f.row });
						this.again(c);
					})
				)
				.appendTo($file);
		});
	}

	// a new order with its file, or a change in one that is not supplied yet
	order_dialog(c, o) {
		const urls = [];
		const day = c.year === new Date().getFullYear() ? frappe.datetime.get_today() : `${c.year}-12-31`;
		const dialog = new frappe.ui.Dialog({
			title: o ? __("Supply Order No. {0}", [`${o.number} / ${o.year}`]) : __("A New Supply Order to {0}", [c.title]),
			size: "extra-large",
			fields: [
				{ fieldname: "attach", fieldtype: "Button", label: `📎 ${__("Attach the Order from the Computer")}`, hidden: o ? 1 : 0 },
				{ fieldname: "attached", fieldtype: "HTML", hidden: o ? 1 : 0 },
				{ fieldname: "order_date", fieldtype: "Date", label: __("Date of the Order"), reqd: 1, default: o ? o.date : day },
				{ fieldname: "column", fieldtype: "Column Break" },
				{
					fieldname: "subject",
					fieldtype: "Data",
					label: __("Ordered For"),
					default: o && o.subject,
					description: __("The showroom, the store, or the customer's name"),
				},
				{ fieldname: "section", fieldtype: "Section Break", label: __("The Order's Items") },
				{ fieldname: "items", fieldtype: "HTML" },
				{ fieldname: "note", fieldtype: "Small Text", label: __("Note"), default: o && o.note },
			],
			primary_action_label: __("Save"),
			primary_action: async ({ order_date, subject, note }) => {
				const values = { order_date, subject, note, items: editor.values(), station: o && o.station };
				if (o) await this.post(`${SP_SU_ORDERS}.save_order`, { order: o.name, values });
				else {
					const name = await this.post(`${SP_SU_ORDERS}.add_order`, { values: { ...values, supplier: c.name, file_urls: urls } });
					this.open.add(name);
				}
				dialog.hide();
				frappe.show_alert({ message: __("Saved"), indicator: "green" });
				this.again(c);
			},
		});
		const editor = this.items_editor(dialog.fields_dict.items.$wrapper, o ? o.items : []);
		if (!o) {
			dialog.fields_dict.attach.input.onclick = () =>
				new frappe.ui.FileUploader({
					allow_multiple: true,
					make_attachments_public: false,
					on_success: async (file) => {
						urls.push(file.file_url);
						$(`<p class="small text-success mb-1"></p>`).text(`✔ ${file.file_name}`).appendTo(dialog.fields_dict.attached.$wrapper);
						if (!SP_SU_SHEET.test(file.file_name) || editor.values().length) return;
						const items = await this.post(`${SP_SU_ORDERS}.read_sheet`, { file_url: file.file_url });
						if (!items || !items.length) return;
						editor.fill(items);
						frappe.show_alert({ message: __("Read from the sheet: {0} items. Review them.", [items.length]), indicator: "blue" });
					},
				});
		}
		dialog.show();
	}

	// what really came, with its prices: it enters the statement on that day
	confirm_dialog(c, o) {
		const dialog = new frappe.ui.Dialog({
			title: __("Supply Order No. {0}", [`${o.number} / ${o.year}`]),
			size: "extra-large",
			fields: [
				{ fieldname: "supplied_on", fieldtype: "Date", label: __("Supplied On"), reqd: 1, default: frappe.datetime.get_today() },
				{ fieldname: "said", fieldtype: "HTML" },
				{ fieldname: "items", fieldtype: "HTML" },
			],
			primary_action_label: __("Confirm the Supply"),
			primary_action: async ({ supplied_on }) => {
				await this.post(`${SP_SU_ORDERS}.confirm_order`, { order: o.name, supplied_on, items: editor.values() });
				dialog.hide();
				frappe.show_alert({ message: __("The order is in the statement."), indicator: "green" });
				this.again(c);
			},
		});
		$(`<p class="text-muted"></p>`)
			.text(__("Review the quantities that really came and their prices: they enter the account statement as they are here."))
			.appendTo(dialog.fields_dict.said.$wrapper);
		const editor = this.items_editor(dialog.fields_dict.items.$wrapper, o.items);
		dialog.show();
	}

	// the table of items: typed, or pasted from Excel
	items_editor($in, items) {
		const fields = ["item", "uom", "qty", "rate"];
		const $table = this.table(["Item", "Unit", "Quantity", "Unit Price", "Total", ""]).addClass("sp-su-items").appendTo($in.empty());
		const $rows = $table.find("tbody");
		const $sum = $(`<div class="sp-su-part"></div>`);
		const number = (text) => flt(String(text || "").replace(/[,٬\s]/g, ""));
		const read = (tr) => {
			const [item, uom, qty, rate] = $(tr)
				.find("input")
				.toArray()
				.map((input) => input.value.trim());
			return { item, uom, qty: number(qty), rate: number(rate) };
		};
		const values = () => $rows.find("tr").toArray().map(read).filter((r) => r.item || r.qty || r.rate);
		const total = () => {
			$rows.find("tr").each((i, tr) => {
				const r = read(tr);
				$(tr).find(".sp-su-total").text(r.qty && r.rate ? this.sum(r.qty * r.rate) : "");
			});
			$sum.text(`${__("Total")}: ${this.sum(values().reduce((t, r) => t + r.qty * r.rate, 0))}`);
		};
		const add = (r = {}) => {
			const $tr = $("<tr></tr>").appendTo($rows);
			fields.forEach((field) => {
				const $input = $(`<input type="text" class="form-control input-sm">`).val(r[field] || "");
				if (field === "qty" || field === "rate") $input.attr({ dir: "ltr", inputmode: "decimal" });
				$input.attr("aria-label", __({ item: "Item", uom: "Unit", qty: "Quantity", rate: "Unit Price" }[field]));
				$("<td></td>").append($input).appendTo($tr);
			});
			$(`<td class="sp-su-total" style="white-space: nowrap"></td>`).appendTo($tr);
			$(`<button type="button" class="btn btn-xs btn-default">✕</button>`)
				.attr("title", __("Delete"))
				.on("click", () => {
					$tr.remove();
					total();
				})
				.appendTo($("<td></td>").appendTo($tr));
			return $tr;
		};
		const fill = (list) => {
			$rows.empty();
			list.forEach(add);
			if (!list.length) for (let i = 0; i < SP_SU_EMPTY_ROWS; i++) add();
			total();
		};
		$rows.on("input", "input", total);
		$rows.on("paste", "input", (e) => {
			const text = e.originalEvent.clipboardData.getData("text").replace(/\r/g, "").replace(/\n+$/, "");
			if (!/[\t\n]/.test(text)) return;
			e.preventDefault();
			const first = $(e.target).closest("td").index();
			let $tr = $(e.target).closest("tr");
			text.split("\n").forEach((line, i) => {
				if (i) $tr = $tr.next().length ? $tr.next() : add();
				line.split("\t").forEach((value, j) => $tr.find("input").eq(first + j).val(value.trim()));
			});
			total();
		});
		const $add = $(`<button type="button" class="btn btn-sm btn-default"></button>`)
			.text(`＋ ${__("Add an Item")}`)
			.on("click", () => add().find("input").first().trigger("focus"));
		$sum.appendTo($("<div></div>").append($add).appendTo($in));
		fill(items);
		return { values, fill };
	}

	// --- drawing -----------------------------------------------------------------------------------

	box($in, title, $end) {
		const $box = $(`<div class="sp-su-box"></div>`).appendTo($in);
		const $head = $(`<div class="sp-su-head"></div>`).append($("<bdi></bdi>").text(title)).appendTo($box);
		if ($end) $end.appendTo($head);
		return $box;
	}

	none($box, text) {
		$(`<div class="text-muted p-4"></div>`).text(text).appendTo($box);
	}

	tile($in, label, amount, look) {
		$("<div></div>")
			.append($("<span></span>").text(label), this.money($("<b></b>").addClass(look || ""), amount))
			.appendTo($in);
	}

	table(heads) {
		const $table = $(`<table class="table table-hover"><thead><tr></tr></thead><tbody></tbody></table>`);
		heads.forEach((h) =>
			$("<th></th>")
				.text(h ? __(h) : "")
				.appendTo($table.find("thead tr"))
		);
		return $table;
	}

	// a number, a date or a code is written left to right, whole, in an Arabic line
	cell($tr, text, ltr) {
		const $td = $("<td></td>").appendTo($tr);
		if (ltr) $(`<bdi dir="ltr" style="white-space: nowrap"></bdi>`).text(text || "").appendTo($td);
		else if (text) $td.text(text);
		return $td;
	}

	sum(amount) {
		return format_currency(flt(amount));
	}

	money($in, amount) {
		if (amount === null || amount === undefined) return $in;
		$(`<bdi dir="ltr" style="white-space: nowrap"></bdi>`).text(this.sum(amount)).appendTo($in);
		return $in;
	}

	// what we owe in red, what is ours with the company in green
	balance($in, amount) {
		if (Math.abs(amount) < SP_SU_HALF) return $in;
		this.money($in.css("font-weight", "bold"), Math.abs(amount)).addClass(amount > 0 ? "sp-su-owed" : "sp-su-paid");
		$(`<div class="sp-su-small"></div>`)
			.text(amount > 0 ? __("We owe it") : __("Ours with it"))
			.appendTo($in);
		return $in;
	}

	pill(text, colour) {
		return $(`<span class="indicator-pill"></span>`).addClass(colour || "gray").text(__(text));
	}
}
