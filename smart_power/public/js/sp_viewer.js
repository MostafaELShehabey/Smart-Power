// Copyright (c) 2026, Smart Power and contributors
// For license information, please see license.txt

// A file opens over the page, on every screen, and is not downloaded (Eng. Mohamed, 26-12-2026): a
// picture, a PDF, a video, an Excel sheet and a Word document. The last two are a page the server makes
// (sp_core/file_view.py): a browser only downloads them. The arrows move to the file before and after it
// in its list (Eng. Mohamed, 21-12-2026), the keyboard's too, and Esc closes. A press with Ctrl, or the
// middle button, still opens a new tab; «Download» gives the file itself, to change it in Excel.
//
//     sp.view_files([{title, url, type}], at)      a link to a file does it by itself: data-title names it;
//                                                  actions: [[label, press]], buttons of the file's own
frappe.provide("sp");

sp.viewer = {
	API: "smart_power.sp_core.file_view.as_html",
	IMAGE: /^(jpe?g|png|gif|webp|bmp)$/,
	VIDEO: /^(mp4|webm|mov|m4v|ogv)$/,
	PAGE: /^(xlsx|xlsm|xls|csv|docx)$/, // made a page by the server
	ZOOM: { least: 0.3, most: 3, step: 1.2, fit: 0.6 }, // sp-allow-number: the sizes of a sheet

	type(url) {
		return (url || "").split(/[?#]/)[0].split(".").pop().toLowerCase();
	},

	can(url) {
		const type = this.type(url);
		return type === "pdf" || [this.IMAGE, this.VIDEO, this.PAGE].some((known) => known.test(type));
	},

	// a file kept on the system, not a page of it nor a link elsewhere
	of_link(link) {
		if (link.hasAttribute("download") || link.origin !== window.location.origin) return null;
		if (!/^\/(private\/)?files\//.test(link.pathname) || !this.can(link.pathname)) return null;
		const name = decodeURIComponent(link.pathname.split("/").pop());
		return { title: link.dataset.title || name, url: link.pathname + link.search };
	},

	// the press of any link to a file; the files beside it in its table are the arrows' list
	pressed(e) {
		if (e.isDefaultPrevented() || e.ctrlKey || e.metaKey || e.shiftKey || e.button) return;
		const file = sp.viewer.of_link(e.currentTarget);
		if (!file) return;
		e.preventDefault();
		const list = [];
		$(e.currentTarget)
			.closest("table, .form-attachments")
			.find("a[href]")
			.each((i, link) => {
				const other = sp.viewer.of_link(link);
				if (other && !list.some((f) => f.url === other.url)) list.push(other);
			});
		const at = list.findIndex((f) => f.url === file.url);
		if (at < 0) sp.view_files([file], 0);
		else sp.view_files(list, at);
	},

	// the PDF on the screen; a phone shows it in a tab of its own, and prints it from there
	print($viewer, url) {
		const frame = $viewer.find(".sp-viewer-body iframe")[0];
		if (!frame || sp.on_phone()) return window.open(url, "_blank");
		frame.contentWindow.focus();
		frame.contentWindow.print();
	},

	close() {
		$(document).off("keydown.sp_viewer");
		this.$viewer && this.$viewer.remove();
		this.$viewer = null;
	},

	// a page of the server in a frame that runs no script
	frame($body, title, style, html, dir) {
		const page = `<!DOCTYPE html><html><head><meta charset="utf-8"><base target="_blank"><style>${style}</style></head><body dir="${dir}">${html}</body></html>`;
		$('<iframe sandbox="allow-popups allow-popups-to-escape-sandbox"></iframe>')
			.attr("title", title)
			.attr("srcdoc", page)
			.appendTo($body.empty());
	},

	async page(file, $body) {
		const said = (text) => $body.empty().append($(`<p class="text-white"></p>`).text(text));
		said(__("Opening the file…"));
		const { message } = await frappe.call({ method: this.API, args: { file_url: file.url } }).catch(() => ({}));
		if ($body.data("showing") !== file.url || !$body.closest("body").length) return; // moved on, or closed
		if (message && message.sheets && message.sheets.length) return this.sheets(file, message, $body);
		if (message && message.html) {
			return this.frame(
				$body,
				file.title,
				`body { font-family: Calibri, Arial, sans-serif; font-size: 15px; line-height: 1.5; margin: 24px auto; max-width: 820px; /* sp-allow-number: the lines of a text */
					padding: 0 24px; color: #222; } p, li, td, th, h1, h2, h3, h4 { unicode-bidi: plaintext; text-align: start; }
				h1, h2, h3, h4 { color: #1f4678; } table { border-collapse: collapse; margin: 8px 0; }
				td, th { border: 1px solid #ccc; padding: 4px 8px; } img { max-width: 100%; height: auto; }`,
				message.html,
				"auto"
			);
		}
		said(__("This file cannot be shown here. Press «Download» to open it on your computer."));
	},

	// a workbook: its sheet, and under it the sheets' names as in Excel
	sheets(file, { sheets, first, note }, $body) {
		const $book = $(`<div class="sp-viewer-book"><div class="sp-viewer-sheet"></div><div class="sp-viewer-tabs"></div></div>`);
		const $tabs = $book.find(".sp-viewer-tabs");
		$book.appendTo($body.empty());
		const $note = $(`<div class="sp-viewer-note"></div>`).prependTo($book);
		let at = first || 0;
		let zoom = null; // each sheet fits the width as it opens, as far as it stays readable
		const fit = (sheet) => {
			const width = Number((/<table[^>]*width: (\d+)px/.exec(sheet.html) || [])[1]);
			const room = $book.width() - 40; // sp-allow-number: the page's margins and its scroll bar
			return width ? Math.min(1, Math.max(this.ZOOM.fit, room / width)) : 1;
		};
		const show = () => {
			const sheet = sheets[at];
			const said = [note, sheet.note].filter(Boolean).join(" ");
			$note.text(said).toggle(!!said);
			$tabs.find("[data-sheet]").each((i, tab) => $(tab).toggleClass("now", i === at));
			this.frame(
				$book.find(".sp-viewer-sheet"),
				sheet.name || file.title,
				`body { font-family: Calibri, Arial, sans-serif; font-size: 11pt; margin: 8px; color: #000; background: #fff; zoom: ${zoom || fit(sheet)}; }
				table { border-collapse: collapse; table-layout: fixed; }
				table.plain { table-layout: auto; } table.plain td { border: 1px solid #ccc; }
				td { height: 20px; padding: 1px 3px; border: 1px solid #e3e3e3; white-space: nowrap; overflow: hidden; vertical-align: bottom; text-align: start; unicode-bidi: plaintext; }
				td.n { direction: ltr; text-align: ${sheet.rtl ? "left" : "right"}; }
				table.bare td { border-color: transparent; } td.o { overflow: visible; }
				td:has(.picture) { overflow: visible; } .picture { position: relative; display: block; height: 0; }
				.picture img { position: absolute; top: 0; inset-inline-start: 0; }`,
				sheet.html || `<p>${frappe.utils.escape_html(__("The sheet is empty."))}</p>`,
				sheet.rtl ? "rtl" : "ltr"
			);
		};
		const button = (text, title, press) =>
			$(`<button type="button" class="btn btn-sm btn-default"></button>`).text(text).attr("title", title).on("click", press);
		const size = (by) => () => {
			zoom = Math.min(this.ZOOM.most, Math.max(this.ZOOM.least, (zoom || fit(sheets[at])) * this.ZOOM.step ** by));
			show();
		};
		$tabs.append(button("＋", __("Larger"), size(1)), button("－", __("Smaller"), size(-1)));
		if (sheets.length > 1) {
			sheets.forEach((sheet, i) => {
				button(sheet.name, sheet.name, () => {
					at = i;
					zoom = null;
					show();
				})
					.attr("data-sheet", i)
					.appendTo($tabs);
			});
		}
		show();
	},
};

sp.view_files = function (list, at = 0) {
	const viewer = sp.viewer;
	const esc = frappe.utils.escape_html;
	viewer.close();
	const $viewer = (viewer.$viewer = $(`<div class="sp-viewer" role="dialog" aria-modal="true">
		<div class="sp-viewer-bar">
			<span class="sp-viewer-title"></span>
			<span class="sp-viewer-count"></span>
			<a class="btn btn-sm btn-default sp-viewer-tab" target="_blank" rel="noopener">${esc(__("Open in a New Tab"))}</a>
			<a class="btn btn-sm btn-default sp-viewer-download" download>⬇ ${esc(__("Download"))}</a>
			<button class="btn btn-sm btn-default sp-viewer-close" title="${esc(__("Close"))}">✕</button>
		</div>
		<div class="sp-viewer-body"></div>
		<button class="sp-viewer-arrow sp-viewer-prev" title="${esc(__("Previous File"))}">‹</button>
		<button class="sp-viewer-arrow sp-viewer-next" title="${esc(__("Next File"))}">›</button>
	</div>`).appendTo(document.body));
	const show = () => {
		const file = list[at];
		const type = file.type || viewer.type(file.url); // a file the server sends by its own address says its type
		const page = viewer.PAGE.test(type);
		$viewer.find(".sp-viewer-title").text(file.title);
		$viewer.find(".sp-viewer-count").text(list.length > 1 ? `${at + 1} / ${list.length}` : "");
		// in a new tab the browser would download a sheet
		$viewer.find(".sp-viewer-tab").attr("href", file.url).toggle(!page);
		$viewer.find(".sp-viewer-download").attr({ href: file.url, download: `${file.title.replace(new RegExp(`\\.${type}$`, "i"), "")}.${type}` });
		$viewer.find(".sp-viewer-do").remove();
		(file.actions || []).forEach(([label, press]) =>
			$(`<button type="button" class="btn btn-sm btn-primary sp-viewer-do"></button>`)
				.text(label)
				.on("click", () => press($viewer))
				.insertBefore($viewer.find(".sp-viewer-tab"))
		);
		$viewer.find(".sp-viewer-prev").prop("disabled", at === 0);
		$viewer.find(".sp-viewer-next").prop("disabled", at === list.length - 1);
		$viewer.toggleClass("alone", list.length === 1);
		const $body = $viewer.find(".sp-viewer-body").empty();
		$body.data("showing", file.url); // a page that comes late is not shown over the next file
		if (viewer.IMAGE.test(type)) $(`<img alt="">`).attr("src", file.url).appendTo($body);
		else if (viewer.VIDEO.test(type)) $("<video controls playsinline></video>").attr("src", file.url).appendTo($body);
		else if (page) viewer.page(file, $body);
		else $("<iframe></iframe>").attr({ src: file.url, title: file.title }).appendTo($body);
	};
	const step = (by) => {
		if (at + by < 0 || at + by >= list.length) return;
		at += by;
		show();
	};
	// the older file (the next down the table) on the right, the newer on the left (Eng. Mohamed, 21-12-2026)
	$viewer.find(".sp-viewer-prev").on("click", () => step(-1));
	$viewer.find(".sp-viewer-next").on("click", () => step(1));
	$viewer.find(".sp-viewer-close").on("click", () => viewer.close());
	$(document).on("keydown.sp_viewer", (e) => {
		if (e.key === "Escape") viewer.close();
		else if (e.key === "ArrowRight") step(1);
		else if (e.key === "ArrowLeft") step(-1);
		else return;
		e.preventDefault();
	});
	frappe.router.once("change", () => viewer.close()); // leaving the page closes it
	show();
};

$(document).on("click", "a[href]", sp.viewer.pressed);
