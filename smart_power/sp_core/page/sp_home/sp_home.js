// G2 Home (SP-38): my numbers and my queue. The cards are the ones my roles' work needs
// (smart_power.dashboards.cards); a click opens the list with the same filter. Below, my queue:
// the inbox's open tasks and my to-dos, soonest first (smart_power.dashboards.queue).
// On top for the admin, the company's money (Eng. Mohamed, 26-12-2026): the command dashboard's own
// numbers for this month, and each centre's profit; one press opens the whole dashboard.
// Then the late customers (Eng. Mohamed, 24-12-2026): where each one stands, on whom it waits
// and the day it was due (smart_power.sp_sales.late).

const SP_HOME_LATE_ROWS = 10; // sp-allow-number: the rows shown before «Show All», a screen size

frappe.pages["sp-home"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Home"), single_column: true });
	wrapper.sp_home = new SPHome(page);
};

frappe.pages["sp-home"].on_page_show = function (wrapper) {
	wrapper.sp_home && wrapper.sp_home.refresh();
};

class SPHome {
	constructor(page) {
		this.page = page;
		this.page.set_secondary_action(__("Refresh"), () => this.refresh());
		this.$money = $('<div class="sp-home-money"></div>').appendTo(this.page.main);
		this.$late = $('<div class="sp-home-late"></div>').appendTo(this.page.main);
		this.$cards = $('<div class="sp-home-cards"></div>').appendTo(this.page.main);
		$(`<h5 class="mt-4 mb-2">${frappe.utils.escape_html(__("My queue"))}</h5>`).appendTo(this.page.main);
		this.$queue = $('<div class="sp-home-queue"></div>').appendTo(this.page.main);
		frappe.realtime.on("sp_tasks", () => this.load_queue());
		$(document).on("sp_tasks_changed", () => this.load_queue());
	}

	refresh() {
		this.load_money();
		this.load_late();
		this.load_cards();
		this.load_queue();
	}

	async load_money() {
		if (!frappe.user.has_role(["SP Admin", "System Manager"])) return;
		const { message } = await frappe.call("smart_power.dashboards.command.get");
		this.$money.empty();
		const $head = $(`<div class="d-flex align-items-center justify-content-between flex-wrap mb-2"></div>`);
		$head.append(
			$(`<h5 class="m-0"></h5>`).text(__("The Company's Money")),
			$(`<button type="button" class="btn btn-primary btn-sm"></button>`)
				.text(__("All the Details"))
				.on("click", () => frappe.set_route("sp-command-dashboard"))
		);
		const $cards = $(`<div class="sp-home-cards"></div>`);
		this.$money.append($head, $cards);
		message.sections.find((s) => s.key === "money").cards.forEach((c) => this.card(c).appendTo($cards));
		message.centers.forEach((c) =>
			this.card({
				...c,
				label: `${__("Profit")}: ${c.label}`,
				value: c.profit,
				fieldtype: "Currency",
				indicator: c.profit < 0 ? "red" : "green",
				note: `${__("Revenue")}: ${format_currency(c.revenue)}`,
			}).appendTo($cards)
		);
	}

	async load_late() {
		const { message: rows } = await frappe.call("smart_power.sp_sales.late.late_customers");
		this.late = rows;
		this.draw_late();
	}

	// step: only the customers late at it; all: every row, not the first ones only
	draw_late(step, all) {
		const rows = this.late;
		this.$late.empty();
		if (!rows) return; // this user's work has no customers
		$(`<h5 class="mt-2 mb-2"></h5>`)
			.text(rows.length ? `🚩 ${__("Late Customers")} (${rows.length})` : `✔ ${__("No late customers.")}`)
			.appendTo(this.$late);
		if (!rows.length) return;
		const $steps = $(`<div class="sp-home-late-steps"></div>`).appendTo(this.$late);
		const button = (text, key) =>
			$(`<button type="button" class="btn btn-default btn-sm"></button>`)
				.toggleClass("active", key === step)
				.text(text)
				.on("click", () => this.draw_late(key))
				.appendTo($steps);
		button(`${__("All")} (${rows.length})`);
		const counts = {};
		rows.forEach((r) => (counts[r.label] = (counts[r.label] || 0) + 1));
		Object.keys(counts).forEach((label) => button(`${label} (${counts[label]})`, label));
		const $table = $(`<table class="table table-hover"><thead><tr></tr></thead><tbody></tbody></table>`);
		["Customer", "Waiting At", "Waiting On", "It Was Due On"].forEach((h) =>
			$("<th></th>").text(__(h)).appendTo($table.find("thead tr"))
		);
		const found = rows.filter((r) => !step || r.label === step);
		(all ? found : found.slice(0, SP_HOME_LATE_ROWS)).forEach((r) => {
			const $tr = $(`<tr role="button"></tr>`).on("click", () => this.open_late(r)).appendTo($table.find("tbody"));
			$("<td></td>").append("🚩 ", $("<b></b>").text(r.customer)).appendTo($tr);
			$("<td></td>").text(r.label).appendTo($tr);
			$("<td></td>").text(r.who).appendTo($tr);
			$("<td></td>")
				.append($(`<bdi dir="ltr"></bdi>`).text(frappe.datetime.str_to_user(r.due)))
				.appendTo($tr);
		});
		$(`<div class="frappe-card sp-home-late-table"></div>`).append($table).appendTo(this.$late);
		if (!all && found.length > SP_HOME_LATE_ROWS) {
			$(`<button type="button" class="btn btn-default btn-sm mt-2"></button>`)
				.text(`${__("Show All")} (${found.length})`)
				.on("click", () => this.draw_late(step, true))
				.appendTo(this.$late);
		}
	}

	open_late(r) {
		if (r.station) return frappe.set_route("Form", "SP Station", r.station);
		if (r.quote) return frappe.set_route("sp-quotes-register", "quote", r.quote);
		frappe.set_route("Form", "SP Case", r.case);
	}

	async load_cards() {
		const { message } = await frappe.call("smart_power.dashboards.cards.get_home");
		const esc = frappe.utils.escape_html;
		this.$cards.empty();
		if (!message.cards.length) {
			$(`<div class="text-muted">${esc(__("No numbers for your work yet."))}</div>`).appendTo(this.$cards);
			return;
		}
		message.cards.forEach((c) => this.card(c).appendTo(this.$cards));
	}

	card(c) {
		const esc = frappe.utils.escape_html;
		const value = c.fieldtype === "Currency" ? format_currency(c.value) : format_number(c.value, null, 0);
		return $(`<div class="sp-home-card frappe-card indicator-border-${esc(c.indicator)}" role="button" tabindex="0">
			<div class="sp-home-card-label text-muted">${esc(c.label)}</div>
			<div class="sp-home-card-value indicator-pill ${esc(c.indicator)}">${esc(value)}</div>
			<div class="sp-home-card-note small text-muted">${esc(c.note || "")}</div>
		</div>`).on("click", () => this.open(c));
	}

	open(c) {
		if (!c.route || !c.route.length) return;
		if (c.route_options) frappe.route_options = c.route_options;
		frappe.set_route(...c.route);
	}

	async load_queue() {
		const { message: rows } = await frappe.call("smart_power.dashboards.queue.get_my_queue");
		const esc = frappe.utils.escape_html;
		this.$queue.empty();
		if (!rows.length) {
			$(`<div class="text-muted">${esc(__("Nothing waiting for you."))}</div>`).appendTo(this.$queue);
			return;
		}
		rows.forEach((r) => {
			const due = r.due ? ` · ${esc(__("Due"))}: ${esc(frappe.datetime.str_to_user(r.due))}` : "";
			const $row = $(`<div class="frappe-card p-2 mb-1 d-flex align-items-center gap-2" role="button">
				${r.high ? `<span class="indicator-pill red">${esc(__("High"))}</span>` : ""}
				<span class="flex-grow-1">${esc(r.title)}</span>
				<span class="text-muted small"><span class="indicator-pill gray">${esc(__(r.kind))}</span>${due}</span>
			</div>`).appendTo(this.$queue);
			if (r.doctype && r.name) $row.on("click", () => frappe.set_route("Form", r.doctype, r.name));
		});
	}
}
