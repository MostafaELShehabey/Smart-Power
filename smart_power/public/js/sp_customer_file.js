// What is drawn of a customer's file, in «عروض الأسعار» and inside his project (Eng. Mohamed, 30-12-2026):
// one file, the same on both screens. Who sees which part is decided on the server (quotes_register,
// project_file).
//   sp.customer_file.request($in, request, system)   the request's data; `system`: said above already
//   sp.customer_file.followups($in, list)             every follow-up, whoever wrote it
//   sp.customer_file.files($in, list)                 the files, each opens over the page (sp_viewer.js)
//   sp.customer_file.dates(events, most)              the days of a quote in their order, a line each
//   sp.customer_file.upload(method, args, done)       files put in the customer's folder
window.sp = window.sp || {};
sp.customer_file = {
	TYPES: [
		[/^(jpe?g|png|gif|webp|bmp|heic|svg)$/, "🖼", "Photo"],
		[/^(mp4|webm|mov|m4v|ogv|avi|mkv|3gp)$/, "🎬", "Video Clip"],
		[/^(mp3|amr|wav|m4a|ogg|opus|aac)$/, "🎤", "Voice Clip"],
		[/^pdf$/, "📕", "PDF File"],
		[/^(xlsx?|xlsm|csv)$/, "📊", "Excel Sheet"],
		[/^docx?$/, "📘", "Word Document"],
	],
	EVENTS: {
		Request: "Request Opened On",
		Quote: "Quote Date",
		Sent: "Quote Sent On",
		Revision: "Change Asked For On",
		Won: "Contracted On",
		Ready: "Quote Finished On",
		Accepted: "Accepted On",
		Lost: "Refused On",
	},
	FOLLOW_UPS: ["First Follow-up", "Second Follow-up", "Third Follow-up", "Fourth Follow-up", "Fifth Follow-up"],

	table(heads) {
		const $table = $(`<table class="table table-hover"><thead><tr></tr></thead><tbody></tbody></table>`);
		heads.forEach((h) =>
			$("<th></th>")
				.text(h ? __(h) : "")
				.appendTo($table.find("thead tr"))
		);
		return $table;
	},

	// a number, a date or a code is written left to right, whole, in an Arabic line
	cell($tr, text, ltr) {
		const $td = $("<td></td>").appendTo($tr);
		if (ltr) $(`<bdi dir="ltr" style="white-space: nowrap"></bdi>`).text(text || "").appendTo($td);
		else if (text) $td.text(text);
		return $td;
	},

	pill(text, colour) {
		return $(`<span class="indicator-pill"></span>`).addClass(colour).text(__(text));
	},

	fact($facts, label, value, ltr) {
		if (!value) return;
		const $value = $("<bdi></bdi>").text(value);
		if (ltr) $value.attr("dir", "ltr");
		$("<div></div>")
			.append($("<span></span>").text(`${__(label)}: `), $("<b></b>").append($value))
			.appendTo($facts);
	},

	// what is still missing of it matters until the quote is sent: its own screen says it
	request($in, request, system) {
		const $facts = $(`<div class="sp-cust-facts"></div>`).appendTo($in);
		this.fact($facts, "Mobile", request.mobile, true);
		if (!system) this.fact($facts, "Kind of Station", request.system);
		request.key_data.forEach((line) => $("<div></div>").append($("<bdi></bdi>").text(line)).appendTo($facts));
		this.fact($facts, "Location", request.location);
		this.fact($facts, "Payment Method", request.payment);
		this.fact($facts, "Indicative Price", request.indicative && format_currency(request.indicative));
		if (request.survey === "Done") this.pill("Site Survey Done", "green").appendTo($facts);
		else if (request.site_visit_needed || request.survey) this.pill("Site Visit Needed", "orange").appendTo($facts);
	},

	request_notes($in, request) {
		if (!request.notes) return;
		$(`<div class="mt-2" style="white-space: pre-wrap"></div>`)
			.append($("<b></b>").text(`${__("Request Notes")}: `), $("<bdi></bdi>").text(request.notes))
			.appendTo($in);
	},

	followups($in, followups) {
		if (!followups.length) return $(`<div class="text-muted"></div>`).text(__("No follow-up yet.")).appendTo($in);
		const $table = this.table(["Date", "Written By", "Result", "What Was Said", "Next Follow-up"]).appendTo($in);
		followups.forEach((f) => {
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
		return $table;
	},

	files($in, files) {
		if (!files.length) return $(`<div class="text-muted"></div>`).text(__("No files on this quote yet.")).appendTo($in);
		const $table = this.table(["", "File", "Kind", "Date", ""]).appendTo($in);
		files.forEach((f) => {
			const [, sign, type] = this.TYPES.find(([known]) => known.test(f.type)) || [null, "📄", "File"];
			const $tr = $("<tr></tr>").appendTo($table.find("tbody"));
			const link = () => $(`<a target="_blank" rel="noopener"></a>`).attr({ href: f.url, "data-title": f.title });
			const $thumb = this.cell($tr).addClass("sp-cust-thumb");
			const $sign = f.url ? link().appendTo($thumb) : $thumb;
			if (f.thumb) $(`<img alt="">`).attr("src", f.thumb).appendTo($sign);
			else $sign.text(sign);
			const $title = this.cell($tr);
			(f.url ? link().appendTo($title) : $title).append($("<bdi></bdi>").text(f.title));
			if (f.agreed) $title.append(" ", this.pill("Agreed Quote", "green"));
			this.cell($tr, __(type));
			this.cell($tr, frappe.datetime.str_to_user(f.date), true);
			const $open = this.cell($tr);
			if (f.url) link().addClass("btn btn-default btn-xs").text(__("Open", null, "action")).appendTo($open);
		});
		return $table;
	},

	// `most`: how many lines, the last day always one
	dates(events, most) {
		const $dates = $(`<div class="sp-cust-dates"></div>`);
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
	},

	event_name(e) {
		if (e.event === "Quote" && e.number > 1) return __("Version {0} of the Quote", [e.number]);
		if (e.event === "Ready" && e.number > 1) return __("Version {0} Finished On", [e.number]);
		if (e.event === "Sent" && e.number > 1) return __("Version {0} Sent On", [e.number]);
		if (e.event === "Change") return __("Change No. {0} in Execution", [e.number]);
		if (e.event !== "Follow-up") return __(this.EVENTS[e.event]);
		return this.FOLLOW_UPS[e.number - 1] ? __(this.FOLLOW_UPS[e.number - 1]) : __("Follow-up No. {0}", [e.number]);
	},

	upload(method, args, done) {
		let last = Promise.resolve();
		new frappe.ui.FileUploader({
			allow_multiple: true,
			make_attachments_public: false,
			// one after the other: the first may make the customer's folder
			on_success: (file) => {
				last = last
					.then(() => frappe.call({ method, args: { ...args, file_urls: JSON.stringify([file.file_url]) } }))
					.then(() => {
						frappe.show_alert({ message: __("Uploaded: {0}", [file.file_name]), indicator: "green" });
						done();
					})
					.catch(() => {}); // the server's message is shown already
			},
		});
	},
};
