// «عروض الأسعار» (the quotes register, Eng. Mohamed, 24-12-2026): the quotes of each year by the month they
// were opened in, the newest first, the open and the closed together, with the customers' requests that
// have no quote yet, to be taken and quoted. The months are closed, and each says how many of it are new
// requests, late, open, accepted or refused: a press on a number opens the month on them only. A quote opens on
// the customer's file: its steps, the price analysis sheet, the quotes, the photos, whatever was
// uploaded. It is done, followed up and closed from there. The rules and who sees which file are on
// the server (smart_power.sp_sales.quotes_register).
//
//     sp-quotes-register                 the last year
//     sp-quotes-register/<year>          a year
//     sp-quotes-register/quote/<name>    a quote
//     sp-quotes-register/case/<name>     a customer's request: its quote, or its own file until it has one
const SP_QR = "sp-quotes-register";
const SP_QR_API = "smart_power.sp_sales.quotes_register";
const SP_QR_QUEUE = "smart_power.sp_sales.quote_queue"; // the requests: taking, asking, starting a quote
const SP_QR_FILE = "smart_power.sp_sales.request_file"; // a request's data, read and changed from here
const SP_QR_QUOTE = "quote";
const SP_QR_CASE = "case";
const SP_QR_OVERDUE = "Overdue"; // the dashboard's "requests over 24 h" opens on these
const SP_QR_NOT_SENT = ["Quote", "Send"]; // the steps of a request before its quote is sent
// the years are the one division; what a month holds is on its line, closed (Eng. Mohamed, 28-12-2026)
const SP_QR_ALL = "all";
const SP_QR_MARKS = [
	["request", "📥", "New Requests: {0}"],
	["late", "🚩", "Late: {0}"],
	["open", "", "Open: {0}"],
	["accepted", "", "Accepted: {0}"],
	["refused", "", "Refused: {0}"],
	[SP_QR_ALL, "", "Quotes: {0}"],
];
const SP_QR_TYPING_MS = 400; // sp-allow-number: the search waits for the typing to stop
const SP_QR_MONTHS = [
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
const SP_QR_COLOURS = {
	Sent: "blue",
	"Needs repricing": "red",
	Approved: "green",
	Lost: "red",
	Expired: "orange",
};
const SP_QR_TYPES = [
	[/^(jpe?g|png|gif|webp|bmp|heic|svg)$/, "🖼", "Photo"],
	[/^(mp4|webm|mov|m4v|ogv|avi|mkv|3gp)$/, "🎬", "Video Clip"],
	[/^(mp3|amr|wav|m4a|ogg|opus|aac)$/, "🎤", "Voice Clip"],
	[/^pdf$/, "📕", "PDF File"],
	[/^(xlsx?|xlsm|csv)$/, "📊", "Excel Sheet"],
	[/^docx?$/, "📘", "Word Document"],
];

// a quote's days in its row: the first ones and the last; all of them are on its own screen
const SP_QR_DATES = 6; // sp-allow-number: lines in a row
const SP_QR_SAID = 90; // sp-allow-number: the letters of the last follow-up shown in a row
const SP_QR_EVENTS = {
	Request: "Request Opened On",
	Quote: "Quote Date",
	Sent: "Quote Sent On",
	Revision: "Change Asked For On",
	Won: "Contracted On",
	Ready: "Quote Finished On",
	Accepted: "Accepted On",
	Lost: "Refused On",
};
// where a quote is now, in words
const SP_QR_STEPS = {
	Making: "The quote is being made",
	Revising: "The quote is being changed",
	"To Send": "Done, to be sent",
	"To Follow": "Sent, to be followed up",
	Followed: "Being followed up",
	Accepted: "Accepted, waiting for the deposit",
	Won: "Accepted, in the projects",
	Lost: "Refused",
};
// the way of every quote, and the answer of the server that says each part is passed
const SP_QR_WAY = [
	["made", "Making the Quote"],
	["sent", "Sending to the Customer"],
	["followed", "Followed Up"],
	["closed", "The Quote Is Closed"],
];
const SP_QR_LISTS = [
	["Customer", "Customers"],
	["Lead", "Leads"],
	["Quotation", "All Quotations", { sp_is_latest: 1 }],
];
// what is typed and what is written, in one spelling (as search_key on the server): أحمد finds احمد
const sp_qr_key = (text) =>
	String(text || "")
		.replace(/[أإآٱ]/g, "ا")
		.replace(/ة/g, "ه")
		.replace(/[ىئ]/g, "ي")
		.replace(/ؤ/g, "و")
		.replace(/\u0640|[\u064b-\u0652\u0670]/g, "")
		.replace(/[٠-٩]/g, (digit) => "٠١٢٣٤٥٦٧٨٩".indexOf(digit))
		.replace(/\s+/g, " ")
		.trim()
		.toLowerCase();
const SP_QR_FOLLOW_UPS = ["First Follow-up", "Second Follow-up", "Third Follow-up", "Fourth Follow-up", "Fifth Follow-up"];

frappe.pages[SP_QR].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Quotes"), single_column: true });
	wrapper.sp_quotes_register = new SPQuotesRegister(page);
};

frappe.pages[SP_QR].on_page_show = function (wrapper) {
	const view = frappe.route_options && frappe.route_options.view;
	frappe.route_options = null;
	if (!wrapper.sp_quotes_register) return;
	wrapper.sp_quotes_register.overdue = view === SP_QR_OVERDUE; // the dashboard's only
	wrapper.sp_quotes_register.show();
};

class SPQuotesRegister {
	constructor(page) {
		this.page = page;
		this.search = "";
		this.overdue = false; // only the requests past their hours and not sent yet, of all the years
		this.folded = {}; // the months the user opened or closed, kept while the page is open
		this.picks = {}; // the number pressed on a month's line, kept the same way
		this.looks = {}; // what is searched for in a tab or in one group of it, kept the same way
		$(`<style>
			.sp-qr-years { display: flex; flex-wrap: wrap; gap: 8px; margin: 12px 0; }
			.sp-qr-years .btn { font-weight: bold; }
			.sp-qr-look { width: 260px; max-width: 100%; }
			.sp-qr-years .btn.btn-default.active { background: #1f4678; color: #fff; }
			.sp-qr-month { border: 1px solid var(--border-color); border-radius: 8px; margin-bottom: 10px; overflow-x: auto; }
			.sp-qr-month-head { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; padding-inline-end: 12px;
				background: var(--subtle-fg); border-inline-start: 4px solid #f2a23a; }
			.sp-qr-fold { display: flex; align-items: center; gap: 10px; border: 0; padding: 12px 16px;
				font-weight: bold; color: #1f4678; background: none; text-align: start; }
			.sp-qr-count { color: var(--text-muted); font-size: 12px; }
			.sp-qr-marks { display: flex; flex: 1; flex-wrap: wrap; justify-content: flex-end; align-items: center; gap: 6px; }
			.sp-qr-marks .btn { border-radius: 14px; font-weight: bold; }
			.sp-qr-marks .btn.late { color: #c0392b; }
			.sp-qr-marks .btn.open { color: #1f4678; }
			.sp-qr-marks .btn.accepted { color: #1e7e34; }
			.sp-qr-marks .btn.active { background: #f2a23a; color: #1f4678; }
			.sp-qr-part { padding: 8px 16px; font-weight: bold; color: #1f4678; }
			.sp-qr table { margin: 0; }
			.sp-qr table th { white-space: nowrap; }
			.sp-qr table td { vertical-align: middle; }
			.sp-qr table td .btn { white-space: nowrap; }
			.sp-qr table .indicator-pill { white-space: nowrap; }
			.sp-qr-row { cursor: pointer; }
			.sp-qr-dates { white-space: nowrap; font-size: 12px; line-height: 1.7; } /* sp-allow-number: the space between two lines */
			.sp-qr-dates span { color: var(--text-muted); }
			.sp-qr-dates bdi { font-weight: bold; }
			.sp-qr-actions { display: flex; flex-wrap: wrap; gap: 6px; justify-content: flex-end; }
			.sp-qr-step bdi[dir="ltr"] { white-space: nowrap; }
			.sp-qr-missing { display: flex; flex-wrap: wrap; gap: 4px; }
			.sp-qr-years { align-items: center; }
			.sp-qr-years .btn small { font-weight: normal; }
			.sp-qr-years .sp-qr-look { margin-inline-start: auto; }
			.sp-qr-late { color: #c0392b; font-size: 12px; font-weight: bold; margin-top: 4px; }
			.sp-qr-deposit { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px 20px;
				padding: 14px 18px; margin-bottom: 12px; border: 2px solid #f2a23a; border-radius: 8px; font-weight: bold; color: #1f4678; }
			.sp-qr-now { padding: 10px 14px; border-radius: 8px; border: 1px solid var(--border-color); margin-bottom: 12px; }
			.sp-qr-now.late { border: 2px solid #c0392b; color: #c0392b; font-weight: bold; }
			.sp-qr-step { color: var(--text-muted); font-size: 12px; margin-top: 4px; }
			.sp-qr-way { display: flex; flex-wrap: wrap; gap: 8px; margin: 16px 0; }
			.sp-qr-way div { flex: 1; min-width: 140px; text-align: center; padding: 10px; border-radius: 8px; font-weight: bold;
				border: 1px solid var(--border-color); color: var(--text-muted); }
			.sp-qr-way .done { background: #1f4678; color: #fff; }
			.sp-qr-way .now { border: 2px solid #f2a23a; color: #1f4678; }
			.sp-qr-way .press { cursor: pointer; }
			.sp-qr-way .press:hover { background: #f2a23a; color: #1f4678; }
			.sp-qr-way .refused { background: #c0392b; color: #fff; }
			.sp-qr-heading { font-weight: bold; color: #1f4678; margin: 20px 0 8px; }
			.sp-qr-facts { display: flex; flex-wrap: wrap; gap: 8px 28px; }
			.sp-qr-facts span { color: var(--text-muted); }
			.sp-qr-thumb { width: 72px; text-align: center; font-size: 26px; }
			.sp-qr-thumb img { width: 64px; height: 48px; object-fit: cover; border-radius: 4px; }
		</style>`).appendTo(page.main);
		this.$body = $(`<div class="sp-qr"></div>`).appendTo(page.main);
		// the customer's folder of the device is uploaded while its quote is open here
		$(document).on("sp_quote_files", (e, name) => {
			const [page_name, , quote] = frappe.get_route();
			if (page_name === SP_QR && quote === name) this.show_quote(name);
		});
	}

	show() {
		const [, first, second] = frappe.get_route();
		if (first === SP_QR_QUOTE && second) return this.show_quote(second);
		if (first === SP_QR_CASE && second) return this.show_case(second);
		return this.show_year(first);
	}

	async get(method, args, api = SP_QR_API) {
		// only the last screen asked for is drawn: an answer that comes late is left
		const asked = (this.asked = {});
		const { message } = await frappe.call({ method: `${api}.${method}`, args });
		return asked === this.asked ? message : null;
	}

	// --- the years and the months ----------------------------------------------------------------

	async show_year(year) {
		this.from = year; // where the customer's file goes back to
		this.page.clear_inner_toolbar();
		this.page.set_title(__("Quotes"));
		if ((frappe.boot.page_info || {})["sp-quote-request"]) {
			this.page.add_inner_button(__("New Quote Request"), () => frappe.set_route("sp-quote-request"));
		}
		if (sp.outside_quote.allowed()) {
			this.page.add_inner_button(__("Add a Quote Made Outside"), () => sp.outside_quote.open());
		}
		// what the requests' and customers' menu opened, and the quotes as a list with filters
		SP_QR_LISTS.forEach(([doctype, label, filters]) => {
			if (!frappe.model.can_read(doctype)) return;
			const open = () => frappe.set_route("List", doctype, "List", filters || {});
			this.page.add_inner_button(__(label), open, __("Lists"));
		});
		this.$body.empty();
		const $search = $(`<input type="search" class="form-control">`)
			.attr("placeholder", __("Search all the years: the customer, the mobile or the quote's number"))
			.val(this.search)
			.appendTo(this.$body);
		const $list = $("<div></div>").appendTo(this.$body);
		this.again = () => this.show_year(year);
		const load = async () => {
			const waiting = this.overdue && !this.search ? 1 : 0;
			const data = await this.get("register", { year: cint(year) || null, search: this.search, waiting });
			if (data) this.draw_year($list.empty(), data);
		};
		$search.on("input", () => {
			this.search = $search.val().trim();
			clearTimeout(this.typing);
			this.typing = setTimeout(load, SP_QR_TYPING_MS);
		});
		await load();
	}

	draw_year($list, data) {
		this.groups = [];
		this.tab = `tab-${data.year}`;
		if (!this.search) this.draw_years($list, data);
		this.$none = $(`<div class="text-muted p-4"></div>`).text(__("No quotes here.")).hide().appendTo($list);
		data.months.forEach((m) => this.draw_month($list, m));
		this.look();
	}

	// the years, each with what is open and late in it, and the search in the one that is open
	draw_years($list, data) {
		const $years = $(`<div class="sp-qr-years"></div>`).appendTo($list);
		data.years.forEach((y) => {
			const { quotes, requests, open, late } = data.counts[y];
			const $year = $(`<button type="button" class="btn btn-default"></button>`)
				.toggleClass("active", y === data.year)
				.text(`${y} (${quotes}) `)
				.on("click", () => {
					this.overdue = false;
					// the year that is open already is drawn again: the dashboard's view is over
					if (String(this.from || "") === String(y)) this.again();
					else frappe.set_route(SP_QR, String(y));
				})
				.appendTo($years);
			const waits = [
				requests && `📥 ${requests}`,
				open && __("Open: {0}", [open]),
				late && `🚩 ${__("Late: {0}", [late])}`,
			].filter(Boolean);
			if (waits.length) $("<small></small>").text(waits.join(" · ")).appendTo($year);
		});
		if (data.year) this.look_box(this.tab, data.year).appendTo($years);
		if (!this.overdue) return;
		$(`<button type="button" class="btn btn-default active"></button>`)
			.text(`🚩 ${__("Late Requests")} ✕`)
			.attr("title", __("Show All"))
			.on("click", () => {
				this.overdue = false;
				this.again();
			})
			.appendTo($years);
	}

	// the numbers of its month a row is counted in
	quote_marks(q) {
		const late = !!(q.now && q.now.late);
		return [
			SP_QR_ALL,
			!q.closing && "open",
			late && "late",
			["Accepted", "Won"].includes(q.closing) && "accepted",
			q.closing === "Lost" && "refused",
			late && SP_QR_NOT_SENT.includes(q.now.stage) && SP_QR_OVERDUE,
		].filter(Boolean);
	}

	request_marks(r) {
		return ["request", ...(r.state === SP_QR_OVERDUE ? ["late", SP_QR_OVERDUE] : [])];
	}

	// a search in one tab, or in one month of it: only its own rows, as they are typed
	look_box(key, name) {
		const $box = $(`<input type="search" class="form-control input-sm sp-qr-look">`)
			.attr("placeholder", `🔍 ${__("Search in {0} only", [name])}`)
			.val(this.looks[key] || "")
			.on("input", () => {
				this.looks[key] = $box.val();
				this.look();
			});
		return $box;
	}

	look() {
		// the search in all the years shows whatever it found
		const all = this.search ? "" : sp_qr_key(this.looks[this.tab]);
		let any = false;
		this.groups.forEach((g) => {
			const own = this.search ? "" : sp_qr_key(this.looks[g.key]);
			const pick = this.overdue ? SP_QR_OVERDUE : this.picks[g.key];
			let found = 0;
			g.$parts.each((_i, part) => {
				let here = 0;
				$(part)
					.find("tbody tr")
					.each((_j, tr) => {
						const text = $(tr).data("look");
						const marked = !pick || $(tr).data("marks").includes(pick);
						const shown = marked && text.includes(all) && text.includes(own);
						$(tr).toggle(shown);
						if (shown) here += 1;
					});
				$(part).toggle(here > 0);
				found += here;
			});
			const looking = !!(all || own);
			g.$count.text(looking ? __("Found {0} of {1}", [found, g.rows]) : "");
			g.$marks.find(".btn").each((_i, b) => $(b).toggleClass("active", !this.overdue && $(b).data("mark") === pick));
			const kept = found > 0 || !!own || !(all || this.overdue);
			any = any || kept;
			g.$group.toggle(kept); // the months without any are left out
			g.fold(looking || this.overdue || g.open());
		});
		this.$none.toggle(!any);
	}

	// what a row is found by
	found_by($tr, marks, ...texts) {
		$tr.data("marks", marks);
		$tr.data("look", sp_qr_key(texts.filter(Boolean).join(" | ")));
	}

	// a month's line, closed: its numbers are read from outside, and the arrow opens all of it
	draw_month($list, { year, month, requests, quotes }) {
		const key = `${year}-${month}`;
		const title = `${__(SP_QR_MONTHS[month - 1])} ${year}`;
		const open = () => !!this.search || !!this.folded[key];
		const $month = $(`<div class="sp-qr-month"></div>`).appendTo($list);
		const $bar = $(`<div class="sp-qr-month-head"></div>`).appendTo($month);
		const $head = $(`<button type="button" class="sp-qr-fold"></button>`).appendTo($bar);
		const $sign = $("<span></span>").appendTo($head);
		$("<span></span>").text(title).appendTo($head);
		const $marks = $(`<div class="sp-qr-marks"></div>`).appendTo($bar);
		const $count = $(`<span class="sp-qr-count"></span>`).appendTo($marks);
		if (!this.search) this.look_box(key, title).appendTo($bar);
		const $inside = $("<div></div>").appendTo($month);
		const part = (heading, $table) =>
			$("<div></div>")
				.append(heading ? $(`<div class="sp-qr-part"></div>`).text(heading) : "", $table)
				.appendTo($inside);
		if (requests.length) part(`📥 ${__("New Requests, No Quote Made Yet")}`, this.requests_table(requests));
		if (quotes.length) part(requests.length ? __("Quotes") : "", this.quotes_table(quotes));
		const fold = (shown) => {
			$sign.text(shown ? "▾" : "◂");
			$head.attr("aria-expanded", String(shown));
			$inside.toggle(shown);
		};
		const marks = [...requests.map((r) => this.request_marks(r)), ...quotes.map((q) => this.quote_marks(q))];
		SP_QR_MARKS.forEach(([mark, sign, words]) => {
			const count = marks.filter((m) => m.includes(mark)).length;
			if (!count) return;
			$(`<button type="button" class="btn btn-default btn-xs"></button>`)
				.addClass(mark)
				.data("mark", mark)
				.text(`${sign} ${__(words, [count])}`.trim())
				.on("click", () => {
					// pressed again, or «all of them»: the whole month
					const same = this.picks[key] === mark || mark === SP_QR_ALL;
					if (same) delete this.picks[key];
					else this.picks[key] = mark;
					this.folded[key] = true;
					this.look();
				})
				.appendTo($marks);
		});
		this.groups.push({ key, $group: $month, $parts: $inside.children(), $marks, $count, rows: marks.length, fold, open });
		$head.on("click", () => {
			this.folded[key] = $head.attr("aria-expanded") !== "true";
			// the arrow gives all of the month
			if (this.folded[key]) delete this.picks[key];
			this.look();
			fold(this.folded[key]);
		});
	}

	// what came in and has no quote: who took it, what it lacks, and the start of its quote
	requests_table(requests) {
		const heads = ["Customer", "Dates", "Kind of Station", "Missing Fields", "Status", "Who Did What", ""];
		const $table = this.table(heads);
		requests.forEach((r) => {
			const late = r.state === SP_QR_OVERDUE;
			const $tr = $("<tr></tr>").appendTo($table.find("tbody"));
			const $customer = this.cell($tr).append(late ? "🚩 " : "", $("<b></b>").text(r.customer_name || r.name));
			this.small($customer, r.mobile, true);
			const $dates = $(`<div class="sp-qr-dates"></div>`).appendTo(this.cell($tr));
			[
				["Request Opened On", r.opened],
				["Due On", r.quote_due_at && r.quote_due_at.split(" ")[0]],
			].forEach(([label, day]) => {
				if (!day) return;
				$("<div></div>")
					.append(
						$("<span></span>").text(`${__(label)}: `),
						$(`<bdi dir="ltr"></bdi>`).text(frappe.datetime.str_to_user(day))
					)
					.appendTo($dates);
			});
			const $kind = this.cell($tr, r.system_type);
			(r.key_data || []).forEach((d) => this.small($kind, d));
			// a submitted survey is done: the quote creator need not wait for it (BUG-5)
			if (r.survey === "Done") this.pill("Site Survey Done", "green").appendTo($kind);
			else if (r.site_visit_needed || r.survey) this.pill("Site Visit Needed", "orange").appendTo($kind);
			const $missing = $(`<div class="sp-qr-missing"></div>`).appendTo(this.cell($tr));
			(r.missing_fields || []).forEach((m) =>
				$(`<span class="indicator-pill red"></span>`).text(m).appendTo($missing)
			);
			const $status = this.cell($tr);
			if (r.taken_by) {
				this.pill("The quote is being made", "blue").appendTo($status);
			} else this.pill("Nobody took it yet", late ? "red" : "orange").appendTo($status);
			this.cell($tr).append(
				this.people([
					["Request Opened By", r.requested_by_name],
					["Quote Made By", r.taken_by || __("Not made yet")],
					["Followed Up By", r.follow_up_owner_name],
				])
			);
			this.found_by($tr, this.request_marks(r), r.customer_name, r.name, r.mobile, r.system_type, r.requested_by_name, r.taken_by, r.follow_up_owner_name);
			this.request_actions($(`<div class="sp-qr-actions"></div>`).appendTo(this.cell($tr)), r);
			if (r.can_open) {
				$tr.addClass("sp-qr-row").on("click", () => frappe.set_route(SP_QR, SP_QR_CASE, r.name));
			}
		});
		return $table;
	}

	request_actions($actions, r) {
		const button = (label, kind, press) =>
			$(`<button type="button" class="btn btn-sm ${kind}"></button>`)
				.text(label)
				.on("click", (e) => {
					e.stopPropagation(); // not the row's own click
					press();
				})
				.appendTo($actions);
		if (r.can_act) button(__("Start the Quote"), "btn-primary", () => this.start_quote(r.name));
		// free, and to a quote creator only; starting its quote takes it too
		if (r.can_take) button(__("Take"), "btn-default", () => this.take(r.name));
		if (r.can_act) button(__("What Does It Need?"), "btn-default", () => this.ask_for(r.name, r.missing_fields));
	}

	async take(name) {
		await frappe.call({ method: `${SP_QR_QUEUE}.take`, args: { case: name }, freeze: true });
		frappe.show_alert({ message: __("Request {0} is yours", [name]), indicator: "green" });
		this.again();
	}

	async start_quote(name) {
		const { message } = await frappe.call({
			method: `${SP_QR_QUEUE}.start_quote`,
			args: { case: name },
			freeze: true,
		});
		frappe.set_route("sp-quote-builder", message.quotation);
	}

	// the data the customer did not give, or a visit to the site
	ask_for(name, missing) {
		this.choose(__("What Does It Need?"), [
			[`📝 ${__("Ask for Missing Data")}`, () => this.ask_missing_data(name, missing)],
			[`📍 ${__("Ask for a Site Survey")}`, () => this.ask_site_survey(name)],
		]);
	}

	ask_missing_data(name, missing) {
		const note = {
			fieldname: "message",
			fieldtype: "Small Text",
			label: __("What is missing?"),
			reqd: 1,
			default: (missing || []).join(", "),
		};
		frappe.prompt(
			[note],
			async ({ message }) => {
				await frappe.call({
					method: `${SP_QR_QUEUE}.ask_missing_data`,
					args: { case: name, message },
					freeze: true,
				});
				frappe.show_alert({ message: __("The requester was asked"), indicator: "green" });
			},
			__("Ask for Missing Data"),
			__("Send")
		);
	}

	async ask_site_survey(name) {
		const { message: count } = await frappe.call({
			method: `${SP_QR_QUEUE}.ask_site_survey`,
			args: { case: name },
			freeze: true,
		});
		frappe.show_alert({ message: __("{0} installation manager(s) asked", [count]), indicator: "green" });
	}

	pill(text, colour) {
		return $(`<span class="indicator-pill ${colour}"></span>`).text(__(text));
	}

	small($cell, text, ltr) {
		if (!text) return;
		const $text = $(`<bdi></bdi>`).text(text);
		if (ltr) $text.attr("dir", "ltr");
		$(`<div class="sp-qr-step"></div>`).append($text).appendTo($cell);
	}

	// the last thing that happened with the customer (Eng. Mohamed, 27-12-2026); all of it is in the file
	last_said({ when, result, note, voice }) {
		const short = note.length > SP_QR_SAID ? `${note.slice(0, SP_QR_SAID)}…` : note;
		return $(`<div class="sp-qr-step"></div>`)
			.attr("title", note)
			.append(
				`${voice ? "🎤" : "📞"} ${frappe.utils.escape_html(__("Last Follow-up"))} `,
				$(`<bdi dir="ltr"></bdi>`).text(frappe.datetime.str_to_user(when.split(" ")[0])),
				": ",
				$("<b></b>").text(result),
				short ? $("<div></div>").append($("<bdi></bdi>").text(short)) : ""
			);
	}

	// who opened the request, who made the quote and who follows it up, a line each (Eng. Mohamed, 26-12-2026)
	people(lines) {
		const $people = $(`<div class="sp-qr-dates"></div>`);
		lines.forEach(([label, name]) => {
			if (!name) return;
			$("<div></div>")
				.append($("<span></span>").text(`${__(label)}: `), $("<bdi></bdi>").text(name))
				.appendTo($people);
		});
		return $people;
	}

	quotes_table(quotes) {
		const heads = ["Customer", "Dates", "Kind of Station", "Quote Total", "Status", "Who Did What", "Customer's File"];
		const $table = this.table(heads);
		quotes.forEach((q) => {
			const $tr = $(`<tr class="sp-qr-row"></tr>`).appendTo($table.find("tbody"));
			const $open = $(`<a href="#"></a>`)
				.text(q.customer || q.name)
				.on("click", (e) => e.preventDefault());
			this.cell($tr).append(q.now && q.now.late ? "🚩 " : "", $("<b></b>").append($open));
			this.cell($tr).append(this.dates(q.events, SP_QR_DATES));
			const $kind = this.cell($tr, q.system);
			if (q.size) $(`<div class="sp-qr-step"></div>`).append($(`<bdi dir="ltr"></bdi>`).text(q.size)).appendTo($kind);
			this.cell($tr, format_currency(q.total), true);
			const $status = this.cell($tr).append(
				this.status(q),
				q.closing === "Lost" || (q.status === "Draft" && !q.agreed) ? "" : $(`<div class="sp-qr-step"></div>`).text(__(SP_QR_STEPS[q.step]))
			);
			if (q.ended && !q.closing) this.small($status, q.ended);
			if (q.said) this.last_said(q.said).appendTo($status);
			if (q.now && q.now.late) $(`<div class="sp-qr-late"></div>`).append(this.now_text(q.now)).appendTo($status);
			this.cell($tr).append(
				this.people([
					["Request Opened By", q.opener],
					["Quote Made By", q.creator],
					["Followed Up By", q.owner],
				])
			);
			this.found_by($tr, this.quote_marks(q), q.customer, q.name, q.mobile, q.system, q.size, q.opener, q.creator, q.owner);
			const $actions = $(`<div class="sp-qr-actions"></div>`).appendTo(this.cell($tr));
			const button = (text, kind) =>
				$(`<button type="button" class="btn btn-sm ${kind}"></button>`).text(text).appendTo($actions);
			const send = (already) => (e) => {
				e.stopPropagation(); // not the row's own click
				sp.sales.send_quote(q.name, 0, () => this.again(), already);
			};
			if (q.can_send) button(`📤 ${__("Send to Customer")}`, "btn-primary").on("click", send(false));
			if (q.can_mark_sent) button(`✔ ${__("Sent to the Customer")}`, "btn-default").on("click", send(true));
			if (q.can_deposit || q.deposit) {
				button(this.deposit_label(q), "btn-primary").on("click", (e) => {
					e.stopPropagation();
					this.deposit(q, () => this.again());
				});
			}
			button(`📁 ${__("Customer's File")}`, "btn-default"); // the row opens it
			$tr.on("click", () => frappe.set_route(SP_QR, SP_QR_QUOTE, q.name));
		});
		return $table;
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

	// the days of a quote in their order, a line each; `most`: how many lines, the last day always one
	dates(events, most) {
		const $dates = $(`<div class="sp-qr-dates"></div>`);
		const hidden = most && events.length > most ? events.length - most + 1 : 0;
		const lines = hidden ? [...events.slice(0, most - 2), null, ...events.slice(-1)] : events; // sp-allow-number: the last day and the line of those left out
		lines.forEach((e) => {
			if (!e) return $(`<div class="text-muted"></div>`).text(__("{0} more dates", [hidden])).appendTo($dates);
			$("<div></div>")
				.append(
					$("<span></span>").text(`${this.event_name(e)}: `),
					$(`<bdi dir="ltr"></bdi>`).text(frappe.datetime.str_to_user(e.date))
				)
				.appendTo($dates);
		});
		return $dates;
	}

	event_name(e) {
		if (e.event === "Quote" && e.number > 1) return __("Version {0} of the Quote", [e.number]);
		if (e.event === "Ready" && e.number > 1) return __("Version {0} Finished On", [e.number]);
		if (e.event === "Sent" && e.number > 1) return __("Version {0} Sent On", [e.number]);
		if (e.event === "Change") return __("Change No. {0} in Execution", [e.number]);
		if (e.event !== "Follow-up") return __(SP_QR_EVENTS[e.event]);
		return SP_QR_FOLLOW_UPS[e.number - 1] ? __(SP_QR_FOLLOW_UPS[e.number - 1]) : __("Follow-up No. {0}", [e.number]);
	}

	status(q) {
		const closed = { Accepted: ["Quote Accepted", "green"], Won: ["Quote Accepted", "green"], Lost: ["Refused", "red"] }[q.closing];
		if (closed) return $(`<span class="indicator-pill ${closed[1]}"></span>`).text(__(closed[0]));
		if (q.status === "Draft" && !q.agreed) {
			// «draft» said nothing of where it is (Eng. Mohamed, 26-12-2026)
			if (q.step === "To Send") return this.pill("Ready to Send", "blue");
			return this.pill(SP_QR_STEPS[q.step] || "Not sent yet", "orange");
		}
		const text = q.agreed ? __("Agreed Quote") : __(q.status || "");
		const colour = q.agreed ? "green" : SP_QR_COLOURS[q.status] || "gray";
		return $(`<span class="indicator-pill ${colour}"></span>`).text(text);
	}

	// --- a quote ---------------------------------------------------------------------------------

	async show_quote(name) {
		this.page.clear_inner_toolbar();
		this.$body.empty();
		const q = await this.get(SP_QR_QUOTE, { name });
		if (!q) return;
		this.page.set_title(`${__("Customer's File")}: ${q.customer || q.name}`);
		const again = () => this.show_quote(name);
		const button = (label, press) => this.page.add_inner_button(label, press);
		button(__("Back"), () => frappe.set_route(SP_QR, ...(this.from ? [this.from] : [])));
		button(__("Open the Quote"), () => frappe.set_route("Form", "Quotation", q.name));
		if (q.can_add) button(__("Add Files"), () => this.add_files(q.name));
		if (q.folder) {
			button(__("The Folder in the Database"), () => {
				frappe.route_options = { section: q.folder };
				frappe.set_route("sp-library");
			});
		}
		// what each step of the way does when it is pressed: the step the quote is at, and those open to it
		const press = (this.presses = {});
		if (q.can_finish) {
			press.made = () => this.ask(__("Say the quote is done? Whoever follows the customer up is told to go on with it."), "finish", q);
			button(__("The Quote Is Done"), press.made);
		}
		if (q.can_send) {
			button(`📤 ${__("Send to Customer")}`, () => sp.sales.send_quote(q.name, 0, again)).addClass("btn-primary");
		}
		if (q.can_mark_sent) {
			press.sent = () => this.ask_sent(q, again);
			button(`✔ ${__("Sent to the Customer")}`, () => sp.sales.send_quote(q.name, 0, again, true));
		}
		if (q.can_deposit || q.deposit) {
			press.closed = () => this.deposit(q, again); // «accepted, waiting for the deposit»
			button(this.deposit_label(q), press.closed).addClass("btn-primary");
		}
		if (q.project && q.project.can_pay) {
			button(`💰 ${__("Record Payment")}`, () => smart_power.record_payment_dialog({ station: q.project.station }, again)).addClass("btn-primary");
		}
		if (q.can_ask) button(__("What Does It Need?"), () => this.ask_for(q.case));
		if (q.can_follow) {
			press.followed = () => sp.sales.log_call_dialog(q.case, again);
			button(__("Log a Follow-up"), press.followed);
		}
		if (q.can_change) {
			button(__("The Customer Wants a Change"), () => this.ask_change(q, again));
		}
		if (q.can_version) button(__("Make the Changed Version"), () => this.new_version(q));
		if (q.project && (frappe.boot.page_info || {})["sp-projects"]) {
			button(`🏗 ${__("The Project's Screen")}`, () => frappe.set_route("sp-projects", "project", q.project.station));
		}
		if (q.project && q.project.can_change) {
			button(__("Change in Execution"), () => frappe.new_doc("SP Change Order", { station: q.project.station }));
		}
		this.request_buttons(q, again, button);
		if (q.can_close) {
			press.closed = () => this.close_quote(q, again);
			button(__("Close the Quote"), press.closed);
		}
		if (q.can_reopen) button(__("Open It Again"), () => this.ask(__("Open this closed quote again?"), "reopen", q));
		this.$body.empty();
		this.draw_way(q);
		this.draw_facts(q);
		this.draw_request(q);
		this.draw_followups(q);
		if (q.project) this.draw_changes(q.project);
		this.heading(__("Dates"));
		this.$body.append(this.dates(q.events));
		this.heading(__("The Files: the price analysis, the quotes and the photos"));
		this.draw_files(q.files);
		this.heading(__("All the Quotes Made for the Customer"));
		this.draw_versions(q);
		// just uploaded: the customer may have it already
		if (sp.outside_quote.just_saved === q.name) {
			sp.outside_quote.just_saved = null;
			if (q.can_mark_sent) this.ask_sent(q, again);
		}
	}

	// --- a request with no quote yet: the customer's file all the same (Eng. Mohamed, 28-12-2026) ---

	async show_case(name) {
		this.page.clear_inner_toolbar();
		this.$body.empty();
		const q = await this.get("case_file", { case: name }, SP_QR_FILE);
		if (!q) return;
		if (q.quote) {
			// its quote is made: the way back is to the list, not to here
			frappe.route_flags.replace_route = true;
			return frappe.set_route(SP_QR, SP_QR_QUOTE, q.quote);
		}
		this.presses = {};
		this.page.set_title(`${__("Customer's File")}: ${q.customer}`);
		const again = () => this.show_case(name);
		this.again = again;
		const button = (label, press) => this.page.add_inner_button(label, press);
		button(__("Back"), () => frappe.set_route(SP_QR, ...(this.from ? [this.from] : [])));
		if (q.can_act) button(__("Start the Quote"), () => this.start_quote(name)).addClass("btn-primary");
		if (q.can_take) button(__("Take"), () => this.take(name));
		if (q.can_act) button(__("What Does It Need?"), () => this.ask_for(name, q.request.missing_fields));
		if (q.can_follow) button(__("Log a Follow-up"), () => sp.sales.log_call_dialog(name, again));
		if (q.can_add) button(__("Add Files"), () => this.add_request_files(name, again));
		if (q.folder) {
			button(__("The Folder in the Database"), () => {
				frappe.route_options = { section: q.folder };
				frappe.set_route("sp-library");
			});
		}
		this.request_buttons(q, again, button);
		$(`<div class="sp-qr-now mt-3"></div>`)
			.toggleClass("late", q.late)
			.text(`${q.late ? "🚩 " : ""}${q.status === "Lost" ? __("Refused") : __(q.creator ? "The quote is being made" : "Nobody took it yet")}`)
			.appendTo(this.$body);
		const $facts = $(`<div class="sp-qr-facts"></div>`).appendTo(this.$body);
		this.fact($facts, "Request Opened On", frappe.datetime.str_to_user(q.opened));
		this.fact($facts, "Due On", q.due && frappe.datetime.str_to_user(q.due));
		this.fact($facts, "Request Opened By", q.opener);
		this.fact($facts, "Quote Made By", q.creator || __("Not made yet"));
		this.fact($facts, "Followed Up By", q.owner);
		this.draw_request(q);
		this.draw_followups(q);
		this.heading(__("The Files: the price analysis, the quotes and the photos"));
		this.draw_files(q.files);
	}

	// what is done on the customer's request, with a quote or before it
	request_buttons(q, again, button) {
		if (q.can_edit) button(__("Change the Request's Data"), () => this.edit_request(q.case, again));
		if (q.to_contract) button(__("Make Contract"), () => sp.sales.make_contract(q.case, q.to_contract));
		if (q.can_reassign) {
			button(__("Who Works on It"), () =>
				this.choose(__("Who Works on It"), [
					[__("Change Who Is Responsible"), () => sp.sales.reassign(q.case, again)],
					[__("Who Follows Up with Them"), () => this.pick_followers(q.case, again)],
				])
			);
		}
		// it is the colleague's then: back to the list
		if (q.can_hand_over) button(__("Hand Over the Follow-up"), () => sp.sales.hand_over(q.case, () => frappe.set_route(SP_QR)));
	}

	draw_request({ request, system, can_edit }) {
		if (!request) return;
		this.heading(__("The Request's Data"));
		const $facts = $(`<div class="sp-qr-facts"></div>`).appendTo(this.$body);
		this.fact($facts, "Mobile", request.mobile, true);
		if (!system) this.fact($facts, "Kind of Station", request.system); // a quote says it above
		request.key_data.forEach((line) => $("<div></div>").append($("<bdi></bdi>").text(line)).appendTo($facts));
		this.fact($facts, "Location", request.location);
		this.fact($facts, "Payment Method", request.payment);
		this.fact($facts, "Indicative Price", request.indicative && format_currency(request.indicative));
		if (request.survey === "Done") this.pill("Site Survey Done", "green").appendTo($facts);
		else if (request.site_visit_needed || request.survey) this.pill("Site Visit Needed", "orange").appendTo($facts);
		// what is missing matters until the quote is sent
		if (can_edit && request.missing_fields.length) {
			const $missing = $(`<div class="sp-qr-missing mt-2"></div>`).text(`${__("Missing Fields")}: `).appendTo(this.$body);
			request.missing_fields.forEach((m) => $(`<span class="indicator-pill red"></span>`).text(m).appendTo($missing));
		}
		if (request.notes) {
			$(`<div class="mt-2" style="white-space: pre-wrap"></div>`)
				.append($("<b></b>").text(`${__("Request Notes")}: `), $("<bdi></bdi>").text(request.notes))
				.appendTo(this.$body);
		}
	}

	fact($facts, label, value, ltr) {
		if (!value) return;
		const $value = $("<bdi></bdi>").text(value);
		if (ltr) $value.attr("dir", "ltr");
		$("<div></div>")
			.append($("<span></span>").text(`${__(label)}: `), $("<b></b>").append($value))
			.appendTo($facts);
	}

	async edit_request(name, again) {
		const { message: now } = await frappe.call({
			method: `${SP_QR_FILE}.request_form`,
			args: { case: name },
			freeze: true,
		});
		// the request's own fields apart from the answers, whose names the admin chooses
		const own = (fieldname) => `request__${fieldname}`;
		const plain = [
			["location_text", { fieldtype: "Data", label: __("Location") }],
			[
				"payment_method",
				{
					fieldtype: "Link",
					options: "SP List Value",
					label: __("Payment Method"),
					get_query: () => ({ filters: { list_name: "Financing Type", is_active: 1 } }),
				},
			],
			["site_visit_needed", { fieldtype: "Check", label: __("Site Visit Needed") }],
			["request_notes", { fieldtype: "Small Text", label: __("Request Notes") }],
		];
		const dialog = new frappe.ui.Dialog({
			title: __("Change the Request's Data"),
			fields: [
				...sp.sales
					.request_fields(now.fields, now.loads)
					.map((f) => (f.fieldname in now.details ? { ...f, default: now.details[f.fieldname] } : f)),
				{ fieldtype: "Section Break" },
				...plain.map(([key, field]) => ({ ...field, fieldname: own(key), default: now[key] })),
			],
			primary_action_label: __("Save"),
			primary_action: async (values) => {
				const request = { loads: values.loads || [], details: {} };
				plain.forEach(([key]) => (request[key] = values[own(key)]));
				now.fields.forEach((f) => (request.details[f.fieldname] = values[f.fieldname]));
				await frappe.call({
					method: `${SP_QR_FILE}.save_request`,
					args: { case: name, request: JSON.stringify(request) },
					freeze: true,
				});
				dialog.hide();
				again();
			},
		});
		dialog.show();
	}

	// the colleagues who follow the customer up with the follow-up owner, in the order picked
	async pick_followers(name, again) {
		const { message: now } = await frappe.call({ method: `${SP_QR_FILE}.co_followers`, args: { case: name }, freeze: true });
		const dialog = new frappe.ui.Dialog({
			title: __("Who Follows Up with Them"),
			fields: [
				{
					fieldname: "users",
					fieldtype: "MultiSelectList",
					label: __("Co-followers"),
					default: now.users,
					get_data: () => now.team.map((u) => ({ value: u.name, label: u.full_name || u.name, description: "" })),
				},
			],
			primary_action_label: __("Save"),
			primary_action: async ({ users }) => {
				await frappe.call({
					method: `${SP_QR_FILE}.set_co_followers`,
					args: { case: name, users: JSON.stringify(users || []) },
					freeze: true,
				});
				dialog.hide();
				again();
			},
		});
		dialog.show();
	}

	add_request_files(name, again) {
		new frappe.ui.FileUploader({
			doctype: "SP Case",
			docname: name,
			allow_multiple: true,
			make_attachments_public: false,
			on_success: again,
		});
	}

	// the accepted quote's deposit: recorded, then confirmed by the admin, which makes its project
	// (Eng. Mohamed, 28-12-2026)
	deposit_label(q) {
		return `💰 ${q.deposit ? __("Review and Confirm the Deposit") : __("Record Deposit")}`;
	}

	deposit(q, again) {
		if (q.deposit) return frappe.set_route("Form", "SP Customer Payment", q.deposit);
		return smart_power.record_payment_dialog({ case_name: q.case, is_deposit: true }, again);
	}

	// it went from the user's own WhatsApp before, or it goes now (Eng. Mohamed, 26-12-2026)
	ask_sent(q, again) {
		this.choose(__("Does the customer have this quote already?"), [
			[`✔ ${__("Yes, it was sent to the customer")}`, () => sp.sales.send_quote(q.name, 0, again, true)],
			[`📤 ${__("Not yet, send it now")}`, () => sp.sales.send_quote(q.name, 0, again)],
		]);
	}

	ask(question, method, q) {
		frappe.confirm(question, async () => {
			await frappe.call({ method: `${SP_QR_API}.${method}`, args: { name: q.name }, freeze: true });
			this.show_quote(q.name);
		});
	}

	// after the sending the quote goes round again: changed, sent, followed up
	ask_change(q, again) {
		const fields = [
			{ fieldname: "note", fieldtype: "Small Text", label: __("What does the customer want changed?"), reqd: 1 },
		];
		if (q.closing) {
			const text = __("The quote is open again, and the agreed one is marked again after the change.");
			fields.push({ fieldtype: "HTML", options: `<p class="text-muted">${frappe.utils.escape_html(text)}</p>` });
		}
		frappe.prompt(
			fields,
			async ({ note }) => {
				await frappe.call({ method: `${SP_QR_API}.ask_change`, args: { name: q.name, note }, freeze: true });
				again();
			},
			__("The Customer Wants a Change"),
			__("Save")
		);
	}

	// the next version: a copy on the system to change, or a sheet made outside
	new_version(q) {
		const copy = async () => {
			const { message } = await frappe.call({
				method: "smart_power.sp_sales.quotation.new_version",
				args: { quotation: q.name },
				freeze: true,
			});
			frappe.set_route("Form", "Quotation", message);
		};
		if (!sp.outside_quote.allowed()) return copy();
		this.choose(__("Make the Changed Version"), [
			[`📝 ${__("A copy of the quote, to change here")}`, copy],
			[`📊 ${__("Upload the changed sheet and PDF")}`, () => sp.outside_quote.open()],
		]);
	}

	choose(title, ways) {
		const dialog = new frappe.ui.Dialog({ title, fields: [{ fieldtype: "HTML", fieldname: "ways" }] });
		const $ways = $(`<div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px;"></div>`);
		ways.forEach(([text, press]) =>
			$(`<button type="button" class="btn btn-default" style="padding: 14px; white-space: normal;"></button>`)
				.text(text)
				.on("click", () => {
					dialog.hide();
					press();
				})
				.appendTo($ways)
		);
		dialog.fields_dict.ways.$wrapper.empty().append($ways);
		dialog.show();
	}

	// how it ended: accepted goes on to the projects by its deposit, refused keeps its reason
	close_quote(q, again) {
		const accepted = () => {
			if (q.can_accept) return sp.sales.intends_to_proceed(q.case, again, __("The Customer Accepted"));
			frappe.msgprint(__("Whoever follows the customer up or the admin marks the agreed quote first, then you can close it as accepted."));
		};
		this.choose(__("Close the Quote"), [
			[`✅ ${__("The Customer Accepted")}`, accepted],
			[
				`❌ ${__("The Customer Refused or Apologised")}`,
				() => sp.sales.lost_dialog(q.case, "", again, __("Close the Quote")),
			],
		]);
	}

	// made, sent, followed up, closed: what is passed, and the one it is at now
	draw_way(q) {
		const $way = $(`<div class="sp-qr-way"></div>`).appendTo(this.$body);
		const now = q.closing ? null : SP_QR_WAY.find(([part]) => !q.done[part]);
		SP_QR_WAY.forEach(([part, name]) => {
			const label = part === "made" && (q.changing || q.version > 1) ? "Changing the Quote" : name;
			const last = part === "closed" && q.closing;
			const press = (!q.done[part] || last) && this.presses[part];
			const $part = $("<div></div>")
				.toggleClass("done", q.done[part])
				.toggleClass("now", !!now && now[0] === part)
				.toggleClass("refused", q.closing === "Lost" && part === "closed")
				.text(`${q.done[part] ? (last && q.closing === "Lost" ? "✖ " : "✔ ") : ""}${__(last ? SP_QR_STEPS[q.closing] : label)}`)
				.appendTo($way);
			if (press) {
				$part
					.addClass("press")
					.attr({ role: "button", tabindex: 0 })
					.on("click", press)
					.on("keydown", (e) => e.key === "Enter" && press());
			}
		});
		if (q.can_deposit || q.deposit_waits) this.draw_deposit(q);
		if (q.now) {
			$(`<div class="sp-qr-now"></div>`)
				.toggleClass("late", q.now.late)
				.append(this.now_text(q.now))
				.appendTo(this.$body);
		}
		if (q.refused) {
			$(`<div class="mb-2"></div>`)
				.append($("<b></b>").text(`${__("Why It Was Refused")}: `))
				.append($("<bdi></bdi>").text([q.refused.reason, q.refused.note].filter(Boolean).join(" - ")))
				.appendTo(this.$body);
		}
	}

	// what takes an accepted quote to the projects, said and pressed in the middle of the file: the button
	// among the others on top was not found (Eng. Mohamed, 28-12-2026)
	draw_deposit(q) {
		const text = q.deposit_waits
			? __("The deposit is recorded, and waits for the admin to confirm it: then the project opens in the projects.")
			: __("The customer accepted. Record the deposit, and when it is confirmed the project opens in the projects.");
		const $box = $(`<div class="sp-qr-deposit"></div>`).append($("<span></span>").text(text)).appendTo(this.$body);
		if (q.receipt_missing) {
			$(`<button type="button" class="btn btn-default"></button>`)
				.text(`📎 ${__("Attach the Receipt")}`)
				.on("click", () => smart_power.attach_receipt(q.deposit, () => this.again()))
				.appendTo($box);
		}
		if (!this.presses.closed) return;
		$(`<button type="button" class="btn btn-primary"></button>`)
			.text(this.deposit_label(q))
			.on("click", this.presses.closed)
			.appendTo($box);
	}

	// the step the customer waits at, on whom, and its day
	now_text(now) {
		const $text = $("<span></span>").text(`${now.late ? "🚩 " : ""}${__("Waiting At")}: ${now.label} - ${now.who}`);
		if (now.due) {
			$text.append(
				` - ${now.late ? __("It Was Due On") : __("Due On")}: `,
				$(`<bdi dir="ltr"></bdi>`).text(frappe.datetime.str_to_user(now.due))
			);
		}
		return $text;
	}

	heading(text) {
		$(`<div class="sp-qr-heading"></div>`).text(text).appendTo(this.$body);
	}

	draw_facts(q) {
		const $facts = $(`<div class="sp-qr-facts mt-3"></div>`).appendTo(this.$body);
		[
			["Quote Total", format_currency(q.total)],
			["Kind of Station", q.system],
			["Size", q.size],
			["Quote", q.name],
			["Request Opened By", q.opener],
			["Quote Made By", q.creator],
			["Followed Up By", q.owner],
		].forEach(([label, value]) => {
			if (!value) return;
			$("<div></div>")
				.append($("<span></span>").text(`${__(label)}: `), $("<b></b>").append($("<bdi></bdi>").text(value)))
				.appendTo($facts);
		});
		$("<div></div>").append(this.status(q)).appendTo($facts);
	}

	// every follow-up, whoever wrote it: all who open the file read them (Eng. Mohamed, 27-12-2026)
	draw_followups(q) {
		if (!q.followups.length && !q.can_follow) return;
		this.heading(__("Follow-ups"));
		if (!q.followups.length) {
			$(`<div class="text-muted"></div>`).text(__("No follow-up yet.")).appendTo(this.$body);
			return;
		}
		const $table = this.table(["Date", "Written By", "Result", "What Was Said", "Next Follow-up"]).appendTo(this.$body);
		q.followups.forEach((f) => {
			const $tr = $("<tr></tr>").appendTo($table.find("tbody"));
			this.cell($tr, frappe.datetime.str_to_user(f.when.split(" ")[0]), true);
			this.cell($tr, f.by);
			$("<b></b>").text(f.result).appendTo(this.cell($tr));
			const $said = this.cell($tr);
			$(`<bdi style="white-space: pre-wrap"></bdi>`).text(f.note).appendTo($said);
			sp.voice.player(f.voice).appendTo($said);
			// the day and the hour, without the seconds
			this.cell($tr, f.next && frappe.datetime.str_to_user(f.next).replace(/(\d+:\d+):\d+/, "$1"), true);
		});
	}

	draw_files(files) {
		if (!files.length) {
			$(`<div class="text-muted"></div>`).text(__("No files on this quote yet.")).appendTo(this.$body);
			return;
		}
		const $table = this.table(["", "File", "Kind", "Date", ""]).appendTo(this.$body);
		files.forEach((f) => {
			const [, sign, type] = SP_QR_TYPES.find(([known]) => known.test(f.type)) || [null, "📄", "File"];
			const $tr = $("<tr></tr>").appendTo($table.find("tbody"));
			// it opens over the page (sp_viewer.js)
			const link = () => $(`<a target="_blank" rel="noopener"></a>`).attr({ href: f.url, "data-title": f.title });
			const $thumb = this.cell($tr).addClass("sp-qr-thumb");
			const $sign = f.url ? link().appendTo($thumb) : $thumb;
			if (f.thumb) $(`<img alt="">`).attr("src", f.thumb).appendTo($sign);
			else $sign.text(sign);
			const $title = this.cell($tr);
			(f.url ? link().appendTo($title) : $title).append($("<bdi></bdi>").text(f.title));
			if (f.agreed) $title.append(" ", this.status(f));
			this.cell($tr, __(type));
			this.cell($tr, frappe.datetime.str_to_user(f.date), true);
			const $open = this.cell($tr);
			if (f.url) link().addClass("btn btn-default btn-xs").text(__("Open", null, "action")).appendTo($open);
		});
	}

	// what was added to the contract and what was taken off it while it is executed
	draw_changes(project) {
		this.heading(__("Changes in Execution"));
		$(`<div class="mb-2"></div>`)
			.append($("<span></span>").text(`${__("The Contract Now")}: `), $("<b></b>").text(format_currency(project.agreed)))
			.appendTo(this.$body);
		if (!project.changes.length) {
			$(`<div class="text-muted"></div>`).text(__("No changes yet.")).appendTo(this.$body);
			return;
		}
		const $table = this.table(["Change", "Date", "Items Added", "Items Removed", "Its Value", "Reason"]).appendTo(this.$body);
		project.changes.forEach((c, i) => {
			const $tr = $(`<tr class="sp-qr-row"></tr>`).appendTo($table.find("tbody"));
			const $name = this.cell($tr, `${i + 1}`);
			if (c.draft) $name.append(" ", $(`<span class="indicator-pill gray"></span>`).text(__("Draft")));
			this.cell($tr, frappe.datetime.str_to_user(c.date), true);
			[1, -1].forEach((sign) => {
				const $lines = this.cell($tr);
				c.lines
					.filter((l) => l.qty * sign > 0)
					.forEach((l) => $("<div></div>").text(`${l.item} (${Math.abs(l.qty)})`).appendTo($lines));
			});
			this.cell($tr, format_currency(c.amount), true);
			this.cell($tr, c.reason);
			$tr.on("click", () => frappe.set_route("Form", "SP Change Order", c.name));
		});
	}

	draw_versions(q) {
		const options = new Set(q.versions.map((v) => v.option)); // more than one option: A1, B1
		const $table = this.table(["Version", "Quote", "Date", "Total", "Status"]).appendTo(this.$body);
		q.versions.forEach((v) => {
			const $tr = $(`<tr class="sp-qr-row"></tr>`).appendTo($table.find("tbody"));
			this.cell($tr, `${options.size > 1 ? v.option || "" : ""}${v.version || ""}`, true);
			this.cell($tr, v.name, true);
			this.cell($tr, frappe.datetime.str_to_user(v.date), true);
			this.cell($tr, format_currency(v.total), true);
			this.cell($tr).append(this.status(v));
			$tr.on("click", () => frappe.set_route("Form", "Quotation", v.name));
		});
	}

	add_files(name) {
		let last = Promise.resolve();
		new frappe.ui.FileUploader({
			allow_multiple: true,
			make_attachments_public: false,
			// one after the other: the first may make the customer's folder
			on_success: (file) => {
				last = last
					.then(() =>
						frappe.call({
							method: `${SP_QR_API}.add_files`,
							args: { name, file_urls: JSON.stringify([file.file_url]) },
						})
					)
					.then(() => {
						frappe.show_alert({ message: __("Uploaded: {0}", [file.file_name]), indicator: "green" });
						if (frappe.get_route()[2] === name) this.show_quote(name); // sp-allow-number: the route's quote
					})
					.catch(() => {}); // the server's message is shown already
			},
		});
	}
}
