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
const SP_ITEMS_API = "smart_power.sp_stock.price_items";
const SP_ALL_ITEMS = "__all__";
// the sheet's column order: customer, companies, Smart Power, list; with each column's rule field
const SP_BOOK_KEYS = [
	["btc", "rule_btc"],
	["btb", "rule_btb"],
	["cost", "rule_p1"],
	["list", "rule_list"],
];
// printing: in a pumps tab the motor column is left out until the user ticks it (Eng. Mohamed's
// rule for printing the pumps' price list); the model column's name
// (smart_power.sp_stock.price_book.MODEL_COLUMN)
const SP_PRINT_PUMPS = /طلمبات/;
const SP_PRINT_HIDDEN = ["MOTOR"];
const SP_PRINT_MODEL = "__model__";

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
		// .sp-pb-scroll: a wide table scrolls right and left with its own bar at the bottom of the screen,
		// and the item, its model and the prices stay in sight (Eng. Mohamed, 21-12-2026)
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
			.sp-pb-spec { direction: ltr; text-align: center; white-space: nowrap; }
			.sp-pb-rule.sp-editable { cursor: pointer; }
			.sp-pb-note.sp-editable { cursor: pointer; }
			.sp-pb-tab-delete { margin-inline-start: 8px; color: #c0392b; font-weight: bold; cursor: pointer; }
			.sp-pb-tab-new { color: #1f4678; font-weight: bold; cursor: pointer; }
			.sp-pb-scroll { overflow: auto; max-height: calc(100vh - 160px); border: 1px solid var(--border-color); }
			.sp-pb-scroll .sp-price-table { margin-bottom: 0; }
			.sp-pb-scroll thead { position: sticky; top: 0; z-index: 2; } /* sp-allow-number: over the pinned cells */
			.sp-pb-scroll thead th, .sp-pb-scroll thead td { background: var(--subtle-fg, #f4f5f6); }
			.sp-pb-scroll .sp-pb-pin { position: sticky; z-index: 1; background: var(--card-bg, #fff); }
			.sp-pb-scroll thead .sp-pb-pin { z-index: 3; background: var(--subtle-fg, #f4f5f6); } /* sp-allow-number: over both */
			.sp-pb-scroll .sp-pb-pin-start { box-shadow: inset -1px 0 0 var(--border-color); }
			.sp-pb-scroll .sp-pb-pin-end { box-shadow: inset 1px 0 0 var(--border-color); }
			.sp-pb-scroll .sp-pb-item { min-width: 220px; max-width: 340px; }
			.sp-price-cell { white-space: nowrap; }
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
				if (this.book.can_sync) {
					this.page
						.add_inner_button(__("Update from Drive"), () => smart_power.price_sync.start(() => this.refresh()))
						.addClass("btn-primary-light");
				}
				this.page.add_inner_button(__("Import from Excel"), () => this.open_import());
			}
			if (this.book.can_copy) this.page.add_inner_button(`💾 ${__("Full Copy to the Device")}`, () => this.full_copy());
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
			const $tab = $(`<li class="nav-item"><a class="nav-link ${t.name === this.view ? "active" : ""}">${esc(t.label)}</a></li>`)
				.on("click", () => {
					this.view = t.name;
					this.render_nav();
					this.refresh();
				})
				.appendTo(this.$nav);
			// the tab open is deleted from its own ×, by the admin (Eng. Mohamed, 21-12-2026)
			if (t.name === this.view && t.name !== SP_ALL_ITEMS && this.book.can_delete_tab) {
				$(`<span class="sp-pb-tab-delete" title="${esc(__("Delete This Tab"))}">×</span>`)
					.on("click", (e) => {
						e.stopPropagation();
						this.delete_tab(t.name);
					})
					.appendTo($tab.find("a"));
			}
		});
		// a new tab, after the others (21-12-2026)
		if (this.book.can_add_tab) {
			$(`<li class="nav-item"><a class="nav-link sp-pb-tab-new">+ ${esc(__("New Tab"))}</a></li>`)
				.on("click", () => this.add_tab())
				.appendTo(this.$nav);
		}
		// the filters belong to All Items; a tab has its own search box
		Object.values(this.filters).forEach((field) => field.$wrapper.toggle(this.view === SP_ALL_ITEMS));
	}

	add_tab() {
		frappe.prompt(
			{ fieldname: "name", label: __("Tab Name"), fieldtype: "Data", reqd: 1 },
			async ({ name }) => {
				const { message } = await frappe.call({ method: `${SP_BOOK_API}.add_tab`, type: "POST", args: { name } });
				this.view = message;
				this.load_tabs();
			},
			__("New Tab"),
			__("Add")
		);
	}

	delete_tab(tab) {
		const esc = frappe.utils.escape_html;
		const count = (this.book.tabs.find((t) => t.name === tab) || {}).tables || 0;
		const question = count
			? __("Delete the tab {0} with its {1} tables? The items and their prices stay in the system.", [esc(tab).bold(), count])
			: __("Delete the tab {0}?", [esc(tab).bold()]);
		frappe.confirm(question, async () => {
			await frappe.call({ method: `${SP_BOOK_API}.delete_tab`, type: "POST", args: { tab }, freeze: true });
			this.view = null;
			this.load_tabs();
		});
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
		$(`<button class="btn btn-sm btn-default">${esc(__("Print"))}</button>`)
			.on("click", () => this.print_tables())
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
		this.pin_columns();
	}

	// a column stays in sight by sitting at the sum of the widths of the pinned columns before it; worked out
	// once the tables are shown, and again when the screen changes size
	pin_columns() {
		if (!this.pin_on_resize) {
			this.pin_on_resize = true;
			$(window).on("resize", frappe.utils.debounce(() => this.pin_columns(), 200)); // sp-allow-number: ms
		}
		this.$body.find(".sp-price-table:visible").each((_i, table) => {
			const pins = $(table).data("pins");
			if (!pins) return;
			$(table).find(".sp-pb-pin").removeClass("sp-pb-pin sp-pb-pin-start sp-pb-pin-end").css({ left: "", right: "" });
			// the table's own side: a spec column's heading is written left to right in an Arabic table, so
			// "inline start" there is the other side
			const [near, far] = getComputedStyle(table).direction === "rtl" ? ["right", "left"] : ["left", "right"];
			const widths = Array.from(table.rows[0].cells).map((cell) => cell.getBoundingClientRect().width);
			const count = widths.length;
			const sum = (list) => list.reduce((a, b) => a + b, 0);
			// the item, its model and unit pinned on the right while the pinned columns leave room to scroll
			// the rest (a narrow screen pins fewer, the unit first); the prices held in sight from both sides
			const first_price = pins.first_price;
			const last_price = first_price + pins.prices;
			const room = table.parentElement.clientWidth * 0.75; // sp-allow-number: share of the screen pinned
			const prices = sum(widths.slice(first_price, last_price));
			let start = pins.start;
			while (start > 0 && prices + sum(widths.slice(0, start)) > room) start -= 1;
			const pin_prices = prices <= room;
			const place = (cell, index) => {
				if (index < start) {
					const at = sum(widths.slice(0, index));
					$(cell).addClass("sp-pb-pin").toggleClass("sp-pb-pin-start", index === start - 1).css(near, at);
				} else if (pin_prices && index >= first_price && index < last_price) {
					const before = sum(widths.slice(0, start)) + sum(widths.slice(first_price, index));
					const after = sum(widths.slice(index + 1, last_price));
					$(cell)
						.addClass("sp-pb-pin")
						.toggleClass("sp-pb-pin-end", index === last_price - 1)
						.css({ [near]: before, [far]: after });
				}
			};
			Array.from(table.rows).forEach((tr) => {
				if (tr.cells.length === count) Array.from(tr.cells).forEach(place);
			});
		});
	}

	book_columns(sees_cost) {
		return SP_BOOK_KEYS.filter(([key]) => sees_cost || ["btb", "btc"].includes(key)).map(([key, rule]) => {
			const [, label, value] = SP_PRICE_COLUMNS.find((c) => c[0] === key);
			return { key, rule, label, value };
		});
	}

	// «a | b | c» lines (a table's spec column titles, an item's values) → cells
	spec_lines(text) {
		return (text || "")
			.split("\n")
			.map((line) => line.split("|").map((cell) => cell.trim()))
			.filter((line) => line.some(Boolean));
	}

	render_book_table(t, sees_cost) {
		const esc = frappe.utils.escape_html;
		const columns = this.book_columns(sees_cost);
		// the table's own columns between the item and the prices: the pumps' flow table
		const spec_head = this.spec_lines(t.spec_columns);
		const n_specs = Math.max(0, ...spec_head.map((line) => line.length));
		const fit = (cells) => cells.concat(Array(n_specs).fill("")).slice(0, n_specs);
		t.spec_head = spec_head.map(fit);
		t.fit_specs = (text) => fit(this.spec_lines(text)[0] || []);
		const $wrap = $('<div class="sp-pb-table"></div>').attr("data-table", t.name);
		const $head = $('<div class="sp-pb-head"></div>').appendTo($wrap);
		$head.append(`<span class="sp-pb-title">${esc(t.title)}</span>`);
		// the title line has the table's name only (الخلايا، الفيوزات، القواطع …): no supplier beside it
		// (Eng. Mohamed, 20-12-2026), no date and no discount, as each price shows its own date and
		// supplier and the discounts are under the column titles (12-12-2026)
		if (this.book.can_edit) {
			const $actions = $('<span class="sp-pb-actions"></span>').appendTo($head);
			const button = (label, action) =>
				$(`<button class="btn btn-xs btn-default" style="margin-inline-start: 4px;">${esc(label)}</button>`)
					.on("click", action)
					.appendTo($actions);
			button(`+ ${__("Add an Item")}`, () => this.add_item(t));
			button(__("Move Up"), () => this.move_table(t, "up"));
			button(__("Move Down"), () => this.move_table(t, "down"));
			if (sees_cost) button(__("Discounts"), () => this.edit_discounts(t));
			button(__("Edit Table"), () => frappe.set_route("Form", "SP Price Table", t.name));
			if (spec_head.length) button(__("Delete a Column"), () => this.delete_column(t));
			if (this.book.can_delete) button(__("Delete the Table"), () => this.delete_table(t));
		}
		if (t.notes) $wrap.append(`<div class="sp-pb-notes text-muted">${esc(t.notes)}</div>`);

		// on the screen what matters comes first: the item, its model, its unit and the prices; the rest
		// (the specs, date, supplier and notes) after them on the left. In the pumps' tabs the flow table
		// stays between the unit and the prices, as the pump is picked by it (Eng. Mohamed, 21-12-2026).
		// The print keeps its own order (the unit before the prices, the prices last: 20-12-2026).
		const blank = (count) => Array(count).fill("");
		const details = [__("Date")].concat(sees_cost ? [__("Supplier")] : [], [__("Notes")]);
		const flow_first = SP_PRINT_PUMPS.test(this.view || "");
		const lay = (lead, specs, prices, rest, buttons) =>
			flow_first ? lead.concat(specs, prices, rest, buttons) : lead.concat(prices, specs, rest, buttons);
		t.lay = lay;
		const lead_blank = blank(3); // sp-allow-number: item, model, unit
		const labels = columns.map((c) => c.label);
		const head = lay([__("Item"), __("Model"), __("Unit")], t.spec_head[0] || blank(n_specs), labels, details, [""]);
		const $table = $(`<table class="table table-bordered table-hover sp-price-table">
			<thead><tr>${head.map((h) => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody></tbody></table>`);
		// the flow table's other title lines (m3/h, L/S), under the first
		t.spec_head.slice(1).forEach((line) => {
			// only the flow table's own cells read left to right (m3/h, 0, 12 …)
			const spec = line.map((v) => `<th class="sp-pb-spec">${esc(v)}</th>`);
			const empty = (count) => blank(count).map(() => "<th></th>");
			const cells = lay(empty(3), spec, empty(columns.length), empty(details.length), empty(1)); // sp-allow-number: item, model, unit
			$table.find("thead").append(`<tr>${cells.join("")}</tr>`);
		});
		// the discounts under the column titles, as the sheet writes them (0.25 → 25%); a click changes them
		if (columns.some((c) => t[c.rule])) {
			const pct = (v) => (v ? `${Math.round(v * 100 * 100) / 100}%` : "");
			const discounts = columns.map((c) => pct(t[c.rule]));
			const cells = lay(lead_blank, blank(n_specs), discounts, blank(details.length), blank(1));
			const $rule = $(`<tr class="sp-pb-rule">${cells.map((v) => `<td>${esc(v)}</td>`).join("")}</tr>`);
			if (this.book.can_edit && sees_cost) {
				$rule.addClass("sp-editable").attr("title", __("Click to change the discounts")).on("click", () => this.edit_discounts(t));
			}
			$table.find("thead").append($rule);
		}
		const $tbody = $table.find("tbody");
		t.rows.forEach((row) => $tbody.append(this.render_book_row(row, t, columns, sees_cost)));
		if (!t.rows.length) {
			$tbody.append(`<tr><td colspan="${head.length}" class="text-muted">${esc(__("No items in this table yet."))}</td></tr>`);
		}
		$table.find("tbody tr.sp-pb-row").each((_i, tr) => $(tr).children().first().addClass("sp-pb-item"));
		// the item, its model and unit pinned on the right, and the prices kept in sight (21-12-2026)
		const first_price = 3 + (flow_first ? n_specs : 0); // sp-allow-number: item, model, unit
		$table.data("pins", { start: 3, first_price, prices: columns.length }); // sp-allow-number: item, model, unit
		return $wrap.append($('<div class="sp-pb-scroll"></div>').append($table));
	}

	render_book_row(row, t, columns, sees_cost) {
		const esc = frappe.utils.escape_html;
		const $tr = $('<tr class="sp-pb-row"></tr>').attr("data-item", row.item_code);
		// the item as the price list words it, else its name
		const name = row.description || row.sp_name_ar || row.item_name || row.item_code;
		// the cells by kind, laid in the table's order (t.lay: Eng. Mohamed, 21-12-2026)
		const lead = [
			$(`<td><a href="/desk/item/${encodeURIComponent(row.item_code)}">${esc(name)}</a></td>`),
			$(`<td><bdi>${esc(row.model || "")}</bdi></td>`),
			// the unit in words: «عدد», never «Nos» (Eng. Mohamed, 20-12-2026)
			$(`<td>${esc(row.uom ? __(row.uom) : "")}</td>`),
		];
		const specs = t.fit_specs(row.specs).map((cell) => $(`<td class="sp-pb-spec"><bdi>${esc(cell)}</bdi></td>`));
		// the price's date (the discount date in the price list, rules v6: the P1 date, else the sale
		// price's), the supplier and the note
		const date = (sees_cost && row.cost_date) || row.btc_date || row.btb_date;
		const $note = $(`<td class="sp-pb-note">${esc(row.note || "")}</td>`);
		const $date = $(`<td style="white-space: nowrap;"><bdi>${date ? frappe.datetime.str_to_user(date) : ""}</bdi></td>`);
		const $supplier = sees_cost ? [$(`<td><bdi>${esc(row.cost_supplier || row.list_supplier || "")}</bdi></td>`)] : [];
		const rest = [$date].concat($supplier, [$note]);
		const prices = [];
		// the note is written here, by a click, by those who edit the list (Eng. Mohamed, 12-12-2026)
		if (this.book.can_edit && row.row_name) {
			$note
				.addClass("sp-editable")
				.attr("title", __("Click to write a note"))
				.on("click", () => this.edit_note(row, $note));
		}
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
			prices.push($td);
		});
		const $actions = $('<td style="white-space: nowrap;"></td>');
		$(`<button class="btn btn-xs btn-default">${__("History")}</button>`)
			.on("click", () => this.show_history(row))
			.appendTo($actions);
		// a row is taken out of its table here; the item and its prices stay (20-12-2026)
		if (this.book.can_edit && row.row_name) {
			$(`<button class="btn btn-xs btn-default" style="margin-inline-start: 4px;">${__("Delete")}</button>`)
				.on("click", () => this.delete_row(row))
				.appendTo($actions);
		}
		$tr.append(t.lay(lead, specs, prices, rest, [$actions]));
		return $tr;
	}

	// A whole item added to a table with its prices: one of the system's, or a new one
	// (smart_power.sp_stock.price_items, Eng. Mohamed, 28-12-2026)
	add_item(t) {
		const like = t.rows[t.rows.length - 1] || {};
		const make = this.book.can_make_item;
		const fresh = "eval:!doc.item_code";
		const field = (fieldtype, fieldname, label, more) => ({ fieldtype, fieldname, label, ...more });
		const is_new = (fieldtype, fieldname, label, more) =>
			field(fieldtype, fieldname, label, { hidden: make ? 0 : 1, depends_on: fresh, ...more });
		const must = make ? { mandatory_depends_on: fresh } : {};
		const price = (key, label) => field("Currency", key, label);
		const sees_cost = this.book.sees_cost;
		const dialog = new frappe.ui.Dialog({
			title: __("Add an Item: {0}", [t.title]),
			fields: [
				field("Link", "item_code", __("An Item on the System"), {
					options: "Item",
					reqd: make ? 0 : 1,
					description: make ? __("Leave it empty to write a new item.") : "",
				}),
				is_new("Small Text", "item_name", __("The New Item's Name"), must),
				is_new("Section Break", "new_section", ""),
				is_new("Data", "model", __("Model")),
				is_new("Link", "brand", __("Brand"), { options: "Brand", default: like.brand }),
				is_new("Column Break", "new_column", ""),
				is_new("Link", "item_group", __("Item Group"), {
					options: "Item Group",
					default: like.item_group,
					get_query: () => ({ filters: { is_group: 0 } }),
					...must,
				}),
				is_new("Link", "uom", __("Unit"), { options: "UOM", default: like.uom, ...must }),
				...(this.book.can_edit_prices
					? [
							field("Section Break", "price_section", __("Prices")),
							price("btc", __("Customer Price")),
							price("btb", __("Companies Price")),
							field("Column Break", "price_column", ""),
							...(sees_cost ? [price("cost", __("Smart Power Price")), price("list", __("List Price"))] : []),
							field("Date", "price_date", __("Price Date"), { default: frappe.datetime.get_today() }),
						]
					: []),
				field("Section Break", "more_section", ""),
				...(sees_cost ? [field("Link", "supplier", __("Supplier"), { options: "Supplier", default: t.supplier })] : []),
				field("Small Text", "note", __("Notes")),
			],
			primary_action_label: __("Add"),
			primary_action: async (values) => {
				await frappe.call({
					method: `${SP_ITEMS_API}.add_item`,
					type: "POST",
					args: { table: t.name, values },
					freeze: true,
					btn: dialog.get_primary_btn(),
				});
				dialog.hide();
				frappe.show_alert({ message: __("Added to {0}", [t.title]), indicator: "green" });
				this.refresh_tab();
			},
		});
		dialog.show();
	}

	// Deleting a row: out of its table only, or the whole item off the system
	delete_row(row) {
		if (!this.book.can_delete_item) return this.take_out(row);
		const name = row.description || row.sp_name_ar || row.item_name || row.item_code;
		const [here, all] = [__("From This Table Only"), __("The Whole Item, from the System")];
		const dialog = new frappe.ui.Dialog({
			title: __("Delete an Item"),
			fields: [
				{ fieldtype: "HTML", fieldname: "name", options: `<p>${frappe.utils.escape_html(name).bold()}</p>` },
				{ fieldtype: "Select", fieldname: "what", label: __("Delete It"), options: [here, all], default: here, reqd: 1 },
			],
			primary_action_label: __("Delete"),
			primary_action: ({ what }) => {
				dialog.hide();
				what === all ? this.delete_item(row, name) : this.take_out(row);
			},
		});
		dialog.show();
	}

	delete_item(row, name) {
		const question = __("Delete {0} with its prices, from every table and from the system? If a quote or an order has it, it stays there and is hidden from new ones.", [
			frappe.utils.escape_html(name).bold(),
		]);
		frappe.confirm(question, async () => {
			const { message } = await frappe.call({
				method: `${SP_ITEMS_API}.delete_item`,
				type: "POST",
				args: { item_code: row.item_code },
				freeze: true,
			});
			const told = message === "Disabled" ? __("Off the price list, and kept in its old quotes") : __("The item is deleted");
			frappe.show_alert({ message: told, indicator: "green" });
			this.refresh_tab();
		});
	}

	// Taking out a row, a column or a table (smart_power.sp_stock.price_book, Eng. Mohamed, 20-12-2026)
	take_out(row) {
		const name = row.description || row.sp_name_ar || row.item_name || row.item_code;
		frappe.confirm(__("Take {0} out of this table? The item and its prices stay in the system.", [frappe.utils.escape_html(name).bold()]), async () => {
			await frappe.call({ method: `${SP_BOOK_API}.delete_row`, type: "POST", args: { row: row.row_name } });
			this.refresh_tab();
		});
	}

	delete_column(t) {
		const names = [...new Set(t.spec_head.flatMap((line) => line).filter(Boolean))];
		const dialog = new frappe.ui.Dialog({
			title: __("Delete a Column: {0}", [t.title]),
			fields: [
				{
					fieldtype: "Select",
					fieldname: "column",
					label: __("Column"),
					options: names,
					reqd: 1,
					description: __("The column goes from the table's titles and from every row."),
				},
			],
			primary_action_label: __("Delete"),
			// asked again before it goes (Eng. Mohamed, 21-12-2026)
			primary_action: ({ column }) => {
				const question = __("Delete the column {0} from {1} and from every row?", [
					frappe.utils.escape_html(column).bold(),
					frappe.utils.escape_html(t.title).bold(),
				]);
				frappe.confirm(question, async () => {
					await frappe.call({ method: `${SP_BOOK_API}.delete_column`, type: "POST", args: { table: t.name, column } });
					dialog.hide();
					this.refresh_tab();
				});
			},
		});
		dialog.show();
	}

	delete_table(t) {
		frappe.confirm(
			__("Delete the table {0} with its {1} rows? The items and their prices stay in the system.", [frappe.utils.escape_html(t.title).bold(), t.rows.length]),
			async () => {
				await frappe.call({ method: `${SP_BOOK_API}.delete_table`, type: "POST", args: { table: t.name } });
				this.refresh_tab();
			}
		);
	}

	async move_table(t, direction) {
		await frappe.call({ method: `${SP_BOOK_API}.move_table`, type: "POST", args: { table: t.name, direction } });
		this.refresh_tab();
	}

	// One item's note in its table (smart_power.sp_stock.price_book.set_note): an empty note clears it.
	edit_note(row, $cell) {
		const name = row.description || row.sp_name_ar || row.item_name || row.item_code;
		frappe.prompt(
			[{ fieldtype: "Small Text", fieldname: "note", label: __("Notes"), default: row.note || "" }],
			async (values) => {
				const { message } = await frappe.call({
					method: `${SP_BOOK_API}.set_note`,
					type: "POST",
					args: { row: row.row_name, note: values.note || "" },
				});
				row.note = message;
				$cell.text(message);
			},
			__("Note: {0}", [name]),
			__("Save")
		);
	}

	// A table's discounts on the list price, as the sheet writes them under the column titles. The
	// prices worked out from them are shown old → new before anything is saved.
	edit_discounts(t) {
		const esc = frappe.utils.escape_html;
		const pct = (v) => Math.round((v || 0) * 100 * 100) / 100;
		const keys = [
			["btc", "rule_btc", "calc_btc", __("Customer Price")],
			["btb", "rule_btb", "calc_btb", __("Companies Price")],
			["cost", "rule_p1", "calc_p1", __("Smart Power Price")],
		];
		const fields = [];
		keys.forEach(([key, rule, calc, label]) => {
			fields.push({
				fieldtype: "Float",
				fieldname: key,
				label: __("Discount %: {0}", [label]),
				default: pct(t[rule]),
				description: t[calc] ? __("The price is worked out from the list price less this discount.") : __("This price is not worked out from the discount in this table."),
			});
		});
		fields.push(
			{ fieldtype: "Date", fieldname: "discount_date", label: __("Discount Date"), default: t.discount_date || frappe.datetime.get_today() },
			{ fieldtype: "Data", fieldname: "reason", label: __("Reason") },
			{ fieldtype: "HTML", fieldname: "preview" }
		);
		const args = (values, save) => ({
			table: t.name,
			discounts: JSON.stringify({ btc: values.btc, btb: values.btb, cost: values.cost }),
			discount_date: values.discount_date,
			reason: values.reason || "",
			save: save ? 1 : 0,
		});
		const labels = Object.fromEntries(keys.map(([key, , , label]) => [key, label]));
		const show = (changes) => {
			if (!changes.length) {
				dialog.fields_dict.preview.$wrapper.html(`<p class="text-muted">${esc(__("No price changes."))}</p>`);
				return;
			}
			const money = (v) => (v == null ? "–" : format_currency(v));
			const body = changes
				.map((c) => `<tr><td>${esc(c.description)}</td><td>${esc(labels[c.key])}</td><td><bdi>${money(c.old)}</bdi></td><td><bdi>${money(c.new)}</bdi></td></tr>`)
				.join("");
			dialog.fields_dict.preview.$wrapper.html(
				`<p>${esc(__("{0} prices will change:", [changes.length]))}</p>
				<div style="max-height: 320px; overflow: auto;"><table class="table table-bordered table-sm">
				<thead><tr><th>${esc(__("Item"))}</th><th>${esc(__("Price"))}</th><th>${esc(__("Now"))}</th><th>${esc(__("After"))}</th></tr></thead>
				<tbody>${body}</tbody></table></div>`
			);
		};
		const dialog = new frappe.ui.Dialog({
			title: __("Discounts: {0}", [t.title]),
			fields,
			secondary_action_label: __("Show the New Prices"),
			secondary_action: async () => {
				const { message } = await frappe.call({ method: `${SP_BOOK_API}.set_discounts`, type: "POST", args: args(dialog.get_values(true), false) });
				show(message.changes);
			},
			primary_action_label: __("Save"),
			primary_action: async (values) => {
				const { message } = await frappe.call({
					method: `${SP_BOOK_API}.set_discounts`,
					type: "POST",
					args: args(values, true),
					freeze: true,
				});
				dialog.hide();
				frappe.show_alert({ message: __("Saved. {0} prices changed.", [message.changes.length]), indicator: "green" });
				this.refresh_tab();
			},
		});
		dialog.show();
	}

	// Print some tables of this tab with the price columns picked, the items worded as the price list
	// words them, and the tables' spec columns (smart_power.sp_stock.price_book.print_tables). The
	// user picks the tables, the prices, the columns and the rows; the choice of prices and columns is
	// kept for the tab.
	print_tables() {
		const esc = frappe.utils.escape_html;
		const data = this.tab_data;
		if (!data || !data.tables.length) return;
		const prices = [
			["btc", __("Customer Price")],
			["btb", __("Companies Price")],
		].concat(data.sees_cost ? [["cost", __("Smart Power Price")], ["list", __("List Price")]] : []);
		const picked = (this.picked || {})[this.view];
		const memory = `sp_price_print_hidden:${this.view}`;
		// the columns this user left out last time in this tab, else the rule's
		const kept = JSON.parse(localStorage.getItem(memory) || "null");
		const last = Array.isArray(kept) ? { hide: kept } : kept || {};
		const hidden = new Set(last.hide || (SP_PRINT_PUMPS.test(this.view) ? SP_PRINT_HIDDEN : []));
		const offered = (list, keys) => keys.filter((key) => list.some(([value]) => value === key));
		const shown_prices = new Set(offered(prices, last.prices || ["btc"]));
		// the other columns, before the prices: the price is the last column on the left, and the unit
		// is printed unless taken off (smart_power.sp_stock.price_book.PRINT_EXTRAS, 20-12-2026)
		const extras = [
			["unit", __("Unit")],
			["date", __("Date")],
		].concat(data.sees_cost ? [["supplier", __("Supplier")]] : [], [["notes", __("Notes")]]);
		const shown_extras = new Set(offered(extras, last.extras || ["unit"]));
		// what is printed: the price list, or a supply-only quote when only some of a table's items are
		// ticked (Eng. Mohamed, 12-12-2026). null: worked out from the rows, until the user picks one.
		let kind = null;
		const chosen = new Set(data.tables.filter((t) => !picked || t.name === picked).map((t) => t.name));
		const dialog = new frappe.ui.Dialog({
			title: __("Print the Price List"),
			size: "large",
			fields: [{ fieldtype: "HTML", fieldname: "choices" }],
			primary_action_label: __("Print"),
			primary_action: async () => {
				const args = choices();
				if (!args) return;
				// the window opens before the call, so the browser does not take it for a pop-up
				const win = window.open("", "_blank");
				const { message } = await frappe.call({ method: `${SP_BOOK_API}.print_tables`, args, freeze: true });
				win.document.open();
				win.document.write(message);
				win.document.close();
				dialog.hide();
				// the page is «complete» at once, but its paper's pictures (the header, and the footer
				// under the page numbers) load after: printing before them printed a list without
				// them (Eng. Mohamed, 12-12-2026). Print once every picture is ready.
				const pictures = [...win.document.images];
				const footer = /url\("(data:image\/[^"]+)"\)/.exec(message);
				if (footer) {
					const pic = new win.Image();
					pic.src = footer[1];
					pictures.push(pic);
				}
				await Promise.all(pictures.map((pic) => pic.decode().catch(() => null)));
				win.requestAnimationFrame(() => win.print());
			},
		});
		// the tables, then the columns of the tables ticked, then their rows
		const draw = () => {
			const $box = dialog.fields_dict.choices.$wrapper.empty();
			const tick = (cls, value, label, checked, extra = "") =>
				`<label style="display: block; margin: 2px 0;"><input type="checkbox" class="${cls}" value="${esc(value)}" ${extra} ${checked ? "checked" : ""}> ${esc(label)}</label>`;
			const $kind = $(`<div style="margin-bottom: 10px;"><b>${esc(__("Print as"))}</b></div>`).appendTo($box);
			[
				["list", __("Price List")],
				["quote", __("Supply Quotation Only")],
			].forEach(([value, label]) =>
				$kind.append(
					`<label style="margin-inline-end: 16px;"><input type="radio" name="sp-print-kind" class="sp-print-kind" value="${value}"> ${esc(label)}</label>`
				)
			);
			const $tables = $(`<div><b>${esc(__("Tables"))}</b></div>`).appendTo($box);
			data.tables.forEach((t) => $tables.append(tick("sp-print-table", t.name, t.title, chosen.has(t.name))));
			const picked_tables = data.tables.filter((t) => chosen.has(t.name));
			const names = [];
			picked_tables.forEach((t) => (t.spec_names || []).forEach((n) => n && !names.includes(n) && names.push(n)));
			const $columns = $(`<div style="margin-top: 10px;"><b>${esc(__("Columns"))}</b></div>`).appendTo($box);
			$columns.append(`<div class="text-muted small">${esc(__("The item and its description are always printed."))}</div>`);
			$columns.append(tick("sp-print-column", SP_PRINT_MODEL, __("Model"), !hidden.has(SP_PRINT_MODEL)));
			names.forEach((n) => $columns.append(tick("sp-print-column", n, n, !hidden.has(n))));
			prices.forEach(([value, label]) => $columns.append(tick("sp-print-price", value, label, shown_prices.has(value))));
			extras.forEach(([value, label]) => $columns.append(tick("sp-print-extra", value, label, shown_extras.has(value))));
			const $rows = $(`<div style="margin-top: 10px;"><b>${esc(__("Rows"))}</b></div>`).appendTo($box);
			picked_tables.forEach((t) => {
				const $group = $(`<details style="margin: 4px 0;"><summary>${esc(t.title)} (${t.rows.length})</summary></details>`).appendTo($rows);
				const $all = $(`<label style="display: block;"><input type="checkbox" checked> <i>${esc(__("All"))}</i></label>`).appendTo($group);
				t.rows.forEach((r) =>
					$group.append(tick("sp-print-row", r.item_code, r.description || r.sp_name_ar || r.item_name, true, `data-table="${esc(t.name)}"`))
				);
				$all.find("input").on("change", (e) => $group.find(".sp-print-row").prop("checked", e.target.checked).trigger("change"));
			});
			// some of a table's items only: a quote; all of them: the list
			const show_kind = () => {
				const some = $box.find(".sp-print-row:not(:checked)").length > 0;
				const value = kind || (some ? "quote" : "list");
				$box.find(`.sp-print-kind[value="${value}"]`).prop("checked", true);
			};
			show_kind();
			$box.find(".sp-print-row").on("change", show_kind);
			$box.find(".sp-print-kind").on("change", (e) => (kind = e.target.value));
			$box.find(".sp-print-table").on("change", (e) => {
				if (e.target.checked) chosen.add(e.target.value);
				else chosen.delete(e.target.value);
				draw();
			});
			$box.find(".sp-print-column").on("change", (e) => {
				if (e.target.checked) hidden.delete(e.target.value);
				else hidden.add(e.target.value);
			});
			// a redraw (another table ticked) keeps the prices and columns ticked so far
			const keep = (set) => (e) => (e.target.checked ? set.add(e.target.value) : set.delete(e.target.value));
			$box.find(".sp-print-price").on("change", keep(shown_prices));
			$box.find(".sp-print-extra").on("change", keep(shown_extras));
		};
		// what was ticked, as the server takes it; null, and said, when no table or no price is ticked
		const choices = () => {
			const $box = dialog.fields_dict.choices.$wrapper;
			const values = (cls) => $box.find(`.${cls}:checked`).map((_i, el) => el.value).get();
			const tables = values("sp-print-table");
			if (!tables.length) {
				frappe.msgprint(__("Choose at least one table."));
				return null;
			}
			const picked_prices = values("sp-print-price");
			if (!picked_prices.length) {
				frappe.msgprint(__("Choose the price to print."));
				return null;
			}
			const extra = values("sp-print-extra");
			const hide = $box.find(".sp-print-column:not(:checked)").map((_i, el) => el.value).get();
			const rows = {};
			tables.forEach((name) => {
				rows[name] = $box.find(`.sp-print-row[data-table="${name}"]:checked`).map((_i, el) => el.value).get();
			});
			localStorage.setItem(memory, JSON.stringify({ hide, prices: picked_prices, extras: extra }));
			return {
				tab: this.view,
				price: JSON.stringify(picked_prices),
				tables: JSON.stringify(tables),
				rows: JSON.stringify(rows),
				hide: JSON.stringify(hide),
				extra: JSON.stringify(extra),
				quote: $box.find(".sp-print-kind:checked").val() === "quote" ? 1 : 0,
			};
		};
		// kept in the system in the folder picked, or sent with the app picked (Eng. Mohamed, 22-12-2026)
		dialog.add_custom_action(__("Save in the System"), () => this.save_print(dialog, choices));
		dialog.add_custom_action(`📤 ${__("Send")}`, () => this.send_print(choices));
		// or on the laptop, in the folder picked there, not kept in the system (Eng. Mohamed, 21-12-2026)
		dialog.add_custom_action(`💻 ${__("Save on the Device")}`, () => this.save_on_device(dialog, choices));
		draw();
		dialog.show();
	}

	// where the printed PDF is kept, picked as in a file explorer: the folders open one inside the
	// other, a search finds one by its name, and a new one is made there; it opens on the last folder
	// picked. A customer's file (by the case) is offered only when there are cases: with none, the
	// case field was empty and nothing could be saved (Eng. Mohamed, 22-12-2026)
	async save_print(print_dialog, choices) {
		const args = choices();
		if (!args) return;
		const esc = frappe.utils.escape_html;
		const memory = "sp_price_print_folder";
		const [{ message: tree }, cases] = await Promise.all([
			frappe.call({ method: "smart_power.sp_core.library.tree", freeze: true }),
			frappe.db.get_list("SP Case", { fields: ["name"], limit: 1 }).catch(() => []),
		]);
		const by_name = Object.fromEntries(tree.sections.map((s) => [s.name, s]));
		const line = (name) => (by_name[name] ? [...line(by_name[name].parent_section), by_name[name]] : []);
		const path = (s) => line(s.name).map((p) => p.section_name).join(" › ");
		// a folder the user uploads to, and those above it to reach it
		const reached = new Set();
		tree.sections.filter((s) => s.can_upload).forEach((s) => line(s.name).forEach((p) => reached.add(p.name)));
		const last = localStorage.getItem(memory);
		let here = reached.has(last) ? last : null;
		const save = async (target) => {
			const { message: saved } = await frappe.call({
				method: `${SP_BOOK_API}.save_print`,
				type: "POST",
				args: { ...args, ...target },
				freeze: true,
				freeze_message: __("Making the PDF…"),
			});
			if (target.section) localStorage.setItem(memory, target.section);
			where.hide();
			print_dialog.hide();
			this.saved_print(saved);
		};
		const where = new frappe.ui.Dialog({
			title: __("Choose the Folder to Save In"),
			size: "large",
			fields: [{ fieldtype: "HTML", fieldname: "folders" }],
			primary_action_label: __("Save Here"),
			primary_action: () => {
				if (here && by_name[here].can_upload) save({ section: here });
				else frappe.msgprint(__("Open the folder to save in first."));
			},
		});
		const $box = where.fields_dict.folders.$wrapper.empty();
		const $search = $(`<input type="search" class="form-control" style="margin-bottom: 10px;">`)
			.attr("placeholder", __("Search for a folder by its name"))
			.appendTo($box);
		const $path = $(`<div style="margin-bottom: 8px;"></div>`).appendTo($box);
		const $list = $(`<div class="list-group" style="max-height: 45vh; overflow-y: auto;"></div>`).appendTo($box);
		const open = (name) => {
			here = name;
			$search.val("");
			draw();
		};
		const draw = () => {
			const find = $search.val().trim().toLowerCase();
			$path.empty();
			const step = (name, label) =>
				$(`<a href="#"></a>`)
					.text(label)
					.on("click", (e) => {
						e.preventDefault();
						open(name);
					})
					.appendTo($path);
			step(null, `🏠 ${__("All Sections")}`);
			line(here).forEach((s) => {
				$path.append(" › ");
				step(s.name, s.section_name);
			});
			const folders = tree.sections.filter(
				(s) =>
					reached.has(s.name) &&
					(find ? s.section_name.toLowerCase().includes(find) : (s.parent_section || null) === here)
			);
			$list.empty();
			folders.slice(0, SP_PAGE_LENGTH).forEach((s) =>
				$(`<button type="button" class="list-group-item list-group-item-action" style="text-align: start;"></button>`)
					.text(`📁 ${find ? path(s) : s.section_name}`)
					.on("click", () => open(s.name))
					.appendTo($list)
			);
			if (!folders.length) {
				const none = find ? __("No folder has this name.") : __("No folders inside this one.");
				$(`<div class="text-muted" style="padding: 8px;"></div>`).text(none).appendTo($list);
			}
			where.get_primary_btn().prop("disabled", !(here && by_name[here].can_upload));
			$make.toggle(here ? !!by_name[here].can_upload : !!tree.is_manager);
		};
		// a new folder inside the one open, by who uploads to it (smart_power.sp_core.library.new_folder)
		const $make = $(`<button type="button" class="btn btn-default btn-sm" style="margin-top: 10px;"></button>`)
			.text(`➕ ${__("New Folder")}`)
			.on("click", () =>
				frappe.prompt(
					{ fieldname: "name", fieldtype: "Data", label: __("Folder Name"), reqd: 1 },
					async ({ name }) => {
						const parent = here;
						const { message: made } = await frappe.call({
							method: "smart_power.sp_core.library.new_folder",
							type: "POST",
							args: { name, parent },
						});
						if (!made) return;
						const folder = { name: made, section_name: name.trim(), parent_section: parent, can_upload: true };
						tree.sections.push(folder);
						by_name[made] = folder;
						reached.add(made);
						open(made);
					},
					__("New Folder"),
					__("Make")
				)
			)
			.appendTo($box);
		$search.on("input", draw);
		if (cases && cases.length) {
			where.add_custom_action(`👤 ${__("The Customer's File")}`, () =>
				frappe.prompt(
					{
						fieldname: "case",
						fieldtype: "Link",
						options: "SP Case",
						label: __("Customer"),
						reqd: 1,
						description: esc(__("The file goes to the case's folder in «عروض الأسعار».")),
					},
					(values) => save({ case: values.case }),
					__("The Customer's File"),
					__("Save")
				)
			);
		}
		draw();
		where.show();
	}

	// the PDF made and sent, not kept in the system: the user picks what sends it
	async send_print(choices) {
		const args = choices();
		if (!args) return;
		const { message: made } = await frappe.call({
			method: `${SP_BOOK_API}.print_pdf`,
			type: "POST",
			args,
			freeze: true,
			freeze_message: __("Making the PDF…"),
		});
		const bytes = Uint8Array.from(atob(made.content), (c) => c.charCodeAt(0));
		sp.send_file(new File([bytes], made.file_name, { type: "application/pdf" }));
	}

	// the whole list, every tab with its prices, in one workbook named with its date (Eng. Mohamed, 1-1-2027)
	async full_copy() {
		const { message: made } = await frappe.call({
			method: "smart_power.sp_stock.price_copy.full_copy",
			type: "POST",
			freeze: true,
			freeze_message: __("Copying the price list…"),
		});
		const said = __("{0} tabs, {1} items", [made.tabs, made.items]);
		const excel = { title: __("The Copy Is Ready"), said, name: "Excel", ext: ".xlsx" };
		excel.type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
		this.keep_on_device(made, excel);
	}

	// the PDF made, then a press on «Choose Where to Save» opens the laptop's «Save as» to pick its
	// folder (a browser opens it only on a press); a browser without it downloads the file
	async save_on_device(print_dialog, choices) {
		const args = choices();
		if (!args) return;
		const { message: made } = await frappe.call({
			method: `${SP_BOOK_API}.print_pdf`,
			type: "POST",
			args,
			freeze: true,
			freeze_message: __("Making the PDF…"),
		});
		const pdf = { title: __("The PDF Is Ready"), type: "application/pdf", name: "PDF", ext: ".pdf" };
		this.keep_on_device(made, pdf, () => print_dialog.hide());
	}

	// made: its file_name and content; kind: its title, type, name and ext, and what is said of it
	keep_on_device(made, kind, on_saved) {
		const bytes = Uint8Array.from(atob(made.content), (c) => c.charCodeAt(0));
		const file = new Blob([bytes], { type: kind.type });
		const esc = frappe.utils.escape_html;
		const ready = `<p><b><bdi>${esc(made.file_name)}</bdi></b></p><p>${esc(kind.said || "")}</p>`;
		const dialog = new frappe.ui.Dialog({
			title: kind.title,
			fields: [{ fieldtype: "HTML", fieldname: "ready", options: ready }],
			primary_action_label: `💻 ${__("Choose Where to Save")}`,
			primary_action: async () => {
				if (window.showSaveFilePicker) {
					try {
						const handle = await window.showSaveFilePicker({
							suggestedName: made.file_name,
							types: [{ description: kind.name, accept: { [kind.type]: [kind.ext] } }],
						});
						const out = await handle.createWritable();
						await out.write(file);
						await out.close();
					} catch (e) {
						if (e.name !== "AbortError") frappe.msgprint(esc(e.message));
						return;
					}
				} else {
					const link = Object.assign(document.createElement("a"), {
						href: URL.createObjectURL(file),
						download: made.file_name,
					});
					link.click();
				}
				dialog.hide();
				if (on_saved) on_saved();
				frappe.show_alert({ message: __("Saved on the device: {0}", [made.file_name]), indicator: "green" });
			},
		});
		dialog.show();
	}

	// the PDF saved: said, with a press to open it and a press to send it (sp.send_file)
	async saved_print(saved) {
		const esc = frappe.utils.escape_html;
		const bytes = saved.content
			? Uint8Array.from(atob(saved.content), (c) => c.charCodeAt(0))
			: await (await fetch(saved.file)).blob();
		const file = new File([bytes], saved.file_name, { type: "application/pdf" });
		const opened = saved.content ? URL.createObjectURL(file) : saved.file;
		const dialog = new frappe.ui.Dialog({
			title: __("Saved in the System"),
			fields: [
				{
					fieldtype: "HTML",
					fieldname: "saved",
					options: `<p><b><bdi>${esc(saved.file_name)}</bdi></b></p>
						<p><a target="_blank" rel="noopener" href="${esc(opened)}">${esc(__("Open the File"))}</a></p>`,
				},
			],
			primary_action_label: `📤 ${__("Send")}`,
			primary_action: () => {
				dialog.hide();
				sp.send_file(file, null, saved.content ? null : saved.file);
			},
		});
		dialog.show();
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
