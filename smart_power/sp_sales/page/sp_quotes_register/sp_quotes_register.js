// «سجل العروض» (Quotes Register, Eng. Mohamed, 24-12-2026): the quotes by the year and the month they
// were opened in, the newest first. The years on top, the months of the year under each other, each
// opening on its quotes; a quote opens on its files: the price analysis sheet, the photos, the PDFs.
// The rules and who sees which file are on the server (smart_power.sp_sales.quotes_register).
//
//     sp-quotes-register                 the last year
//     sp-quotes-register/<year>          a year
//     sp-quotes-register/quote/<name>    a quote
const SP_QR = "sp-quotes-register";
const SP_QR_API = "smart_power.sp_sales.quotes_register";
const SP_QR_QUOTE = "quote";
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
	"Needs repricing": "orange",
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
const SP_QR_EVENTS = {
	Request: "Request Opened On",
	Quote: "Quote Date",
	Sent: "Quote Sent On",
	Won: "Contracted On",
	Lost: "Lost On",
};
const SP_QR_FOLLOW_UPS = ["First Follow-up", "Second Follow-up", "Third Follow-up", "Fourth Follow-up", "Fifth Follow-up"];

frappe.pages[SP_QR].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Quotes Register"), single_column: true });
	wrapper.sp_quotes_register = new SPQuotesRegister(page);
};

frappe.pages[SP_QR].on_page_show = function (wrapper) {
	wrapper.sp_quotes_register && wrapper.sp_quotes_register.show();
};

class SPQuotesRegister {
	constructor(page) {
		this.page = page;
		this.search = "";
		this.folded = {}; // the months the user opened or closed, kept while the page is open
		$(`<style>
			.sp-qr-years { display: flex; flex-wrap: wrap; gap: 8px; margin: 12px 0; }
			.sp-qr-years .btn { font-weight: bold; }
			.sp-qr-years .btn.btn-default.active { background: #1f4678; color: #fff; }
			.sp-qr-month { border: 1px solid var(--border-color); border-radius: 8px; margin-bottom: 10px; overflow-x: auto; }
			.sp-qr-month-head { display: flex; align-items: center; gap: 10px; width: 100%; border: 0; padding: 12px 16px;
				font-weight: bold; color: #1f4678; background: var(--subtle-fg); border-inline-start: 4px solid #f2a23a; }
			.sp-qr-month-head .sp-qr-count { margin-inline-start: auto; color: var(--text-muted); font-size: 12px; }
			.sp-qr table { margin: 0; }
			.sp-qr table th { white-space: nowrap; }
			.sp-qr table td { vertical-align: middle; }
			.sp-qr-row { cursor: pointer; }
			.sp-qr-dates { white-space: nowrap; font-size: 12px; line-height: 1.7; } /* sp-allow-number: the space between two lines */
			.sp-qr-dates span { color: var(--text-muted); }
			.sp-qr-dates bdi { font-weight: bold; }
			.sp-qr-heading { font-weight: bold; color: #1f4678; margin: 20px 0 8px; }
			.sp-qr-facts { display: flex; flex-wrap: wrap; gap: 8px 28px; }
			.sp-qr-facts span { color: var(--text-muted); }
			.sp-qr-thumb { width: 72px; text-align: center; font-size: 26px; }
			.sp-qr-thumb img { width: 64px; height: 48px; object-fit: cover; border-radius: 4px; }
		</style>`).appendTo(page.main);
		this.$body = $(`<div class="sp-qr"></div>`).appendTo(page.main);
	}

	show() {
		const [, first, second] = frappe.get_route();
		if (first === SP_QR_QUOTE && second) return this.show_quote(second);
		return this.show_year(first);
	}

	async get(method, args) {
		// only the last screen asked for is drawn: an answer that comes late is left
		const asked = (this.asked = {});
		const { message } = await frappe.call({ method: `${SP_QR_API}.${method}`, args });
		return asked === this.asked ? message : null;
	}

	// --- the years and the months ----------------------------------------------------------------

	async show_year(year) {
		this.page.clear_inner_toolbar();
		this.page.set_title(__("Quotes Register"));
		if (sp.outside_quote.allowed()) {
			this.page.add_inner_button(__("Add a Quote Made Outside"), () => sp.outside_quote.open());
		}
		this.page.add_inner_button(__("List with Filters"), () =>
			frappe.set_route("List", "Quotation", "List", { sp_is_latest: 1 })
		);
		this.$body.empty();
		const $search = $(`<input type="search" class="form-control">`)
			.attr("placeholder", __("Search all the years: the customer, the mobile or the quote's number"))
			.val(this.search)
			.appendTo(this.$body);
		const $list = $("<div></div>").appendTo(this.$body);
		const load = async () => {
			const data = await this.get("register", { year: cint(year) || null, search: this.search });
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
		if (!data.months.length) {
			$(`<div class="text-muted p-4"></div>`).text(__("No quotes here.")).appendTo($list);
			return;
		}
		if (!this.search) {
			const $years = $(`<div class="sp-qr-years"></div>`).appendTo($list);
			data.years.forEach((y) =>
				$(`<button type="button" class="btn btn-default"></button>`)
					.toggleClass("active", y.year === data.year)
					.text(`${y.year} (${y.count})`)
					.on("click", () => frappe.set_route(SP_QR, String(y.year)))
					.appendTo($years)
			);
		}
		data.months.forEach((m, i) => this.draw_month($list, m, !!this.search || i === 0));
	}

	draw_month($list, m, open_first) {
		const key = `${m.year}-${m.month}`;
		const open = this.search ? true : this.folded[key] ?? open_first;
		const $month = $(`<div class="sp-qr-month"></div>`).appendTo($list);
		const $head = $(`<button type="button" class="sp-qr-month-head"></button>`).appendTo($month);
		const $sign = $("<span></span>").appendTo($head);
		$("<span></span>").text(`${__(SP_QR_MONTHS[m.month - 1])} ${m.year}`).appendTo($head);
		$(`<span class="sp-qr-count"></span>`).text(__("Quotes: {0}", [m.quotes.length])).appendTo($head);
		const $table = this.quotes_table(m.quotes).appendTo($month);
		const fold = (shown) => {
			$sign.text(shown ? "▾" : "◂");
			$head.attr("aria-expanded", String(shown));
			$table.toggle(shown);
		};
		fold(open);
		$head.on("click", () => {
			this.folded[key] = $head.attr("aria-expanded") !== "true";
			fold(this.folded[key]);
		});
	}

	quotes_table(quotes) {
		const heads = [
			"Customer",
			"Dates",
			"System",
			"Size",
			"Quote Total",
			"Status",
			"Follow-up Owner",
			"Quote",
		];
		const $table = this.table(heads);
		quotes.forEach((q) => {
			const $tr = $(`<tr class="sp-qr-row"></tr>`).appendTo($table.find("tbody"));
			const $open = $(`<a href="#"></a>`)
				.text(q.customer || q.name)
				.on("click", (e) => e.preventDefault());
			this.cell($tr).append($("<b></b>").append($open));
			this.cell($tr).append(this.dates(q.events, SP_QR_DATES));
			this.cell($tr, q.system);
			this.cell($tr, q.size, true);
			this.cell($tr, format_currency(q.total), true);
			this.cell($tr).append(this.status(q));
			this.cell($tr, q.owner);
			this.cell($tr, q.name, true);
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
		if (e.event !== "Follow-up") return __(SP_QR_EVENTS[e.event]);
		return SP_QR_FOLLOW_UPS[e.number - 1] ? __(SP_QR_FOLLOW_UPS[e.number - 1]) : __("Follow-up No. {0}", [e.number]);
	}

	status(q) {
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
		this.page.set_title(`${q.customer || ""} - ${q.name}`);
		this.page.add_inner_button(__("Back"), () => frappe.set_route(SP_QR, q.opened.split("-")[0]));
		this.page.add_inner_button(__("Open the Quote"), () => frappe.set_route("Form", "Quotation", q.name));
		if (q.folder) {
			this.page.add_inner_button(__("Customer's File"), () => {
				frappe.route_options = { section: q.folder };
				frappe.set_route("sp-library");
			});
		}
		if (q.can_add) this.page.add_inner_button(__("Add Files"), () => this.add_files(q.name));
		this.$body.empty();
		this.draw_facts(q);
		this.heading(__("Dates"));
		this.$body.append(this.dates(q.events));
		this.heading(__("The Quote's Files"));
		this.draw_files(q.files);
		if (q.versions.length > 1) {
			this.heading(__("Quote Versions"));
			this.draw_versions(q);
		}
	}

	heading(text) {
		$(`<div class="sp-qr-heading"></div>`).text(text).appendTo(this.$body);
	}

	draw_facts(q) {
		const $facts = $(`<div class="sp-qr-facts mt-3"></div>`).appendTo(this.$body);
		[
			["Quote Total", format_currency(q.total)],
			["System", q.system],
			["Size", q.size],
			["Quote Creator", q.creator],
			["Follow-up Owner", q.owner],
		].forEach(([label, value]) => {
			if (!value) return;
			$("<div></div>")
				.append($("<span></span>").text(`${__(label)}: `), $("<b></b>").append($("<bdi></bdi>").text(value)))
				.appendTo($facts);
		});
		$("<div></div>").append(this.status(q)).appendTo($facts);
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
			const link = () => $(`<a target="_blank" rel="noopener"></a>`).attr("href", f.url);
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

	draw_versions(q) {
		const $table = this.table(["Version", "Quote", "Date", "Total", "Status"]).appendTo(this.$body);
		q.versions.forEach((v) => {
			const $tr = $(`<tr class="sp-qr-row"></tr>`).appendTo($table.find("tbody"));
			this.cell($tr, String(v.version || ""), true);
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
