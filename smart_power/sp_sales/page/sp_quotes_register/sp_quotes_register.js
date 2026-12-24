// «سجل العروض» (Quotes Register, Eng. Mohamed, 24-12-2026): the open quotes first; then the quotes of
// each year by the month they were opened in, the newest first, the closed ones too. A quote opens on
// the customer's file: its steps, the price analysis sheet, the quotes, the photos, whatever was
// uploaded. It is done, followed up and closed from there. The rules and who sees which file are on
// the server (smart_power.sp_sales.quotes_register).
//
//     sp-quotes-register                 the open quotes
//     sp-quotes-register/<year>          a year, with the closed ones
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
			.sp-qr table td .btn { white-space: nowrap; }
			.sp-qr-row { cursor: pointer; }
			.sp-qr-dates { white-space: nowrap; font-size: 12px; line-height: 1.7; } /* sp-allow-number: the space between two lines */
			.sp-qr-dates span { color: var(--text-muted); }
			.sp-qr-dates bdi { font-weight: bold; }
			.sp-qr-years .sp-qr-open { border: 2px solid #f2a23a; }
			.sp-qr-late { color: #c0392b; font-size: 12px; font-weight: bold; margin-top: 4px; }
			.sp-qr-now { padding: 10px 14px; border-radius: 8px; border: 1px solid var(--border-color); margin-bottom: 12px; }
			.sp-qr-now.late { border: 2px solid #c0392b; color: #c0392b; font-weight: bold; }
			.sp-qr-step { color: var(--text-muted); font-size: 12px; margin-top: 4px; }
			.sp-qr-way { display: flex; flex-wrap: wrap; gap: 8px; margin: 16px 0; }
			.sp-qr-way div { flex: 1; min-width: 140px; text-align: center; padding: 10px; border-radius: 8px; font-weight: bold;
				border: 1px solid var(--border-color); color: var(--text-muted); }
			.sp-qr-way .done { background: #1f4678; color: #fff; }
			.sp-qr-way .now { border: 2px solid #f2a23a; color: #1f4678; }
			.sp-qr-way .refused { background: #c0392b; color: #fff; }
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
		if (!this.search) {
			const $years = $(`<div class="sp-qr-years"></div>`).appendTo($list);
			const tab = (text, active, ...route) =>
				$(`<button type="button" class="btn btn-default"></button>`)
					.toggleClass("active", active)
					.text(text)
					.on("click", () => frappe.set_route(SP_QR, ...route))
					.appendTo($years);
			tab(`${__("Open Quotes")} (${data.open})`, !data.year).addClass("sp-qr-open");
			data.years.forEach((y) => tab(`${y.year} (${y.count})`, y.year === data.year, String(y.year)));
		}
		if (!data.months.length) {
			$(`<div class="text-muted p-4"></div>`).text(__("No quotes here.")).appendTo($list);
			return;
		}
		// the open quotes are all in sight; a year opens on its last month
		data.months.forEach((m, i) => this.draw_month($list, m, !!this.search || !data.year || i === 0, data.year));
	}

	draw_month($list, m, open_first, year) {
		const key = `${year || "open"}-${m.year}-${m.month}`;
		const open = this.search ? true : this.folded[key] ?? open_first;
		const $month = $(`<div class="sp-qr-month"></div>`).appendTo($list);
		const $head = $(`<button type="button" class="sp-qr-month-head"></button>`).appendTo($month);
		const $sign = $("<span></span>").appendTo($head);
		$("<span></span>").text(`${__(SP_QR_MONTHS[m.month - 1])} ${m.year}`).appendTo($head);
		const late = m.quotes.filter((q) => q.now && q.now.late).length;
		$(`<span class="sp-qr-count"></span>`).text(`${late ? `🚩 ${__("Late: {0}", [late])} · ` : ""}${__("Quotes: {0}", [m.quotes.length])}`).appendTo($head);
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
		const heads = ["Customer", "Dates", "Kind of Station", "Quote Total", "Status", "Follow-up Owner", "Customer's File"];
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
				q.closing === "Lost" ? "" : $(`<div class="sp-qr-step"></div>`).text(__(SP_QR_STEPS[q.step]))
			);
			if (q.now && q.now.late) $(`<div class="sp-qr-late"></div>`).append(this.now_text(q.now)).appendTo($status);
			this.cell($tr, q.owner);
			$(`<button type="button" class="btn btn-default btn-sm"></button>`)
				.text(`📁 ${__("Customer's File")}`)
				.appendTo(this.cell($tr));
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
		button(__("Back"), () => (q.closing ? frappe.set_route(SP_QR, q.opened.split("-")[0]) : frappe.set_route(SP_QR)));
		button(__("Open the Quote"), () => frappe.set_route("Form", "Quotation", q.name));
		if (q.can_add) button(__("Add Files"), () => this.add_files(q.name));
		if (q.folder) {
			button(__("The Folder in the Database"), () => {
				frappe.route_options = { section: q.folder };
				frappe.set_route("sp-library");
			});
		}
		if (q.can_finish) {
			button(__("The Quote Is Done"), () => this.ask(__("Say the quote is done? Whoever follows the customer up is told to go on with it."), "finish", q));
		}
		if (q.can_follow && frappe.model.can_create("SP Call Log")) {
			button(__("Log a Follow-up"), () => sp.sales.log_call_dialog(q.case, again));
		}
		if (q.can_change && frappe.model.can_create("SP Call Log")) {
			button(__("The Customer Wants a Change"), () => this.ask_change(q, again));
		}
		if (q.can_version) button(__("Make the Changed Version"), () => this.new_version(q));
		if (q.project && q.project.can_change) {
			button(__("Change in Execution"), () => frappe.new_doc("SP Change Order", { station: q.project.station }));
		}
		if (q.can_close) button(__("Close the Quote"), () => this.close_quote(q, again));
		if (q.can_reopen) button(__("Open It Again"), () => this.ask(__("Open this closed quote again?"), "reopen", q));
		this.$body.empty();
		this.draw_way(q);
		this.draw_facts(q);
		if (q.project) this.draw_changes(q.project);
		this.heading(__("Dates"));
		this.$body.append(this.dates(q.events));
		this.heading(__("The Files: the price analysis, the quotes and the photos"));
		this.draw_files(q.files);
		this.heading(__("All the Quotes Made for the Customer"));
		this.draw_versions(q);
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
			$("<div></div>")
				.toggleClass("done", q.done[part])
				.toggleClass("now", !!now && now[0] === part)
				.toggleClass("refused", q.closing === "Lost" && part === "closed")
				.text(`${q.done[part] ? (last && q.closing === "Lost" ? "✖ " : "✔ ") : ""}${__(last ? SP_QR_STEPS[q.closing] : label)}`)
				.appendTo($way);
		});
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
