// «المشروعات» (Eng. Mohamed, 28-12-2026): the projects as his account sheet «كشف حساب» keeps them. A year's
// projects by month, each with its number, its customer and its money; a project opens on its own screen:
// the costs, estimated against actual; the agreed price and what changed in it; the agreed terms; the
// customer's payments with their receipts; the stages of the work from the survey to the handover, with
// their photos; and the customer's whole file, so «عروض الأسعار» is not opened again for him. Each part is shown to whom the server sends it (smart_power.sp_stations.project_board).
//
//     sp-projects                    the last year
//     sp-projects/<year>             a year
//     sp-projects/all                every year in one line
//     sp-projects/project/<name>     a project
const SP_PJ = "sp-projects";
const SP_PJ_API = "smart_power.sp_stations.project_board";
const SP_PJ_PLAN = "smart_power.sp_stations.project_stages";
const SP_PJ_FILE = "smart_power.sp_stations.project_file";
const SP_PJ_TERMS = "smart_power.sp_stations.project_terms";
const SP_PJ_INCENTIVE = "smart_power.sp_stations.project_incentive";
const SP_PJ_STATEMENT = "smart_power.sp_stations.project_statement";
const SP_PJ_PROJECT = "project";
const SP_PJ_ALL = "all";
const SP_PJ_TYPING_MS = 400; // sp-allow-number: the search waits for the typing to stop
const SP_PJ_HALF = 0.5; // sp-allow-number: less than half a pound is a rounding
const SP_PJ_MONTHS = [
	"January",
	"February",
	"March",
	"April",
	"May",
	"June",
	"July",
	"August",
	"September",
	"October",
	"November",
	"December",
];
const SP_PJ_COLOURS = {
	Open: "blue",
	Purchasing: "orange",
	Installing: "orange",
	"Technically closed": "green",
	"Financially closed": "green",
	Cancelled: "red",
	Paid: "green",
	Due: "blue",
	Overdue: "red",
	Pending: "orange",
	Confirmed: "green",
	Rejected: "red",
	Draft: "gray",
};
const SP_PJ_STAGES = {
	Started: ["Work Started", "orange"],
	Done: ["Stage Finished", "green"],
	Skipped: ["Not Needed Here", "gray"],
};
const SP_PJ_IMAGE = /^(jpe?g|png|gif|webp|bmp)$/;
const SP_PJ_VIDEO = /^(mp4|webm|mov|m4v)$/;

frappe.pages[SP_PJ].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Stations"), single_column: true });
	wrapper.sp_projects = new SPProjects(page);
};

frappe.pages[SP_PJ].on_page_show = function (wrapper) {
	if (wrapper.sp_projects) wrapper.sp_projects.show();
};

class SPProjects {
	constructor(page) {
		this.page = page;
		this.search = "";
		$(`<style>
			.sp-pj-years { display: flex; flex-wrap: wrap; gap: 8px; margin: 12px 0; }
			.sp-pj-years .btn { font-weight: bold; }
			.sp-pj-years .btn.btn-default.active { background: #1f4678; color: #fff; }
			.sp-pj-box { border: 1px solid var(--border-color); border-radius: 8px; margin-bottom: 14px; overflow-x: auto; }
			.sp-pj-head { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; padding: 10px 16px; font-weight: bold;
				color: #1f4678; background: var(--subtle-fg); border-inline-start: 4px solid #f2a23a; }
			.sp-pj-head .sp-pj-end { display: flex; flex-wrap: wrap; gap: 8px; margin-inline-start: auto; }
			.sp-pj table { margin: 0; }
			.sp-pj table th { white-space: nowrap; }
			.sp-pj table td { vertical-align: middle; }
			.sp-pj table tfoot td { font-weight: bold; background: var(--subtle-fg); }
			.sp-pj-row { cursor: pointer; }
			.sp-pj .indicator-pill { white-space: nowrap; }
			.sp-pj-small { color: var(--text-muted); font-size: 12px; }
			.sp-pj-chips { display: flex; flex-wrap: wrap; gap: 10px; margin: 12px 0; }
			.sp-pj-chips div { flex: 1; min-width: 150px; border: 1px solid var(--border-color); border-radius: 8px; padding: 10px 14px; }
			.sp-pj-chips span { display: block; color: var(--text-muted); font-size: 12px; }
			.sp-pj-chips b { font-size: 17px; color: #1f4678; }
			.sp-pj .sp-pj-minus, .sp-pj-chips .sp-pj-minus { color: #c0392b; }
			.sp-pj .sp-pj-plus { color: #1e7e34; }
			.sp-pj-total { display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); }
			.sp-pj-total > div { padding: 16px 20px; border-inline-end: 1px solid var(--border-color); }
			.sp-pj-total > div:last-child { border-inline-end: 0; }
			.sp-pj-total + .sp-pj-second { border-top: 1px solid var(--border-color); }
			.sp-pj-total span { color: var(--text-muted); font-weight: bold; }
			.sp-pj-total b { display: block; font-size: 26px; line-height: normal; color: #1f4678; }
			.sp-pj-total b.sp-pj-minus { color: #c0392b; }
			.sp-pj-bar { height: 8px; border-radius: 4px; background: var(--border-color); overflow: hidden; margin: 4px 0 6px; }
			.sp-pj-bar i { display: block; height: 100%; background: #f2a23a; }
			.sp-pj-rest { display: flex; flex-wrap: wrap; gap: 6px 30px; padding: 10px 20px; border-top: 1px solid var(--border-color); }
			.sp-pj-rest span { color: var(--text-muted); }
			.sp-pj .sp-pj-gain, .sp-pj-chips b.sp-pj-gain, .sp-pj-total b.sp-pj-gain { color: #1e7e34; }
			.sp-pj-chips div.sp-pj-gain { border: 2px solid #1e7e34; background: var(--bg-green); }
			.sp-pj-sums { display: flex; flex-wrap: wrap; gap: 10px 40px; padding: 12px 16px; border-top: 1px solid var(--border-color);
				font-size: 18px; font-weight: bold; }
			.sp-pj-sums .sp-pj-owed { color: #c0392b; }
			.sp-pj-edit { padding: 12px 16px; }
			.sp-pj-edit .sp-pj-line { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 8px; }
			.sp-pj-edit .form-control { width: auto; max-width: 100%; }
			.sp-pj-edit .sp-pj-wide { flex: 1; min-width: 150px; }
			.sp-pj-edit label { display: block; margin: 10px 0 4px; font-weight: bold; }
			.sp-pj-facts { display: flex; flex-wrap: wrap; gap: 6px 26px; margin: 10px 0; }
			.sp-pj-facts span { color: var(--text-muted); }
			.sp-pj-two { display: grid; grid-template-columns: repeat(auto-fit, minmax(420px, 1fr)); gap: 0 14px; align-items: start; }
			.sp-pj-stages td { white-space: nowrap; }
			.sp-pj-stages td.sp-pj-stage { white-space: normal; min-width: 220px; }
			.sp-pj-stages tr.sp-pj-under td { border-top: 0; padding-top: 0; }
			.sp-pj-part { font-weight: bold; color: #1f4678; margin: 18px 0 8px; }
			.sp-pj-file { padding: 4px 16px 14px; }
			.sp-pj-no { width: 26px; height: 26px; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center;
				font-weight: bold; border: 2px solid var(--border-color); color: var(--text-muted); }
			.sp-pj-no.Done { background: #1f4678; border-color: #1f4678; color: #fff; }
			.sp-pj-no.Started { border-color: #f2a23a; color: #1f4678; }
			.sp-pj-due { color: #c0392b; font-weight: bold; font-size: 12px; }
			.sp-pj-photos { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
			.sp-pj-photos button { width: 104px; height: 78px; padding: 0; border: 1px solid var(--border-color); border-radius: 6px;
				overflow: hidden; background: var(--subtle-fg); font-size: 26px; }
			.sp-pj-photos img, .sp-pj-photos video { width: 100%; height: 100%; object-fit: cover; pointer-events: none; }
			@media (max-width: 600px) { .sp-pj-two { grid-template-columns: minmax(0, 1fr); } }
		</style>`).appendTo(page.main);
		this.$body = $(`<div class="sp-pj"></div>`).appendTo(page.main);
	}

	show() {
		const [, first, second] = frappe.get_route();
		if (first === SP_PJ_PROJECT && second) return this.show_project(second);
		if (first === SP_PJ_ALL) return this.show_all();
		return this.show_year(first);
	}

	async get(method, args) {
		// only the last screen asked for is drawn: an answer that comes late is left
		const asked = (this.asked = {});
		const { message } = await frappe.call({ method: `${SP_PJ_API}.${method}`, args });
		return asked === this.asked ? message : null;
	}

	// --- the years and the months ----------------------------------------------------------------

	async show_year(year) {
		this.from = year;
		this.page.clear_inner_toolbar();
		this.page.set_title(__("Stations"));
		this.$body.empty();
		const $search = $(`<input type="search" class="form-control">`)
			.attr("placeholder", __("Search all the years: the customer, the place or the project's number"))
			.val(this.search)
			.appendTo(this.$body);
		const $list = $("<div></div>").appendTo(this.$body);
		const load = async () => {
			const data = await this.get("register", { year: cint(year) || null, search: this.search });
			if (!data) return;
			if (data.rights.record) {
				this.page.clear_inner_toolbar();
				this.page.add_inner_button(__("Projects as a List"), () => frappe.set_route("List", "SP Station", "List"));
			}
			this.draw_year($list.empty(), data);
		};
		$search.on("input", () => {
			this.search = $search.val().trim();
			clearTimeout(this.typing);
			this.typing = setTimeout(load, SP_PJ_TYPING_MS);
		});
		await load();
	}

	draw_year($list, data) {
		if (!this.search) {
			this.year_buttons($list, data.years, data.year);
		}
		const all = data.months.flatMap((m) => m.projects);
		if (!all.length) {
			const none = this.search
				? __("No project is found.")
				: __("No projects yet: a project opens here by itself when its deposit is confirmed.");
			$(`<div class="text-muted p-4"></div>`).text(none).appendTo($list);
			return;
		}
		if (!this.search) this.draw_total($list, data.year, all, data.rights);
		if (data.incentives) this.draw_incentives($list, data.year, data.incentives);
		data.months.forEach((m) => this.draw_month($list, m, data.rights));
	}

	year_buttons($in, years, now) {
		const $years = $(`<div class="sp-pj-years"></div>`).appendTo($in);
		const button = (label, to, active) =>
			$(`<button type="button" class="btn btn-default"></button>`)
				.toggleClass("active", active)
				.text(label)
				.on("click", () => frappe.set_route(SP_PJ, to))
				.appendTo($years);
		years.forEach((y) => button(y, String(y), y === now));
		if (years.length) button(__("All the Years"), SP_PJ_ALL, now === SP_PJ_ALL);
	}

	// the year's money in one look: what was agreed, how much of it is paid, and the profit
	// (Eng. Mohamed, 28-12-2026)
	draw_total($list, year, projects, rights) {
		const counted = projects.filter((p) => p.status !== "Cancelled");
		const sum = Object.fromEntries(this.money_columns(rights).map(([key]) => [key, counted.reduce((t, p) => t + flt(p[key]), 0)]));
		const $count = $(`<span class="sp-pj-small"></span>`).text(__("Projects: {0}", [counted.length]));
		const $box = this.box($list, __("The Total of {0}", [year]), $count);
		const share = (part, whole = sum.agreed) => (whole ? Math.round((part / whole) * 100) : 0);
		const $tiles = $(`<div class="sp-pj-total"></div>`);
		const tile = (label, key, $in = $tiles) => {
			const $tile = $("<div></div>").append($("<span></span>").text(__(label))).appendTo($in);
			const $sum = this.money($("<b></b>").appendTo($tile), sum[key], true);
			if (key === "profit" && sum[key] >= 0) $sum.addClass("sp-pj-gain");
			return $tile;
		};
		if (rights.contract) tile("Total Agreed", "agreed");
		if (rights.payments) {
			const $paid = tile("Total Paid", "paid");
			if (rights.contract) {
				const width = Math.min(share(sum.paid), 100);
				$(`<div class="sp-pj-bar"></div>`).append($("<i></i>").css("width", `${width}%`)).appendTo($paid);
				this.small($paid, __("{0}% of the agreed", [share(sum.paid)]));
			}
		}
		if (rights.costs) {
			// a project whose cost is not written is not in the profit, nor in what it is a share of
			const priced = counted.filter((p) => p.profit !== null);
			const $profit = tile("Total Expected Profit", "profit");
			this.small($profit, __("{0}% of the agreed", [share(sum.profit, priced.reduce((t, p) => t + flt(p.agreed), 0))]));
			this.left_out($profit, counted.length - priced.length);
		}
		if ($tiles.children().length) $tiles.appendTo($box);
		// under them, written as large as they are (Eng. Mohamed, 30-12-2026)
		const $under = $(`<div class="sp-pj-total sp-pj-second"></div>`);
		this.money_columns(rights)
			.filter(([key]) => ["remaining", "estimated", "actual"].includes(key))
			.forEach(([key, label]) => tile(label, key, $under));
		if ($under.children().length) $under.appendTo($box);
		this.draw_capacity($(`<div class="sp-pj-rest"></div>`).appendTo($box), counted);
	}

	// the staff's incentives of the year's projects, for the admin only (Eng. Mohamed, 30-12-2026)
	draw_incentives($list, year, { projects, staff }) {
		const $box = this.box($list, `${__("The Staff's Incentive")} - ${year}`);
		if (!projects.length) return this.none($box, __("No incentive is set yet: it is set at the end of each project's screen."));
		const keys = ["waits", "due", "paid"];
		const $staff = this.table(["Employee", "Waits for the Customer to Pay", "Due, Not Paid Yet", "Paid with the Salary", "Total"]);
		const line = ($in, name, row) => {
			const $tr = $("<tr></tr>").appendTo($in);
			this.cell($tr, name).css("font-weight", "bold");
			keys.forEach((key) => this.money(this.cell($tr), row[key]));
			this.money(this.cell($tr), keys.reduce((t, key) => t + row[key], 0)).css("font-weight", "bold");
		};
		staff.forEach((s) => line($staff.find("tbody"), s.name, s));
		const all = Object.fromEntries(keys.map((key) => [key, staff.reduce((t, s) => t + s[key], 0)]));
		line($("<tfoot></tfoot>").appendTo($staff), __("Total"), all);
		if (staff.length) $staff.appendTo($box);
		const $table = this.table(["No.", "Customer", "Incentive Amount", "Status"]).appendTo($box);
		projects.forEach((p) => {
			const $tr = $(`<tr class="sp-pj-row"></tr>`).appendTo($table.find("tbody"));
			this.cell($tr, String(cint(p.name.split("-").pop())), true).css("font-weight", "bold");
			this.cell($tr, p.customer || p.name);
			const $pool = this.cell($tr);
			if (p.pool === null) this.pill("Known once the costs are written", "orange").appendTo($pool);
			else this.money($pool, p.pool);
			const $state = this.cell($tr);
			if (p.paid) this.pill("Paid with the Salary", "green").appendTo($state);
			else if (p.due_on) this.pill(__("Due since {0}", [frappe.datetime.str_to_user(p.due_on)]), "blue").appendTo($state);
			else if (p.remaining > SP_PJ_HALF) {
				this.pill(__("Waits for the customer to pay the rest: {0}", [this.sum(p.remaining)]), "orange").appendTo($state);
			} else this.pill("Not due yet", "gray").appendTo($state);
			$tr.on("click", () => frappe.set_route(SP_PJ, SP_PJ_PROJECT, p.name));
		});
	}

	// how many projects are not in the profit: their cost is not written (Eng. Mohamed, 30-12-2026)
	left_out($in, count) {
		if (count) this.small($in, __("Not in it, their cost is not written: {0}", [count]));
	}

	// the installed kW, in the total instead of a screen of its own (Eng. Mohamed, 30-12-2026)
	draw_capacity($in, projects) {
		const kw = (rows) => this.kw(rows.reduce((t, p) => t + flt(p.kw), 0));
		const $all = $("<div></div>")
			.append($("<span></span>").text(`${__("Installed Capacity")}: `), $("<b></b>").text(kw(projects)))
			.appendTo($in);
		const executed = projects.filter((p) => p.executed);
		if (executed.length) this.small($all, __("Executed of it: {0}", [kw(executed)]));
		const bare = projects.filter((p) => !flt(p.kw)).length;
		if (bare) this.small($all, __("{0} projects have no capacity written", [bare]));
	}

	kw(value) {
		return __("{0} kW", [format_number(value, null, 1)]);
	}

	// every year in one line, and them all under it; a year opens by a click
	async show_all() {
		this.from = null;
		this.search = "";
		this.page.clear_inner_toolbar();
		this.page.set_title(__("Stations"));
		const data = await this.get("totals", {});
		if (!data) return;
		this.year_buttons(this.$body.empty(), data.years.map((y) => y.year), SP_PJ_ALL);
		const money = this.money_columns(data.rights);
		const $table = this.table(["Year", "Projects Count", "Installed Capacity", ...money.map((c) => c[1])]);
		const line = ($in, label, row) => {
			const $tr = $("<tr></tr>").appendTo($in);
			this.cell($tr, String(label)).css("font-weight", "bold");
			this.cell($tr, String(row.projects));
			this.cell($tr, this.kw(row.kw)).css("white-space", "nowrap");
			money.forEach(([key]) => {
				const $td = this.money(this.cell($tr), flt(row[key]), key === "profit");
				if (key === "profit") this.left_out($td, row.no_cost);
			});
			return $tr;
		};
		const all = { projects: 0, kw: 0 };
		data.years.forEach((y) => {
			line($table.find("tbody"), y.year, y)
				.addClass("sp-pj-row")
				.on("click", () => frappe.set_route(SP_PJ, String(y.year)));
			["projects", "kw", "no_cost", ...money.map((c) => c[0])].forEach((key) => (all[key] = flt(all[key]) + flt(y[key])));
		});
		line($("<tfoot></tfoot>").appendTo($table), __("Total"), all);
		$table.appendTo(this.box(this.$body, __("The Total of All the Years")));
	}

	// a cancelled project is shown, and is not in the totals
	sums(projects, rights) {
		const sum = (key) => projects.filter((p) => p.status !== "Cancelled").reduce((t, p) => t + flt(p[key]), 0);
		return this.money_columns(rights).map(([key, label]) => [label, sum(key)]);
	}

	money_columns(rights) {
		return [
			rights.contract && ["agreed", "Agreed"],
			rights.payments && ["paid", "Paid"],
			rights.remaining && ["remaining", "Remaining"],
			rights.estimate && ["estimated", "Estimated Cost"],
			rights.costs && ["actual", "Actual Cost"],
			rights.costs && ["profit", "Expected Profit"],
		].filter(Boolean);
	}

	draw_month($list, { year, month, projects }, rights) {
		const money = this.money_columns(rights);
		const $box = this.box(
			$list,
			`${__(SP_PJ_MONTHS[month - 1])} ${year}`,
			$(`<span class="sp-pj-small"></span>`).text(__("Projects: {0}", [projects.length]))
		);
		const $table = this.table(["No.", "Customer", "Financing", ...money.map((c) => c[1]), "The Work Now", "Status"]);
		projects.forEach((p) => {
			const $tr = $(`<tr class="sp-pj-row"></tr>`).appendTo($table.find("tbody"));
			this.cell($tr, String(p.number), true).css("font-weight", "bold");
			const $who = this.cell($tr).append(p.overdue ? "🚩 " : "", $("<b></b>").text(p.customer || p.name));
			this.small($who, [p.location, p.system].filter(Boolean).join(" · "));
			this.cell($tr, p.financing);
			money.forEach(([key]) => {
				const $td = this.money(this.cell($tr), p[key], key === "profit");
				if (key === "profit" && p.profit === null) this.no_cost($td, p.bare);
				if (key === "paid" && p.pending) this.small($td, __("{0} waits to be confirmed", [this.sum(p.pending)]));
				if (key === "remaining" && p.next_due) {
					this.small($td, `${__("Next Due")}: ${frappe.datetime.str_to_user(p.next_due)}`);
				}
			});
			const $now = this.cell($tr);
			if (p.stage) {
				$now.text(p.stage.label);
				this.small($now, __(SP_PJ_STAGES[p.stage.status][0]));
			} else $now.addClass("text-muted").text(__("Not started yet"));
			this.pill(p.status, SP_PJ_COLOURS[p.status]).appendTo(this.cell($tr));
			$tr.on("click", () => frappe.set_route(SP_PJ, SP_PJ_PROJECT, p.name));
		});
		if (money.length) {
			const $tr = $("<tr></tr>").appendTo($("<tfoot></tfoot>").appendTo($table));
			this.cell($tr, __("The Month's Total")).attr("colspan", 3); // sp-allow-number: the columns before the money
			this.sums(projects, rights).forEach(([label, total]) =>
				this.money(this.cell($tr), total, label === "Expected Profit")
			);
			this.cell($tr).attr("colspan", 2); // sp-allow-number: the columns after the money
		}
		$table.appendTo($box);
	}

	// --- a project ---------------------------------------------------------------------------------

	async show_project(name) {
		this.page.clear_inner_toolbar();
		const p = await this.get("project", { station: name });
		if (!p) return;
		this.page.set_title(`${__("Project {0}", [`${p.number} / ${p.year}`])} - ${p.customer || p.name}`);
		this.page.add_inner_button(__("Back to the Projects"), () => frappe.set_route(SP_PJ, String(this.from || p.year)));
		if (p.can_statement) this.page.add_inner_button(`🧾 ${__("Customer Statement")}`, () => this.show_statement(p));
		if (p.case) this.page.add_inner_button(__("Customer's File"), () => this.$file[0].scrollIntoView({ behavior: "smooth" }));
		if (p.rights.record) {
			this.page.add_inner_button(__("The Project's Full Record"), () => frappe.set_route("Form", "SP Station", name));
		}
		this.$body.empty();
		this.draw_facts(p);
		this.draw_chips(p);
		if (p.costs) this.draw_costs(p);
		if (p.estimate) this.draw_estimate(p);
		const $two = $(`<div class="sp-pj-two"></div>`).appendTo(this.$body);
		if (p.contract) this.draw_contract($two, p);
		if (p.terms) this.draw_terms($two, p);
		if (p.payments) this.draw_payments(p);
		this.draw_stages(p);
		if (p.case) this.show_file(p);
		if (p.incentive) this.draw_incentive(p); // the last on the screen (Eng. Mohamed, 30-12-2026)
	}

	again(name) {
		const [page, first, second] = frappe.get_route();
		if (page === SP_PJ && first === SP_PJ_PROJECT && second === name) return this.show_project(name);
	}

	// --- the customer's file: his request, the quotes, the files and the follow-ups ------------------

	async show_file(p) {
		const $file = (this.$file = this.box(this.$body, __("Customer's File"), "<span></span>"));
		// drawn again after files are added: the incentive stays the last
		if (this.$incentive && this.$incentive.closest("body").length) $file.insertBefore(this.$incentive);
		const $in = $(`<div class="sp-pj-file"></div>`).appendTo($file);
		const { message: f } = await frappe.call({ method: `${SP_PJ_FILE}.customer_file`, args: { station: p.name } });
		if (!f || !$file.closest("body").length) return; // another project was opened meanwhile
		const $do = $file.find(".sp-pj-end").empty();
		const button = (label, press) =>
			$(`<button type="button" class="btn btn-xs btn-default"></button>`).text(label).on("click", press).appendTo($do);
		if (f.can_add) {
			button(`＋ ${__("Add Files")}`, () =>
				sp.customer_file.upload(`${SP_PJ_FILE}.add_files`, { station: p.name }, () => {
					$file.remove();
					this.show_file(p);
				})
			);
		}
		if (f.folder) {
			button(`📁 ${__("The Folder in the Database")}`, () => {
				frappe.route_options = { section: f.folder };
				frappe.set_route("sp-library");
			});
		}
		this.draw_file($in, f);
	}

	draw_file($in, f) {
		const part = (text) => $(`<div class="sp-pj-part"></div>`).text(__(text)).appendTo($in);
		const pictures = f.files.filter((x) => x.url && (SP_PJ_IMAGE.test(x.type) || SP_PJ_VIDEO.test(x.type)));
		const papers = f.files.filter((x) => !pictures.includes(x));
		part("The Price Analysis, the Quotes and the Papers");
		// the agreed quote's own first
		sp.customer_file.files($in, [...papers.filter((x) => x.agreed), ...papers.filter((x) => !x.agreed)]);
		if (pictures.length) {
			part("The Customer's Photos and Videos");
			this.photos($in, pictures);
		}
		if (f.request) {
			part("The Request's Data");
			sp.customer_file.request($in, f.request);
			sp.customer_file.request_notes($in, f.request);
		}
		const $who = $(`<div class="sp-cust-facts mt-2"></div>`).appendTo($in);
		sp.customer_file.fact($who, "Request Opened By", f.opener);
		sp.customer_file.fact($who, "Quote Made By", f.creator);
		sp.customer_file.fact($who, "Followed Up By", f.owner);
		if (f.versions.length) {
			part("All the Quotes Made for the Customer");
			const $table = this.table(["Version", "Quote", "Date", "Total", "Status"]).appendTo($in);
			f.versions.forEach((v) => {
				const $tr = $(`<tr class="sp-pj-row"></tr>`).appendTo($table.find("tbody"));
				this.cell($tr, `${v.option || ""}${v.version || ""}`, true);
				this.cell($tr, v.name, true);
				this.cell($tr, frappe.datetime.str_to_user(v.date), true);
				this.money(this.cell($tr), v.total);
				this.pill(v.agreed ? "Agreed Quote" : v.status, v.agreed ? "green" : "gray").appendTo(this.cell($tr));
				$tr.on("click", () => frappe.set_route("Form", "Quotation", v.name));
			});
		}
		if (f.followups.length) {
			part("Follow-ups");
			sp.customer_file.followups($in, f.followups);
		}
		if (f.events.length) {
			part("Dates");
			$in.append(sp.customer_file.dates(f.events));
		}
	}

	draw_facts(p) {
		const $facts = $(`<div class="sp-pj-facts"></div>`).appendTo(this.$body);
		const day = (d) => d && frappe.datetime.str_to_user(d);
		[
			["Customer", p.customer],
			["Mobile", p.mobile, true],
			["Location", p.location],
			["Kind of Station", p.system],
			["Capacity", flt(p.kw) ? this.kw(p.kw) : null],
			["Financing", p.financing],
			["Contract Date", day(p.contract_date), true],
			["Operation Date", day(p.operation_date), true],
			["Execution Owner", p.execution_owner],
			["Collection Owner", p.collection_owner],
		].forEach(([label, value, ltr]) => {
			if (!value) return;
			const $value = $("<bdi></bdi>").text(value);
			if (ltr) $value.attr("dir", "ltr");
			$("<div></div>")
				.append($("<span></span>").text(`${__(label)}: `), $("<b></b>").append($value))
				.appendTo($facts);
		});
		$("<div></div>").append(this.pill(p.status, SP_PJ_COLOURS[p.status])).appendTo($facts);
	}

	draw_chips(p) {
		const chips = [];
		if (p.contract) chips.push(["Agreed", p.contract.net]);
		if (p.payments) {
			if (p.payments.rows) chips.push(["Paid", p.payments.paid]);
			chips.push(["Remaining", p.payments.remaining]);
		}
		if (p.estimate) chips.push(["Estimated Cost", p.estimate.estimated]);
		if (p.costs) {
			chips.push(["Estimated Cost", p.costs.estimated], ["Actual Cost", p.costs.actual], ["Expected Profit", p.costs.profit]);
		}
		if (!chips.length) return;
		const $chips = this.chips(chips).appendTo(this.$body);
		if (p.costs && p.costs.profit >= 0 && p.costs.profit !== null) {
			$chips.children().last().addClass("sp-pj-gain").find("b").addClass("sp-pj-gain");
		}
		if (p.costs && p.costs.profit === null) this.no_cost($chips.children().last());
	}

	// in the profit's place while a cost is missing
	no_cost($in, bare) {
		this.pill("Its cost is not written", "red").appendTo($in);
		if (bare) this.small($in, __("Items without a cost: {0}", [bare]));
	}

	draw_costs(p) {
		const { costs } = p;
		const open = p.status !== "Cancelled";
		const $add = $(`<button type="button" class="btn btn-xs btn-default"></button>`)
			.text(`＋ ${__("Add a Cost")}`)
			.on("click", () => this.cost_dialog(p, { extra: true }));
		const $box = this.box(this.$body, __("Costs: Estimated and Actual"), open && $add);
		const heads = ["Item", "Unit", "Qty", "Rate", "Estimated Cost", "Actual Cost", "Difference", "Paid to Suppliers", ""];
		const $table = this.table(heads);
		costs.lines.forEach((line) => {
			const $tr = $("<tr></tr>").appendTo($table.find("tbody"));
			const $item = this.cell($tr, line.item).css("min-width", "240px"); // sp-allow-number: a line's words stay readable
			if (line.extra) this.small($item, __("Added during the work"));
			if (line.change_order) this.small($item, __("Added to the contract: {0}", [line.change_order]));
			if (line.returned) this.small($item, __("Taken off the contract: {0}", [line.returned]));
			if (line.note) this.small($item, line.note);
			this.cell($tr, line.uom ? __(line.uom) : "");
			this.cell($tr, line.extra ? "" : String(line.qty), true);
			const $rate = this.money(this.cell($tr), line.extra ? null : line.rate);
			const { bare } = line;
			if (bare) this.pill("Its cost is not written", "red").appendTo($rate);
			this.money(this.cell($tr), line.extra ? null : line.estimated);
			const $actual = this.money(this.cell($tr), line.actual);
			if (line.done_on) this.small($actual, frappe.datetime.str_to_user(line.done_on));
			this.saved(this.cell($tr), line.actual === null ? null : line.estimated - line.actual);
			const $paid = this.money(this.cell($tr), line.supplier_paid || null);
			if (line.paid_on) this.small($paid, frappe.datetime.str_to_user(line.paid_on));
			const $do = this.cell($tr);
			if (open) {
				$(`<button type="button" class="btn btn-xs btn-default" style="white-space: nowrap"></button>`)
					.text(`✎ ${__(bare ? "Write Its Cost" : line.actual === null ? "Write the Actual" : "Edit")}`)
					.on("click", () => this.cost_dialog(p, line))
					.appendTo($do);
			}
		});
		const $tr = $("<tr></tr>").appendTo($("<tfoot></tfoot>").appendTo($table));
		this.cell($tr, __("Total")).attr("colspan", 4); // sp-allow-number: the columns before the money
		this.money(this.cell($tr), costs.estimated);
		this.money(this.cell($tr), costs.actual);
		this.saved(this.cell($tr), costs.estimated - costs.expected);
		this.money(this.cell($tr), costs.supplier_paid);
		this.cell($tr);
		$table.appendTo($box);
		const $notes = $(`<div class="sp-pj-small" style="padding: 8px 16px"></div>`).appendTo($box);
		const say = (text) => $("<div></div>").text(text).appendTo($notes);
		if (costs.profit === null) {
			if (costs.bare) say(__("Items without a cost: {0}", [costs.bare]));
			say(__("The profit shows once every item has its cost written."));
		}
		if (costs.profit !== null && costs.waiting) {
			say(__("{0} lines have no actual cost yet: the profit counts them by their estimate.", [costs.waiting]));
		}
		if (costs.commission) say(__("The referrer's commission: {0}", [this.sum(costs.commission)]));
		say(__("Posted on the project in the books: {0}", [this.sum(costs.books)]));
	}

	// the estimated costs alone, for who does not see the profit
	draw_estimate(p) {
		const $box = this.box(this.$body, __("The Estimated Costs"));
		const $table = this.table(["Item", "Unit", "Qty", "Rate", "Estimated Cost"]);
		p.estimate.lines.forEach((line) => {
			const $tr = $("<tr></tr>").appendTo($table.find("tbody"));
			const $item = this.cell($tr, line.item);
			if (line.change_order) this.small($item, __("Added to the contract: {0}", [line.change_order]));
			if (line.returned) this.small($item, __("Taken off the contract: {0}", [line.returned]));
			this.cell($tr, line.uom ? __(line.uom) : "");
			this.cell($tr, String(line.qty), true);
			this.money(this.cell($tr), line.rate);
			this.money(this.cell($tr), line.estimated);
		});
		const $tr = $("<tr></tr>").appendTo($("<tfoot></tfoot>").appendTo($table));
		this.cell($tr, __("Total")).attr("colspan", 4); // sp-allow-number: the columns before the money
		this.money(this.cell($tr), p.estimate.estimated);
		$table.appendTo($box);
	}

	// --- the staff's incentive: a part of the profit, and who takes it (Eng. Mohamed, 30-12-2026) --------

	draw_incentive(p) {
		const { incentive } = p;
		const open = !incentive.paid && p.status !== "Cancelled";
		const $edit =
			open &&
			$(`<button type="button" class="btn btn-xs btn-default"></button>`)
				.text(incentive.set ? `✎ ${__("Edit")}` : `＋ ${__("Set the Incentive")}`)
				.on("click", () => this.edit_incentive($in.empty(), p));
		const $box = (this.$incentive = this.box(this.$body, __("The Staff's Incentive"), $edit));
		const $in = $("<div></div>").appendTo($box);
		if (!incentive.set) return this.none($in, __("No incentive is set for this project yet."));
		const kind = (type, value, of) => (type === "Percent" ? __("{0}% of the {1}", [value, __(of)]) : __("A Fixed Amount"));
		const $facts = $(`<div class="sp-pj-facts" style="padding: 0 16px"></div>`).appendTo($in);
		const $pool = $("<div></div>").append($("<span></span>").text(`${__("Incentive Amount")}: `)).appendTo($facts);
		if (incentive.pool === null) this.pill("Known once the costs are written", "orange").appendTo($pool);
		else this.money($("<b></b>").appendTo($pool), incentive.pool);
		$("<div></div>").text(kind(incentive.pool_type, incentive.pool_value, "Expected Profit")).appendTo($facts);
		const given = incentive.shares.reduce((t, s) => t + flt(s.amount), 0);
		if (incentive.pool !== null && incentive.pool - given > SP_PJ_HALF) {
			$("<div></div>").text(__("Not shared out yet: {0}", [this.sum(incentive.pool - given)])).appendTo($facts);
		}
		const $when = $("<div></div>").appendTo($facts);
		if (incentive.due_on) this.pill(__("Due since {0}", [frappe.datetime.str_to_user(incentive.due_on)]), "green").appendTo($when);
		else if (p.payments.remaining > SP_PJ_HALF) {
			this.pill(__("Waits for the customer to pay the rest: {0}", [this.sum(p.payments.remaining)]), "orange").appendTo($when);
		}
		const $table = this.table(["Employee", "The Share", "Amount", "Status"]).appendTo($in);
		incentive.shares.forEach((s) => {
			const $tr = $("<tr></tr>").appendTo($table.find("tbody"));
			this.cell($tr, s.name).css("font-weight", "bold");
			this.cell($tr, kind(s.share_type, s.share_value, "Incentive"));
			this.money(this.cell($tr), s.amount).css("font-weight", "bold");
			const $state = this.cell($tr);
			if (s.month) {
				const [year, month] = s.month.split("-");
				this.pill(__("In the salary of {0}", [`${__(SP_PJ_MONTHS[cint(month) - 1])} ${year}`]), "green").appendTo($state);
			} else this.pill(incentive.due_on ? "Goes in the month's payroll" : "Not due yet", incentive.due_on ? "blue" : "gray").appendTo($state);
		});
	}

	edit_incentive($in, p) {
		const { incentive } = p;
		const profit = p.costs ? p.costs.profit : null;
		const $edit = $(`<div class="sp-pj-edit"></div>`).appendTo($in);
		const line = () => $(`<div class="sp-pj-line"></div>`).appendTo($edit);
		const type = (now) => this.choose([["Percent", __("Percent %")], ["Amount", __("A Fixed Amount")]], now || "Percent");
		const number = (now) => $(`<input type="number" min="0" step="any" class="form-control">`).val(now || "");
		const known = profit === null ? __("Its cost is not written") : this.sum(profit);
		$("<div></div>").text(`${__("Expected Profit")}: ${known}`).css("font-weight", "bold").appendTo($edit);
		$("<label></label>").text(__("The part of the profit that goes to the staff")).appendTo($edit);
		const $type = type(incentive.pool_type);
		const $value = number(incentive.pool_value);
		const $pool = $("<b></b>");
		line().append($type, $value, $pool);
		$("<label></label>").text(__("Who takes it, and how much each")).appendTo($edit);
		const $rows = $("<div></div>").appendTo($edit);
		const rows = [];
		const of = (kind, value, whole) => (kind === "Amount" ? flt(value) : whole === null ? null : (whole * flt(value)) / 100);
		const count = () => {
			const pool = of($type.val(), $value.val(), profit === null ? null : Math.max(profit, 0));
			$pool.text(pool === null ? "" : `= ${this.sum(pool)}`);
			let given = 0;
			rows.forEach((r) => {
				const amount = of(r.$type.val(), r.$value.val(), pool);
				given += flt(amount);
				r.$amount.text(amount === null ? "" : `= ${this.sum(amount)}`);
			});
			const over = pool !== null && given - pool > SP_PJ_HALF;
			$left.text(pool === null ? "" : __("Not shared out yet: {0}", [this.sum(pool - given)])).toggleClass("sp-pj-minus", over);
		};
		const add = (s = {}) => {
			const r = { $who: this.choose([["", __("Choose the Employee")], ...incentive.people.map((x) => [x.employee, x.name])], s.employee || "") };
			r.$type = type(s.share_type);
			r.$value = number(s.share_value);
			r.$amount = $("<b></b>");
			const $line = $(`<div class="sp-pj-line"></div>`).appendTo($rows);
			const $off = this.cross(() => {
				rows.splice(rows.indexOf(r), 1);
				$line.remove();
				count();
			});
			$line.append(r.$who, r.$type, r.$value, r.$amount, $off);
			rows.push(r);
		};
		const $left = $(`<div style="font-weight: bold"></div>`);
		this.small_button(`＋ ${__("Add an Employee")}`, () => add()).appendTo(line());
		$left.appendTo($edit);
		if (!incentive.people.length) this.small($edit, __("No employees are in the monthly payroll yet: add them in «Employees» first."));
		this.small($edit, __("It is due once the customer has paid the whole price, and is added to the salary of that month."));
		(incentive.shares && incentive.shares.length ? incentive.shares : [{}]).forEach(add);
		$edit.on("input change", count);
		count();
		const send = async (method, args) => {
			await frappe.call({ method: `${SP_PJ_INCENTIVE}.${method}`, args: { station: p.name, ...args }, freeze: true });
			this.again(p.name);
		};
		const $do = line();
		this.small_button(__("Save"), () => {
			const shares = rows
				.filter((r) => r.$who.val() || flt(r.$value.val()))
				.map((r) => ({ employee: r.$who.val(), share_type: r.$type.val(), share_value: flt(r.$value.val()) }));
			send("save", { values: { pool_type: $type.val(), pool_value: flt($value.val()), shares } });
		})
			.toggleClass("btn-default btn-primary")
			.appendTo($do);
		this.small_button(__("Cancel"), () => this.again(p.name)).appendTo($do);
		if (incentive.set) {
			this.small_button(__("Delete the Incentive"), () =>
				frappe.confirm(__("Delete the incentive of this project?"), () => send("remove"))
			).appendTo($do);
		}
	}

	cost_dialog(p, line) {
		const added = !!line.extra;
		const agreed = !!line.cost_open && line.qty > 0; // added to the contract, or sold with no cost: its estimate too
		const dialog = new frappe.ui.Dialog({
			title: added ? __(line.name ? "Edit the Cost" : "Add a Cost") : __("Write the Actual"),
			fields: [
				{ fieldname: "item", fieldtype: "Small Text", label: __("Item"), reqd: 1, read_only: added ? 0 : 1, default: line.item },
				{
					fieldname: "estimated",
					fieldtype: "Currency",
					label: __("Estimated Cost"),
					read_only: 1,
					hidden: added || agreed ? 1 : 0,
					default: line.estimated,
				},
				{
					fieldname: "unit_cost",
					fieldtype: "Currency",
					label: __("What One Unit Costs Us"),
					hidden: agreed ? 0 : 1,
					default: line.rate || undefined,
					description: agreed ? __("Qty {0}, sold to the customer at {1}", [line.qty, this.sum(line.sold_at)]) : "",
				},
				{ fieldname: "s1", fieldtype: "Section Break" },
				{ fieldname: "actual_amount", fieldtype: "Currency", label: __("Actual Cost"), default: line.actual ?? undefined },
				{ fieldname: "done_on", fieldtype: "Date", label: __("Finished On"), default: line.done_on || undefined },
				{ fieldname: "c1", fieldtype: "Column Break" },
				{ fieldname: "supplier_paid", fieldtype: "Currency", label: __("Paid to Suppliers"), default: line.supplier_paid || undefined },
				{ fieldname: "paid_on", fieldtype: "Date", label: __("Paid On"), default: line.paid_on || undefined },
				{ fieldname: "s2", fieldtype: "Section Break" },
				{ fieldname: "note", fieldtype: "Small Text", label: __("Note"), default: line.note },
			],
			primary_action_label: __("Save"),
			primary_action: async (values) => {
				if (!agreed) delete values.unit_cost;
				await frappe.call({
					method: `${SP_PJ_API}.save_cost`,
					args: { station: p.name, values: { ...values, key: line.key, name: line.name } },
					freeze: true,
				});
				dialog.hide();
				this.again(p.name);
			},
		});
		if (line.name) {
			dialog.set_secondary_action_label(__("Delete"));
			dialog.set_secondary_action(() =>
				frappe.confirm(__("Delete what was written on this line?"), async () => {
					await frappe.call({ method: `${SP_PJ_API}.delete_cost`, args: { station: p.name, name: line.name } });
					dialog.hide();
					this.again(p.name);
				})
			);
		}
		dialog.show();
	}

	draw_contract($in, p) {
		const { contract } = p;
		const $do = $(`<span></span>`);
		if (contract.can_change && ["Open", "Purchasing", "Installing"].includes(p.status)) {
			$(`<button type="button" class="btn btn-xs btn-default"></button>`)
				.text(`＋ ${__("Add or Take Off Items")}`)
				.on("click", () => frappe.new_doc("SP Change Order", { station: p.name }))
				.appendTo($do);
		}
		const admin = ["SP Admin", "System Manager"].some((r) => frappe.user.has_role(r));
		if (admin && p.payments && p.payments.remaining > 0 && p.status !== "Cancelled") {
			$do.append(" ");
			$(`<button type="button" class="btn btn-xs btn-default"></button>`)
				.text(__("Take Money Off"))
				.on("click", () => this.discount_dialog(p))
				.appendTo($do);
		}
		const $box = this.box($in, __("Agreed with the Customer"), $do);
		const $table = this.table(["Item", "Date", "Amount"]);
		const row = (text, date, amount, sign) => {
			const $tr = $("<tr></tr>").appendTo($table.find("tbody"));
			const $what = this.cell($tr, text);
			this.cell($tr, date && frappe.datetime.str_to_user(date), true);
			this.money(this.cell($tr), amount).toggleClass("sp-pj-minus", !!sign && amount < 0).toggleClass("sp-pj-plus", !!sign && amount > 0);
			return $what;
		};
		// it opens the quote the customer was sent, in its own words (Eng. Mohamed, 30-12-2026)
		const quote = contract.quote || {};
		const $first = row("", p.contract_date, contract.original);
		const open = (url, text) =>
			$(`<a target="_blank" rel="noopener"></a>`).attr({ href: url, "data-title": `${text} - ${p.customer || p.name}` }).text(text);
		if (quote.pdf) open(quote.pdf, __("The Agreed Quote")).prepend("📕 ").css("font-weight", "bold").appendTo($first);
		else $first.text(__("The Agreed Quote"));
		if (quote.sheet) $("<div></div>").append(open(quote.sheet, __("The Price Analysis Sheet")).prepend("📊 ")).appendTo($first);
		contract.changes.forEach((c) => {
			const $what = row(c.reason || __("Change Order"), c.posting_date, c.delta_amount, true).css("cursor", "pointer");
			c.lines.forEach((l) => this.small($what, `${l.qty > 0 ? "＋" : "－"} ${l.item_name || l.item_code} × ${Math.abs(l.qty)}`));
			$what.on("click", () => frappe.set_route("Form", "SP Change Order", c.name));
		});
		contract.drafts.forEach((c) => {
			const $what = row(c.reason || __("Change Order"), null, c.delta_amount, true).css("cursor", "pointer");
			this.pill("Not submitted yet: not counted", "orange").appendTo($("<div></div>").appendTo($what));
			$what.on("click", () => frappe.set_route("Form", "SP Change Order", c.name));
		});
		if (contract.discount) row(__("Money Taken Off"), null, -contract.discount, true);
		const $tr = $("<tr></tr>").appendTo($("<tfoot></tfoot>").appendTo($table));
		this.cell($tr, __("Total Agreed")).attr("colspan", 2); // sp-allow-number: the columns before the money
		this.money(this.cell($tr), contract.net);
		$table.appendTo($box);
	}

	discount_dialog(p) {
		const dialog = new frappe.ui.Dialog({
			title: __("Take Money Off"),
			fields: [
				{ fieldname: "amount", fieldtype: "Currency", label: __("Amount"), reqd: 1 },
				{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
			],
			primary_action_label: __("Save"),
			primary_action: async (values) => {
				await frappe.call({
					method: "smart_power.sp_stations.station.record_write_off",
					args: { station: p.name, ...values },
					freeze: true,
				});
				dialog.hide();
				this.again(p.name);
			},
		});
		dialog.show();
	}

	draw_terms($in, p) {
		const $edit =
			p.can_edit_terms &&
			this.small_button(`✎ ${__("Edit, Put Off or Add a Payment")}`, () => {
				$box.children().slice(1).remove();
				this.edit_terms($box, p);
			});
		const $box = this.box($in, __("The Agreed Way of Payment"), $edit);
		if (!p.terms.length) return this.none($box, __("The contract has no payment dates yet."));
		const $table = this.table(["Payment", "Due On", "Amount", "Before Stage", "Status"]);
		p.terms.forEach((t, i) => {
			const $tr = $("<tr></tr>").appendTo($table.find("tbody"));
			const $what = this.cell($tr, __("Payment {0}", [i + 1]));
			this.small($what, t.description);
			this.cell($tr, t.due_date && frappe.datetime.str_to_user(t.due_date), true);
			const $amount = this.money(this.cell($tr), t.amount);
			if (t.paid && t.left > SP_PJ_HALF) this.small($amount, __("Left: {0}", [this.sum(t.left)]));
			const $stage = this.cell($tr);
			if (p.can_terms) {
				const $choose = $(`<select class="form-control input-xs"></select>`).attr("aria-label", __("Before Stage"));
				$("<option></option>").val("").text(__("By its date")).appendTo($choose);
				p.stages.forEach((s) => $("<option></option>").val(s.stage).text(s.label).appendTo($choose));
				$choose
					.val(t.stage || "")
					.on("change", async () => {
						await frappe
							.call({ method: `${SP_PJ_API}.tie_payment`, args: { station: p.name, row: t.name, stage: $choose.val() || null } })
							.catch(() => {}); // the server's message is shown already
						this.again(p.name);
					})
					.appendTo($stage);
			} else $stage.text(t.stage_label || __("By its date"));
			this.pill(t.status, SP_PJ_COLOURS[t.status]).appendTo(this.cell($tr));
		});
		$table.appendTo($box);
		this.terms_changes($box, p.terms_changes);
	}

	// what the plan was before each change, and what the change was based on
	terms_changes($box, changes) {
		if (!changes.length) return;
		const $in = $(`<div style="padding: 0 16px 12px"></div>`).appendTo($box);
		$(`<div class="sp-pj-part"></div>`).text(__("The Changes of the Way of Payment")).appendTo($in);
		const day = (d) => (d ? frappe.datetime.str_to_user(d) : "");
		const plan = (rows) => rows.map((r) => `${this.sum(r.amount)} (${day(r.due_date)})`).join(" + ");
		changes.forEach((c) => {
			const $c = $(`<div style="margin-bottom: 10px"></div>`).appendTo($in);
			$("<b></b>").text(__("Based on: {0}", [c.basis])).appendTo($c);
			this.small($c, __("Agreed on {0}, written by {1} on {2}", [day(c.agreed_on), c.by, day(c.on)])); // sp-allow-number: a place in the sentence
			this.small($c, __("It was: {0}", [plan(c.before)]));
			this.small($c, __("It became: {0}", [plan(c.after)]));
		});
	}

	// the whole plan is written at once: a payment put off, taken away or added (Eng. Mohamed, 30-12-2026)
	edit_terms($box, p) {
		const total = p.terms.reduce((t, r) => t + r.amount, 0);
		const $edit = $(`<div class="sp-pj-edit"></div>`).appendTo($box);
		const $rows = $("<div></div>").appendTo($edit);
		const $left = $(`<div style="font-weight: bold"></div>`);
		const rows = [];
		const left = () => total - rows.reduce((t, r) => t + flt(r.$amount.val()), 0);
		const count = () => {
			rows.forEach((r, i) => r.$no.text(__("Payment {0}", [i + 1])));
			const rest = left();
			const even = Math.abs(rest) < 0.005; // sp-allow-number: half a piastre
			const said = rest > 0 ? __("Still to be put on a payment: {0}", [this.sum(rest)]) : __("More than the agreed price by {0}", [this.sum(-rest)]);
			$left
				.text(even ? `✓ ${__("The payments add up to the agreed price: {0}", [this.sum(total)])}` : said)
				.toggleClass("sp-pj-minus", !even)
				.toggleClass("sp-pj-plus", even);
		};
		const add = (t) => {
			const r = {
				name: t.name,
				$no: $("<b></b>"),
				$date: $(`<input type="date" class="form-control">`).attr("aria-label", __("Due On")).val(t.due_date || ""),
				$amount: $(`<input type="number" min="0" step="any" class="form-control">`).attr("aria-label", __("Amount")).val(t.amount || ""),
				$note: $(`<input type="text" class="form-control sp-pj-wide">`).attr("placeholder", __("Note")).val(t.description || ""),
			};
			const $line = $(`<div class="sp-pj-line"></div>`).appendTo($rows);
			const $off = this.cross(() => {
				rows.splice(rows.indexOf(r), 1);
				$line.remove();
				count();
			});
			$line.append(r.$no, r.$date, r.$amount, r.$note, $off);
			rows.push(r);
		};
		p.terms.forEach(add);
		const $more = $(`<div class="sp-pj-line"></div>`).appendTo($edit);
		this.small_button(`＋ ${__("Add a Payment")}`, () => {
			add({ amount: Math.max(Math.round(left() * 100) / 100, 0) });
			count();
		}).appendTo($more);
		$left.appendTo($more);
		$("<label></label>").text(__("What is the change based on?")).appendTo($edit);
		const $basis = $(`<textarea rows="2" class="form-control" style="width: 100%"></textarea>`)
			.attr("placeholder", __("For example: agreed with him in the meeting at the office"))
			.appendTo($edit);
		$("<label></label>").text(__("The Day of the Agreement")).appendTo($edit);
		const $day = $(`<input type="date" class="form-control">`).val(frappe.datetime.get_today()).appendTo($edit);
		$edit.on("input", count);
		count();
		const $do = $(`<div class="sp-pj-line" style="margin-top: 12px"></div>`).appendTo($edit);
		this.small_button(__("Save"), async () => {
			const plan = rows.map((r) => ({
				name: r.name,
				due_date: r.$date.val(),
				amount: flt(r.$amount.val()),
				description: r.$note.val(),
			}));
			await frappe.call({
				method: `${SP_PJ_TERMS}.save_terms`,
				args: { station: p.name, rows: plan, basis: $basis.val(), agreed_on: $day.val() },
				freeze: true,
			});
			this.again(p.name);
		})
			.toggleClass("btn-default btn-primary")
			.appendTo($do);
		this.small_button(__("Cancel"), () => this.again(p.name)).appendTo($do);
	}

	draw_payments(p) {
		const { payments } = p;
		const $do = [];
		if (p.can_statement) $do.push(this.small_button(`🧾 ${__("Customer Statement")}`, () => this.show_statement(p)));
		if (payments.can_record) {
			$do.push(
				this.small_button(`💰 ${__("Record Payment")}`, () =>
					smart_power.record_payment_dialog({ station: p.name }, () => this.again(p.name))
				).toggleClass("btn-default btn-primary")
			);
		}
		const $box = this.box(this.$body, __("The Customer's Payments"), $do);
		if (!payments.rows) return this.payment_sums($box, payments); // the collection: what remains alone
		const receipts = payments.rows.filter((r) => r.receipt).map((r) => r.receipt);
		const $table = this.table(["Date", "Amount", "Method", "Received By", "Confirmed By", "Receipt Photo", "Status"]);
		const $rows = $table.find("tbody");
		const other = (text, amount) => {
			const $tr = $("<tr></tr>").appendTo($rows);
			this.cell($tr);
			this.money(this.cell($tr), amount);
			this.cell($tr, text).attr("colspan", 5); // sp-allow-number: the columns left
		};
		if (payments.opening) other(__("Paid before the system"), payments.opening);
		payments.rows.forEach((r) => {
			const $tr = $("<tr></tr>").appendTo($rows);
			this.cell($tr, frappe.datetime.str_to_user(r.work_date), true);
			this.money(this.cell($tr), r.amount);
			const $method = this.cell($tr, r.method);
			if (r.is_deposit) this.small($method, __("Deposit"));
			if (r.third_party) this.small($method, __("Paid to {0} directly", [r.third_party]));
			this.cell($tr, r.receiver);
			this.cell($tr, r.confirmer);
			const $receipt = this.cell($tr);
			if (r.receipt) {
				$(`<button type="button" class="btn btn-xs btn-default"></button>`)
					.text(`🧾 ${__("Open the Receipt")}`)
					.on("click", () => sp.view_files(receipts, receipts.indexOf(r.receipt)))
					.appendTo($receipt);
			} else if (r.receipt_missing) {
				this.pill("The receipt is not attached yet", "orange").appendTo($receipt);
				if (payments.can_attach) {
					$(`<button type="button" class="btn btn-xs btn-default"></button>`)
						.text(`📎 ${__("Attach the Receipt")}`)
						.on("click", () => smart_power.attach_receipt(r.name, () => this.again(p.name)))
						.appendTo($receipt);
				}
			}
			this.pill(r.status, SP_PJ_COLOURS[r.status]).appendTo(this.cell($tr));
		});
		if (Math.abs(payments.direct) > SP_PJ_HALF) other(__("Posted in the books directly"), payments.direct);
		if (!$rows.children().length) this.none($box, __("No payments yet."));
		else $table.appendTo($box);
		this.payment_sums($box, payments);
	}

	// «كشف حساب العميل»: the customer's own paper opens, to print it or send it to him (1-1-2027)
	async show_statement(p) {
		const { message: made } = await frappe.call({
			method: `${SP_PJ_STATEMENT}.make`,
			type: "POST",
			args: { station: p.name },
			freeze: true,
			freeze_message: __("Making the PDF…"),
		});
		const bytes = Uint8Array.from(atob(made.content), (c) => c.charCodeAt(0));
		const file = new File([bytes], made.file_name, { type: "application/pdf" });
		const url = URL.createObjectURL(file);
		const send = () => {
			sp.viewer.close();
			sp.send_file(file, p.mobile);
		};
		sp.view_files([
			{
				title: made.file_name,
				url,
				type: "pdf",
				actions: [
					[`🖨 ${__("Print")}`, ($viewer) => sp.viewer.print($viewer, url)],
					[`📤 ${__("Send to the Customer")}`, send],
				],
			},
		]);
	}

	// bold and coloured, as the total agreed is (Eng. Mohamed, 30-12-2026)
	payment_sums($box, payments) {
		const $sums = $(`<div class="sp-pj-sums"></div>`).appendTo($box);
		[
			["Paid", payments.paid, "sp-pj-gain"],
			["Pending", payments.pending || null, ""],
			["Remaining", payments.remaining, payments.remaining > SP_PJ_HALF ? "sp-pj-owed" : "sp-pj-gain"],
		].forEach(([label, amount, colour]) => {
			if (amount === null || amount === undefined) return;
			this.money($("<div></div>").addClass(colour).text(`${__(label)}: `), amount).appendTo($sums);
		});
	}

	// --- the stages of the work --------------------------------------------------------------------

	draw_stages(p) {
		const $do = p.can_plan && $("<span></span>");
		if ($do) {
			const button = (label, press) =>
				$(`<button type="button" class="btn btn-xs btn-default"></button>`).text(label).on("click", press).appendTo($do.append(" "));
			button(`＋ ${__("Add a Stage")}`, () => this.new_stage(p));
			button(`✎ ${__("Write Other Stages")}`, () => this.other_stages(p));
			if (p.planned) button(`↺ ${__("The Ready Stages")}`, () => this.ready_stages(p));
		}
		const $box = this.box(this.$body, __("The Stages of the Work"), $do);
		const writes = p.rights.add_photos && p.status !== "Cancelled";
		const heads = ["No.", "Stage", "The Stage's Status", "Date", "Photos"];
		const $table = this.table(heads).addClass("sp-pj-stages").appendTo($box);
		p.stages.forEach((s) => {
			const $tr = $("<tr></tr>").appendTo($table.find("tbody"));
			$(`<span class="sp-pj-no"></span>`).addClass(s.status).text(s.number).appendTo(this.cell($tr));
			this.stage_words(this.cell($tr).addClass("sp-pj-stage"), s);
			const [said, colour] = SP_PJ_STAGES[s.status] || ["Not started yet", "gray"];
			const $status = this.cell($tr).append(this.pill(said, colour).prepend(s.status === "Done" ? "✓ " : ""), " ");
			if (writes) {
				$(`<button type="button" class="btn btn-xs btn-default"></button>`)
					.text(`✎ ${__("Record the Status")}`)
					.on("click", () => this.stage_dialog(p, s))
					.appendTo($status);
			}
			this.stage_days(this.cell($tr), s);
			const $photos = this.cell($tr);
			if (s.photos.length) $("<b></b>").text(`${s.photos.length} 📷 `).appendTo($photos);
			if (writes) {
				$(`<button type="button" class="btn btn-xs btn-default"></button>`)
					.text(`📷 ${__("Add Photos")}`)
					.on("click", () => this.add_photos(p, s))
					.appendTo($photos);
			}
			if (s.photos.length) {
				const $under = $(`<tr class="sp-pj-under"></tr>`).appendTo($table.find("tbody"));
				this.cell($under);
				this.photos(this.cell($under).attr("colspan", heads.length - 1), s.photos);
			}
		});
	}

	stage_words($in, s) {
		$("<b></b>").text(s.label).appendTo($in);
		if (s.status !== "Skipped" && s.due) {
			const due = s.due === true ? __("A payment before it is not paid yet") : __("Not paid yet before it: {0}", [this.sum(s.due)]);
			$(`<div class="sp-pj-due"></div>`).text(`🚩 ${due}`).appendTo($in);
		} else if (s.tied && s.status !== "Skipped") {
			$(`<div class="sp-pj-small sp-pj-plus"></div>`).text(`✓ ${__("Its payment is paid")}`).appendTo($in);
		}
		this.small($in, s.note);
		if (s.unpaid_reason) this.small($in, __("Went on before the payment: {0}", [s.unpaid_reason]));
		if (s.days.length) {
			this.small($in, __("In the site's log: {0}", [s.days.map((d) => frappe.datetime.str_to_user(d)).join("، ")]));
		}
	}

	// the days write themselves: the status recorded and the last photo added (Eng. Mohamed, 30-12-2026)
	stage_days($in, s) {
		const days = [
			["Started On", s.started_on],
			["Finished On", s.done_on],
			["Last Photos On", s.photos_on],
		].filter(([, day]) => day);
		if (!days.length && s.recorded_on) days.push(["Recorded On", s.recorded_on]);
		const $days = $(`<div class="sp-cust-dates"></div>`).appendTo($in);
		days.forEach(([label, day]) =>
			$("<div></div>")
				.append($("<span></span>").text(`${__(label)}: `), $(`<bdi dir="ltr"></bdi>`).text(frappe.datetime.str_to_user(day)))
				.appendTo($days)
		);
	}

	// --- the project's own stages -------------------------------------------------------------------

	async plan(p, method, args) {
		await frappe.call({ method: `${SP_PJ_PLAN}.${method}`, args: { station: p.name, ...args }, freeze: true });
		this.again(p.name);
	}

	new_stage(p) {
		const last = p.stages.length ? p.stages[p.stages.length - 1].number + 1 : 1;
		const dialog = new frappe.ui.Dialog({
			title: __("Add a Stage"),
			fields: [
				{ fieldname: "label", fieldtype: "Data", label: __("The Stage's Name"), reqd: 1 },
				{
					fieldname: "number",
					fieldtype: "Int",
					label: __("The Stage's Number"),
					default: last,
					description: __("0 puts it before them all. Those of this number and after it move down one."),
				},
			],
			primary_action_label: __("Add"),
			primary_action: async (values) => {
				await this.plan(p, "add_stage", { label: values.label, number: cint(values.number) });
				dialog.hide();
			},
		});
		dialog.show();
	}

	other_stages(p) {
		const dialog = new frappe.ui.Dialog({
			title: __("Write Other Stages"),
			fields: [
				{
					fieldname: "labels",
					fieldtype: "Small Text",
					label: __("The project's stages, each on a line"),
					reqd: 1,
					description: __("They take the place of the ready stages. A stage with a status, photos or a payment stays."),
				},
				{
					fieldname: "first",
					fieldtype: "Select",
					label: __("The Number of the First Stage"),
					options: ["0", "1"],
					default: "1",
				},
			],
			primary_action_label: __("Save"),
			primary_action: async (values) => {
				await this.plan(p, "write_stages", { labels: values.labels, first: cint(values.first) });
				dialog.hide();
			},
		});
		dialog.show();
	}

	ready_stages(p) {
		frappe.confirm(__("Bring back the ready stages in their order? Your own stages that are not used yet are taken off."), () =>
			this.plan(p, "restore", {})
		);
	}

	photos($in, files) {
		const $photos = $(`<div class="sp-pj-photos"></div>`).appendTo($in);
		files.forEach((f, i) => {
			const $button = $(`<button type="button"></button>`)
				.attr({ title: [f.title, f.by].filter(Boolean).join(" - "), "aria-label": f.title })
				.on("click", () => sp.view_files(files, i))
				.appendTo($photos);
			if (SP_PJ_IMAGE.test(f.type)) $(`<img alt="" loading="lazy">`).attr("src", f.thumb || f.url).appendTo($button);
			else $button.text(SP_PJ_VIDEO.test(f.type) ? "🎬" : "📄");
		});
	}

	async add_photos(p, s) {
		const { message: docname } = await frappe.call({
			method: `${SP_PJ_API}.open_stage`,
			args: { station: p.name, stage: s.stage },
		});
		new frappe.ui.FileUploader({
			doctype: "SP Project Stage",
			docname,
			allow_multiple: true,
			make_attachments_public: false,
			on_success: (file) => {
				frappe.show_alert({ message: __("Uploaded: {0}", [file.file_name]), indicator: "green" });
				// the photos of one press are copied and shown together
				clearTimeout(this.uploading);
				this.uploading = setTimeout(async () => {
					await frappe.call({ method: `${SP_PJ_API}.photos_added`, args: { station: p.name } });
					this.again(p.name);
				}, SP_PJ_TYPING_MS);
			},
		});
	}

	stage_dialog(p, s) {
		const dialog = new frappe.ui.Dialog({
			title: s.label,
			fields: [
				{ fieldname: "label", fieldtype: "Data", label: __("The Stage's Name"), default: s.label, hidden: p.can_plan && s.own ? 0 : 1 },
				{ fieldname: "number", fieldtype: "Int", label: __("The Stage's Number"), default: s.number, hidden: p.can_plan ? 0 : 1 },
				{
					fieldname: "status",
					fieldtype: "Select",
					label: __("The Stage's Status"),
					options: [
						{ value: "", label: __("Not started yet") },
						...Object.entries(SP_PJ_STAGES).map(([value, [label]]) => ({ value, label: __(label) })),
					],
					default: s.status || "",
				},
				{
					fieldname: "day",
					fieldtype: "Date",
					label: __("Date"),
					default: s.done_on || s.started_on || frappe.datetime.get_today(),
					depends_on: "eval:['Started', 'Done'].includes(doc.status)",
				},
				{ fieldname: "note", fieldtype: "Small Text", label: __("Note"), default: s.note },
				{
					fieldname: "unpaid_reason",
					fieldtype: "Small Text",
					label: __("A payment before it is not paid yet: why does the work go on?"),
					default: s.unpaid_reason,
					hidden: s.due ? 0 : 1,
					depends_on: "eval:['Started', 'Done'].includes(doc.status)",
					mandatory_depends_on: s.due ? "eval:['Started', 'Done'].includes(doc.status)" : "",
				},
			],
			primary_action_label: __("Save"),
			primary_action: async (values) => {
				await frappe.call({
					method: `${SP_PJ_API}.save_stage`,
					args: { station: p.name, stage: s.stage, ...values },
					freeze: true,
				});
				dialog.hide();
				this.again(p.name);
			},
		});
		if (p.can_plan) {
			dialog.set_secondary_action_label(__("Take It Off the Project"));
			dialog.set_secondary_action(() =>
				frappe.confirm(__("Take the stage «{0}» off this project?", [s.label]), async () => {
					await this.plan(p, "take_off", { stage: s.stage });
					dialog.hide();
				})
			);
		}
		dialog.show();
	}

	// --- what they are drawn with ------------------------------------------------------------------

	box($in, title, $end) {
		const $box = $(`<div class="sp-pj-box"></div>`).appendTo($in);
		const $head = $(`<div class="sp-pj-head"></div>`).append($("<span></span>").text(title)).appendTo($box);
		if ($end) $(`<span class="sp-pj-end"></span>`).append($end).appendTo($head);
		return $box;
	}

	small_button(label, press) {
		return $(`<button type="button" class="btn btn-xs btn-default"></button>`).text(label).on("click", press);
	}

	cross(press) {
		return this.small_button(`✕ ${__("Delete")}`, press);
	}

	choose(options, now) {
		const $choose = $(`<select class="form-control"></select>`);
		options.forEach(([value, label]) => $("<option></option>").val(value).text(label).appendTo($choose));
		return $choose.val(now);
	}

	none($box, text) {
		$(`<div class="text-muted" style="padding: 12px 16px"></div>`).text(text).appendTo($box);
	}

	chips(chips, first) {
		const $chips = $(`<div class="sp-pj-chips"></div>`);
		if (first) $("<div></div>").append($("<b></b>").text(first)).appendTo($chips);
		chips.forEach(([label, amount]) =>
			$("<div></div>")
				.append($("<span></span>").text(__(label)), this.money($("<b></b>"), amount, label === "Expected Profit"))
				.appendTo($chips)
		);
		return $chips;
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

	// nothing is written where there is no amount; `red`: below zero it is a loss
	money($in, amount, red) {
		if (amount === null || amount === undefined) return $in;
		$(`<bdi dir="ltr" style="white-space: nowrap"></bdi>`).text(this.sum(amount)).appendTo($in);
		return red && amount < 0 ? $in.addClass("sp-pj-minus") : $in;
	}

	// the estimate less the actual: saved, or over it
	saved($td, amount) {
		if (amount === null || Math.abs(amount) < SP_PJ_HALF) return $td;
		return this.money($td, amount).addClass(amount < 0 ? "sp-pj-minus" : "sp-pj-plus");
	}

	small($in, text) {
		if (text) $(`<div class="sp-pj-small"></div>`).append($("<bdi></bdi>").text(text)).appendTo($in);
	}

	pill(text, colour) {
		return $(`<span class="indicator-pill"></span>`).addClass(colour || "gray").text(__(text));
	}
}
