// I2 Price List (SP-30): one row per item with List Price, P1 Cost, BTB, BTC, their dates and
// the price-age chip. Cost columns come from the server only for cost roles (SP-35): for everyone
// else the values are never sent, so the columns are not drawn.
// Pricing managers click a price to change it; a change needs a reason, and the category's
// pricing rules update the prices worked out from it. The rules live on the server
// (smart_power.sp_stock.prices and price_list_api).

const SP_PRICE_API = "smart_power.sp_stock.price_list_api";
const SP_PRICE_IMPORT_API = "smart_power.sp_stock.price_import";
const SP_PAGE_LENGTH = 100; // sp-allow-number: rows per "load more", not a business value

const SP_AGE_CHIP = {
	fresh: { color: "green", label: __("Fresh") },
	aging: { color: "orange", label: __("Aging") },
	stale: { color: "red", label: __("Stale") },
	no_limit: { color: "gray", label: __("No limit") },
	no_price: { color: "gray", label: __("No price") },
};

// key → [column label, value field, date field, supplier field]
const SP_PRICE_COLUMNS = [
	["list", __("List Price"), "list_price", "list_date", "list_supplier"],
	["cost", __("P1 Cost"), "cost", "cost_date", "cost_supplier"],
	["btb", __("BTB"), "btb", "btb_date", null],
	["btc", __("BTC"), "btc", "btc_date", null],
];

// Smart Power Price List (لستة اسعار سمارت باور): the Drive sheet's tabs on top. A tab shows its
// tables in their order (smart_power.sp_stock.price_book), each with its supplier, discount %
// and date, the rule under the column titles and a notes column, like the sheet. The last tab,
// All Items, is the one-row-per-item list with its filters.
const SP_BOOK_API = "smart_power.sp_stock.price_book";
const SP_ALL_ITEMS = "__all__";
// the sheet's column order: customer, companies, Smart Power, list; with each column's rule field
const SP_BOOK_KEYS = [
	["btc", "rule_btc"],
	["btb", "rule_btb"],
	["cost", "rule_p1"],
	["list", "rule_list"],
];

frappe.pages["sp-price-list"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Smart Power Price List"),
		single_column: true,
	});
	wrapper.sp_price_list = new SPPriceList(page);
};

frappe.pages["sp-price-list"].on_page_show = function (wrapper) {
	wrapper.sp_price_list && wrapper.sp_price_list.load_tabs();
};

class SPPriceList {
	constructor(page) {
		this.page = page;
		this.rows = [];
		this.start = 0;
		this.make_filters();
		$(`<style>
			.sp-pb-nav { margin-bottom: 12px; flex-wrap: wrap; }
			.sp-pb-nav .nav-link { cursor: pointer; }
			.sp-pb-table { margin-bottom: 24px; }
			.sp-pb-head { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 6px; }
			.sp-pb-head .sp-pb-title { font-weight: bold; font-size: 1.1em; color: #1f4678; }
			.sp-pb-head .sp-pb-actions { margin-inline-start: auto; }
			.sp-pb-rule td { color: #f2a23a; font-size: 0.85em; }
			.sp-pb-note, .sp-pb-notes { white-space: pre-wrap; min-width: 160px; }
			.sp-pb-notes { margin-bottom: 6px; }
			.sp-pb-bar { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
			.sp-pb-bar .sp-pb-picker { max-width: 420px; }
			.sp-pb-bar .sp-pb-search { max-width: 280px; }
		</style>`).appendTo(this.page.main);
		this.$nav = $('<ul class="nav nav-tabs sp-pb-nav"></ul>').appendTo(this.page.main);
		this.$body = $('<div class="sp-price-list"></div>').appendTo(this.page.main);
		this.page.add_inner_button(__("Stale first"), () => {
			this.stale_first = !this.stale_first;
			this.refresh();
		});
		this.load_tabs().then(() => {
			if (this.book.can_edit) {
				this.page.add_inner_button(__("New Table"), () =>
					frappe.new_doc("SP Price Table", this.view === SP_ALL_ITEMS ? {} : { tab: this.view })
				);
				this.page.add_inner_button(__("Edit Tabs"), () => frappe.set_route("List", "SP Price Tab"));
			}
			if (this.book.can_edit_prices) {
				this.page.add_inner_button(__("Import from Excel"), () => this.open_import());
			}
		});
	}

	async load_tabs() {
		const { message } = await frappe.call(`${SP_BOOK_API}.get_tabs`);
		this.book = message;
		const names = message.tabs.map((t) => t.name);
		if (!this.view || (this.view !== SP_ALL_ITEMS && !names.includes(this.view))) {
			this.view = names[0] || SP_ALL_ITEMS;
		}
		this.render_nav();
		return this.refresh();
	}

	render_nav() {
		const esc = frappe.utils.escape_html;
		this.$nav.empty();
		const tabs = this.book.tabs.map((t) => ({ name: t.name, label: t.name })).concat([{ name: SP_ALL_ITEMS, label: __("All Items") }]);
		tabs.forEach((t) => {
			$(`<li class="nav-item"><a class="nav-link ${t.name === this.view ? "active" : ""}">${esc(t.label)}</a></li>`)
				.on("click", () => {
					this.view = t.name;
					this.render_nav();
					this.refresh();
				})
				.appendTo(this.$nav);
		});
		// the filters belong to All Items; a tab has its own search box
		Object.values(this.filters).forEach((field) => field.$wrapper.toggle(this.view === SP_ALL_ITEMS));
	}

	refresh(more = false) {
		if (this.view && this.view !== SP_ALL_ITEMS) return this.refresh_tab();
		return this.refresh_items(more);
	}

	// --- a tab, as the sheet shows it -------------------------------------------------------

	async refresh_tab() {
		const { message } = await frappe.call(`${SP_BOOK_API}.get_tab`, { tab: this.view });
		this.tab_data = message;
		this.render_tab();
	}

	render_tab() {
		const esc = frappe.utils.escape_html;
		const data = this.tab_data;
		this.$body.empty();
		this.picked = this.picked || {}; // the table picked in each tab
		if (!data.tables.some((t) => t.name === this.picked[this.view])) delete this.picked[this.view];
		const $bar = $('<div class="sp-pb-bar"></div>').appendTo(this.$body);
		// the table picker: one choice per table of the tab, instead of scrolling down to it
		const $picker = $(`<select class="form-control input-sm sp-pb-picker"></select>`)
			.append(`<option value="">${esc(__("All Tables"))}</option>`)
			.append(
				data.tables.map(
					(t) => `<option value="${esc(t.name)}">${esc(t.title)} (${t.rows.length})</option>`
				)
			)
			.val(this.picked[this.view] || "")
			.on("change", () => {
				this.picked[this.view] = $picker.val();
				this.filter_tab();
				window.scrollTo({ top: 0 });
			})
			.appendTo($bar);
		const $search = $(`<input type="text" class="form-control input-sm sp-pb-search" placeholder="${esc(__("Search this tab"))}">`)
			.val(this.tab_search || "")
			.on("input", frappe.utils.debounce(() => {
				this.tab_search = $search.val();
				this.filter_tab();
			}, 300)) // sp-allow-number: typing delay in ms
			.appendTo($bar);
		if (!data.tables.length) {
			$picker.hide();
			this.$body.append(`<p class="text-muted">${esc(__("This tab has no tables yet."))}</p>`);
			return;
		}
		data.tables.forEach((t) => this.$body.append(this.render_book_table(t, data.sees_cost)));
		this.filter_tab();
	}

	filter_tab() {
		const text = (this.tab_search || "").trim().toLowerCase();
		const picked = (this.picked || {})[this.view];
		this.$body.find(".sp-pb-table").each((_i, el) => {
			if (picked && $(el).attr("data-table") !== picked) {
				$(el).hide();
				return;
			}
			let shown = 0;
			$(el).find("tbody tr.sp-pb-row").each((_j, tr) => {
				const match = !text || $(tr).text().toLowerCase().includes(text);
				$(tr).toggle(match);
				shown += match ? 1 : 0;
			});
			$(el).toggle(!text || shown > 0);
		});
	}

	book_columns(sees_cost) {
		return SP_BOOK_KEYS.filter(([key]) => sees_cost || ["btb", "btc"].includes(key)).map(([key, rule]) => {
			const column = SP_PRICE_COLUMNS.find((c) => c[0] === key);
			return { key, rule, label: column[1], value: column[2] };
		});
	}

	render_book_table(t, sees_cost) {
		const esc = frappe.utils.escape_html;
		const columns = this.book_columns(sees_cost);
		const $wrap = $('<div class="sp-pb-table"></div>').attr("data-table", t.name);
		const $head = $('<div class="sp-pb-head"></div>').appendTo($wrap);
		$head.append(`<span class="sp-pb-title">${esc(t.title)}</span>`);
		const supplier = t.supplier_text || t.supplier;
		if (supplier) $head.append(`<span class="text-muted"><bdi>${esc(supplier)}</bdi></span>`);
		if (t.discount_pct) {
			$head.append(`<span class="indicator-pill orange">${esc(__("Discount {0}%", [t.discount_pct]))}</span>`);
		}
		if (t.discount_date) {
			$head.append(`<span class="text-muted">${esc(__("Discount date {0}", [frappe.datetime.str_to_user(t.discount_date)]))}</span>`);
		}
		if (this.book.can_edit) {
			const $actions = $('<span class="sp-pb-actions"></span>').appendTo($head);
			const button = (label, action) =>
				$(`<button class="btn btn-xs btn-default" style="margin-inline-start: 4px;">${esc(label)}</button>`)
					.on("click", action)
					.appendTo($actions);
			button(__("Move Up"), () => this.move_table(t, "up"));
			button(__("Move Down"), () => this.move_table(t, "down"));
			button(__("Edit Table"), () => frappe.set_route("Form", "SP Price Table", t.name));
		}
		if (t.notes) $wrap.append(`<div class="sp-pb-notes text-muted">${esc(t.notes)}</div>`);

		const head = [__("Item"), __("Model"), __("Unit")]
			.concat(columns.map((c) => c.label))
			.concat([__("Date")])
			.concat(sees_cost ? [__("Supplier")] : [])
			.concat([__("Notes"), ""]);
		const $table = $(`<table class="table table-bordered table-hover sp-price-table">
			<thead><tr>${head.map((h) => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody></tbody></table>`);
		// the rule row under the column titles, as the sheet writes it (0.25 → 25%)
		if (columns.some((c) => t[c.rule])) {
			const pct = (v) => (v ? `${Math.round(v * 100 * 100) / 100}%` : "");
			const cells = ["", "", ""].concat(columns.map((c) => pct(t[c.rule]))).concat(sees_cost ? ["", "", "", ""] : ["", "", ""]);
			$table.find("thead").append(`<tr class="sp-pb-rule">${cells.map((v) => `<td>${esc(v)}</td>`).join("")}</tr>`);
		}
		const $tbody = $table.find("tbody");
		t.rows.forEach((row) => $tbody.append(this.render_book_row(row, t, columns, sees_cost)));
		if (!t.rows.length) {
			$tbody.append(`<tr><td colspan="${head.length}" class="text-muted">${esc(__("No items in this table yet."))}</td></tr>`);
		}
		return $wrap.append($table);
	}

	render_book_row(row, t, columns, sees_cost) {
		const esc = frappe.utils.escape_html;
		const $tr = $('<tr class="sp-pb-row"></tr>').attr("data-item", row.item_code);
		$tr.append(`<td><a href="/desk/item/${encodeURIComponent(row.item_code)}">${esc(row.sp_name_ar || row.item_name || row.item_code)}</a></td>`);
		$tr.append(`<td><bdi>${esc(row.model || "")}</bdi></td>`);
		$tr.append(`<td>${esc(row.uom || "")}</td>`);
		columns.forEach((c) => {
			const value = row[c.value];
			const $td = $(`<td class="sp-price-cell"><bdi>${value == null ? "–" : format_currency(value)}</bdi></td>`);
			if (this.book.can_edit_prices) {
				$td.addClass("sp-editable")
					.attr("title", __("Click to change"))
					.on("click", () =>
						this.edit_price(row, c.key, { supplier: row.cost_supplier || t.supplier, on_saved: () => this.refresh_tab() })
					);
			}
			$tr.append($td);
		});
		// the date in the price list is the discount date (rules v6): the P1 date, else the sale price's
		const date = (sees_cost && row.cost_date) || row.btc_date || row.btb_date;
		$tr.append(`<td><bdi>${date ? frappe.datetime.str_to_user(date) : ""}</bdi></td>`);
		if (sees_cost) $tr.append(`<td><bdi>${esc(row.cost_supplier || row.list_supplier || "")}</bdi></td>`);
		$tr.append(`<td class="sp-pb-note">${esc(row.note || "")}</td>`);
		const $actions = $("<td></td>");
		$(`<button class="btn btn-xs btn-default">${__("History")}</button>`)
			.on("click", () => this.show_history(row))
			.appendTo($actions);
		$tr.append($actions);
		return $tr;
	}

	async move_table(t, direction) {
		await frappe.call({ method: `${SP_BOOK_API}.move_table`, type: "POST", args: { table: t.name, direction } });
		this.refresh_tab();
	}

	// --- All Items ----------------------------------------------------------------------------

	open_import() {
		const esc = frappe.utils.escape_html;
		const dialog = new frappe.ui.Dialog({
			title: __("Import Prices from Excel"),
			fields: [
				{
					fieldtype: "HTML",
					fieldname: "help",
					options: `<p>${esc(
						__("One row per item and supplier. Blank cells keep the old price; an empty date means today.")
					)}</p><p><a href="/api/method/${SP_PRICE_IMPORT_API}.get_import_template">${esc(
						__("Download the template")
					)}</a></p>`,
				},
				{ fieldtype: "Attach", fieldname: "file", label: __("Excel File"), reqd: 1 },
				{
					fieldtype: "Check",
					fieldname: "apply_rules",
					label: __("Update the prices worked out from these ones (pricing rules)"),
					default: 1,
				},
				{ fieldtype: "HTML", fieldname: "result" },
			],
			primary_action_label: __("Import"),
			primary_action: async (values) => {
				const { message: r } = await frappe.call({
					method: `${SP_PRICE_IMPORT_API}.import_prices`,
					type: "POST",
					args: { file_url: values.file, apply_rules: values.apply_rules },
					freeze: true,
					freeze_message: __("Importing prices…"),
				});
				const errors = (r.rows || [])
					.filter((row) => row.status === "Error")
					.map((row) => `<tr><td>${row.row}</td><td>${esc(row.item_code || "")}</td><td>${esc(row.message)}</td></tr>`)
					.join("");
				const summary = __("Saved: {0} · Unchanged: {1} · Errors: {2}", [r.saved, r.unchanged, r.errors]); // sp-allow-number: placeholders
				dialog.fields_dict.result.$wrapper.html(
					`<p>${esc(summary)}</p>` +
						(errors
							? `<table class="table table-bordered"><thead><tr><th>${esc(__("Row"))}</th><th>${esc(
									__("Code")
							  )}</th><th>${esc(__("Error"))}</th></tr></thead><tbody>${errors}</tbody></table>`
							: "")
				);
				this.refresh();
			},
		});
		dialog.show();
	}

	make_filters() {
		const on_change = frappe.utils.debounce(() => this.refresh(), 300); // sp-allow-number: typing delay in ms
		this.filters = {
			search: this.page.add_field({ fieldname: "search", fieldtype: "Data", label: __("Code or name"), change: on_change }),
			item_group: this.page.add_field({ fieldname: "item_group", fieldtype: "Link", options: "Item Group", label: __("Item Group"), change: on_change }),
			sp_price_age_category: this.page.add_field({ fieldname: "sp_price_age_category", fieldtype: "Link", options: "SP Price Category", label: __("Price Category"), change: on_change }),
			brand: this.page.add_field({ fieldname: "brand", fieldtype: "Link", options: "Brand", label: __("Brand"), change: on_change }),
			age_status: this.page.add_field({
				fieldname: "age_status",
				fieldtype: "Select",
				label: __("Price Status"),
				options: [""].concat(Object.keys(SP_AGE_CHIP)).map((value) => ({ value, label: value ? SP_AGE_CHIP[value].label : "" })),
				change: on_change,
			}),
		};
	}

	filter_values() {
		const values = { stale_first: this.stale_first ? 1 : 0 };
		Object.entries(this.filters).forEach(([key, field]) => {
			const value = field.get_value();
			if (value) values[key] = value;
		});
		return values;
	}

	async refresh_items(more = false) {
		// returns once the rows are drawn
		this.start = more ? this.start + SP_PAGE_LENGTH : 0;
		const { message } = await frappe.call(`${SP_PRICE_API}.get_rows`, {
			filters: this.filter_values(),
			start: this.start,
			page_length: SP_PAGE_LENGTH,
		});
		this.meta = message;
		this.rows = more ? this.rows.concat(message.rows) : message.rows;
		this.render();
	}

	columns() {
		return SP_PRICE_COLUMNS.filter(([key]) => this.meta.sees_cost || ["btb", "btc"].includes(key));
	}

	render() {
		const columns = this.columns();
		const head = [__("Code"), __("Name"), __("Price Category")]
			.concat(columns.map((c) => c[1]))
			.concat(this.meta.sees_cost ? [__("Margin %")] : [])
			.concat([__("Price Date"), ""]);
		const $table = $(`<table class="table table-bordered table-hover sp-price-table">
			<thead><tr>${head.map((h) => `<th>${frappe.utils.escape_html(h)}</th>`).join("")}</tr></thead>
			<tbody></tbody></table>`);
		const $tbody = $table.find("tbody");
		this.rows.forEach((row) => $tbody.append(this.render_row(row, columns)));
		this.$body.empty().append($table);
		if (!this.rows.length) {
			this.$body.append(`<p class="text-muted">${__("No items match these filters.")}</p>`);
		}
		if (this.rows.length < this.meta.total) {
			$(`<button class="btn btn-default btn-sm">${__("Load more")}</button>`)
				.on("click", () => this.refresh(true))
				.appendTo(this.$body);
		}
		this.$body.append(
			`<p class="text-muted small">${__("{0} of {1} items", [this.rows.length, this.meta.total])}</p>`
		);
	}

	render_row(row, columns) {
		const $tr = $("<tr></tr>").attr("data-item", row.item_code);
		$tr.append(`<td><a href="/desk/item/${encodeURIComponent(row.item_code)}">${frappe.utils.escape_html(row.item_code)}</a></td>`);
		$tr.append(`<td>${frappe.utils.escape_html(row.sp_name_ar || row.item_name || "")}</td>`);
		$tr.append(`<td>${frappe.utils.escape_html(row.category || "")}</td>`);
		columns.forEach(([key, _label, value_field, date_field, supplier_field]) => {
			const $td = $('<td class="sp-price-cell"></td>');
			const value = row[value_field];
			$td.append(`<div><bdi>${value == null ? "–" : format_currency(value)}</bdi></div>`);
			// date and supplier on their own lines, isolated so Latin names do not jumble the RTL line
			if (row[date_field]) {
				$td.append(`<div class="text-muted small"><bdi>${frappe.datetime.str_to_user(row[date_field])}</bdi></div>`);
			}
			if (supplier_field && row[supplier_field]) {
				$td.append(`<div class="text-muted small"><bdi>${frappe.utils.escape_html(row[supplier_field])}</bdi></div>`);
			}
			if (this.meta.can_edit) {
				$td.addClass("sp-editable").attr("title", __("Click to change")).on("click", () => this.edit_price(row, key));
			}
			$tr.append($td);
		});
		if (this.meta.sees_cost) {
			$tr.append(`<td>${row.margin_pct == null ? "–" : frappe.utils.escape_html(String(row.margin_pct)) + "%"}</td>`);
		}
		const chip = SP_AGE_CHIP[row.age_status] || SP_AGE_CHIP.no_price;
		const clock = row.age_status === "stale" ? `${frappe.utils.icon("es-line-time", "xs")} ` : "";
		const since = row.age_date ? ` · ${frappe.datetime.str_to_user(row.age_date)}` : "";
		$tr.append(`<td><span class="indicator-pill ${chip.color}">${clock}${chip.label}${since}</span></td>`);
		const $actions = $("<td></td>");
		$(`<button class="btn btn-xs btn-default">${__("History")}</button>`)
			.on("click", () => this.show_history(row))
			.appendTo($actions);
		$tr.append($actions);
		return $tr;
	}

	edit_price(row, key, opts = {}) {
		// opts.supplier: a table's supplier for the buying prices; opts.on_saved: redraw after saving
		const [, label, value_field, , supplier_field] = SP_PRICE_COLUMNS.find((c) => c[0] === key);
		const current = row[value_field];
		const cost_side = ["list", "cost"].includes(key);
		const dialog = new frappe.ui.Dialog({
			title: __("{0}: {1}", [row.item_code, label]),
			fields: [
				{ fieldname: "rate", fieldtype: "Currency", label: __("New price"), reqd: 1, default: current },
				{ fieldname: "price_date", fieldtype: "Date", label: __("Price date"), reqd: 1, default: frappe.datetime.get_today() },
				{
					fieldname: "supplier",
					fieldtype: "Link",
					options: "Supplier",
					label: __("Supplier"),
					hidden: cost_side ? 0 : 1,
					default: cost_side ? opts.supplier || row[supplier_field] : null,
				},
				{
					fieldname: "reason",
					fieldtype: "Small Text",
					label: __("Reason"),
					reqd: current == null ? 0 : 1,
					description: current == null ? "" : __("Old price: {0}", [format_currency(current)]),
				},
				{
					fieldname: "apply_rules",
					fieldtype: "Check",
					label: __("Update the prices worked out from this one (pricing rules)"),
					default: 1,
				},
			],
			primary_action_label: __("Save"),
			primary_action: async (values) => {
				const { message } = await frappe.call({
					method: `${SP_PRICE_API}.update_prices`,
					type: "POST",
					args: {
						item_code: row.item_code,
						values: { [key]: values.rate },
						reason: values.reason,
						supplier: values.supplier,
						price_date: values.price_date,
						apply_rules: values.apply_rules,
					},
					freeze: true,
				});
				dialog.hide();
				if (opts.on_saved) {
					opts.on_saved();
				} else {
					Object.assign(row, message.row);
					this.render();
				}
				const derived = Object.keys(message.derived || {});
				frappe.show_alert({
					message: derived.length ? __("Saved. Also updated: {0}", [derived.join(", ").toUpperCase()]) : __("Saved"),
					indicator: "green",
				});
			},
		});
		dialog.show();
	}

	async show_history(row) {
		const { message } = await frappe.call(`${SP_PRICE_API}.price_history`, { item_code: row.item_code });
		const lines = (message || []).map(
			(e) => `<tr>
				<td>${frappe.datetime.str_to_user(e.at)}</td>
				<td>${frappe.utils.escape_html(e.user_name || e.user)}</td>
				<td><bdi>${frappe.utils.escape_html(e.price_list_label)}</bdi>${e.supplier ? ` · <bdi>${frappe.utils.escape_html(e.supplier)}</bdi>` : ""}</td>
				<td><bdi>${e.old == null ? "" : format_currency(e.old)}</bdi></td>
				<td><bdi>${format_currency(e.new)}</bdi></td>
				<td>${frappe.utils.escape_html(e.reason || "")}</td>
			</tr>`
		);
		const dialog = new frappe.ui.Dialog({ title: __("Price history: {0}", [row.item_code]), size: "large" });
		dialog.$body.html(
			lines.length
				? `<table class="table table-bordered"><thead><tr>
					<th>${__("When")}</th><th>${__("Who")}</th><th>${__("Price")}</th><th>${__("Old Value")}</th><th>${__("New Value")}</th><th>${__("Reason")}</th>
					</tr></thead><tbody>${lines.join("")}</tbody></table>`
				: `<p class="text-muted">${__("No price changes yet.")}</p>`
		);
		dialog.show();
	}
}
