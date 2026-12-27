// Copyright (c) 2026, Smart Power and contributors
// For license information, please see license.txt

// «تحديث من الدرايف» (Eng. Mohamed, 26-12-2026): the price list follows the Drive sheet «لستة اسعار
// سمارت باور.xlsx». The browser reads the copy Google Drive keeps on the computer: chosen once, then
// one press reads it as it is now (Chrome and Edge; another browser asks for the file each time). The
// sheet has the cost prices, so nothing opens it to a link. The server compares it (sp_stock/
// price_sync.py) and this window shows only what differs; what is ticked is saved, a part at a time.
frappe.provide("smart_power.price_sync");

Object.assign(smart_power.price_sync, {
	API: "smart_power.sp_stock.price_sync",
	STORE: "sp-price-sheet", // the browser's own store of the chosen file
	PART: 40, // sp-allow-number: lines saved in one request
	SHOWN: 300, // sp-allow-number: lines drawn of a list; the rest are counted and saved with it

	async start(done) {
		this.done = done;
		try {
			const file = await this.pick();
			if (file) await this.compare(file);
		} catch (e) {
			if (e.name === "AbortError") return; // the window to choose a file was closed
			// Excel keeps a file it has open; Drive may be replacing it at this moment
			if (e.name !== "NotReadableError" && e.name !== "NotFoundError") throw e;
			if (e.name === "NotFoundError") await this.remember(null);
			frappe.msgprint(__("The sheet could not be read. Save and close it in Excel, then press again."));
		}
	},

	// --- the file

	store(mode, act) {
		return new Promise((resolve) => {
			const open = indexedDB.open(this.STORE, 1);
			open.onupgradeneeded = () => open.result.createObjectStore("file");
			open.onerror = () => resolve(null); // a private window keeps nothing: ask each time
			open.onsuccess = () => {
				const asked = act(open.result.transaction("file", mode).objectStore("file"));
				asked.onsuccess = () => resolve(asked.result);
				asked.onerror = () => resolve(null);
			};
		});
	},

	remember(handle) {
		return this.store("readwrite", (file) => (handle ? file.put(handle, "sheet") : file.delete("sheet")));
	},

	async pick(another) {
		if (!window.showOpenFilePicker) return this.pick_plain();
		let handle = another ? null : await this.store("readonly", (file) => file.get("sheet"));
		if (handle && (await handle.requestPermission({ mode: "read" })) !== "granted") return null;
		if (!handle) {
			[handle] = await window.showOpenFilePicker({
				id: this.STORE,
				types: [
					{
						description: "Excel",
						accept: { "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": [".xlsx"] },
					},
				],
			});
			await this.remember(handle);
		}
		return handle.getFile();
	},

	pick_plain() {
		return new Promise((resolve) => {
			$(`<input type="file" accept=".xlsx">`)
				.on("change", (e) => resolve(e.target.files[0]))
				.on("cancel", () => resolve(null))
				.trigger("click");
		});
	},

	// --- the comparison

	async compare(file) {
		const form = new FormData();
		form.append("file", file, "price-list.xlsx");
		frappe.dom.freeze(__("Reading the sheet and comparing it…"));
		let answer, reply;
		try {
			answer = await fetch(`/api/method/${this.API}.compare_sheet`, {
				method: "POST",
				headers: { "X-Frappe-CSRF-Token": frappe.csrf_token, Accept: "application/json" },
				body: form,
			});
			reply = await answer.json().catch(() => ({}));
		} finally {
			frappe.dom.unfreeze();
		}
		if (!answer.ok) {
			const said = JSON.parse(reply._server_messages || "[]").map((m) => JSON.parse(m).message);
			frappe.msgprint(said.join("<br>") || __("The sheet could not be compared. Try again."));
			return;
		}
		this.show(file, reply.message);
	},

	LABELS: { list: "List Price", cost: "P1 Cost", btb: "BTB", btc: "BTC" },

	money(value) {
		return value === null || value === undefined ? "—" : format_number(value);
	},

	day(value) {
		return value ? frappe.datetime.str_to_user(value) : "—";
	},

	// The lists of the window: what each holds, its columns, and whether it starts ticked
	lists(found) {
		const price = [
			[__("Item"), (l) => l.name],
			[__("Price"), (l) => __(this.LABELS[l.key])],
			[__("Supplier"), (l) => l.supplier || ""],
			[__("On the System"), (l) => this.money(l.old)],
			[__("In the Sheet"), (l) => this.money(l.new), "sp-sync-new"],
			[__("Date on the System"), (l) => this.day(l.old_date)],
			[__("Date in the Sheet"), (l) => this.day(l.date)],
		];
		const offers = (l) =>
			Object.values(l.offers)
				.map((o) => `${__(this.LABELS[o.key])}: ${this.money(o.rate)}`)
				.join(" · ");
		const percent = (rules) =>
			Object.values(rules)
				.map((share) => `${flt(share * 100, 1)}%`)
				.join(" · ");
		return [
			{ part: "prices", title: __("Prices that changed"), on: true, lines: found.prices.filter((l) => l.old !== null), columns: price },
			{ part: "prices", title: __("Prices the system does not have"), on: true, lines: found.prices.filter((l) => l.old === null), columns: price },
			{
				part: "items",
				title: __("New items"),
				on: true,
				lines: found.items.filter((l) => !l.exists),
				columns: [
					[__("Item"), (l) => l.name],
					[__("Table"), (l) => `${l.tab} ‹ ${l.title}`],
					[__("Code"), null, "item_code"],
					[__("Brand"), null, "brand"],
					[__("Prices"), offers],
				],
			},
			{
				part: "items",
				title: __("Items here, new in this table or from another supplier"),
				on: true,
				lines: found.items.filter((l) => l.exists),
				columns: [
					[__("Item"), (l) => l.name],
					[__("Table"), (l) => `${l.tab} ‹ ${l.title}`],
					[__("Supplier"), (l) => Object.keys(l.rows).filter(Boolean).join("، ")],
				],
			},
			{
				part: "names",
				title: __("Names edited in the sheet"),
				on: true,
				lines: found.names,
				columns: [
					[__("On the System"), (l) => l.old],
					[__("In the Sheet"), (l) => l.new, "sp-sync-new"],
				],
			},
			{
				part: "tables",
				title: __("Table discounts that changed"),
				on: true,
				lines: found.tables,
				columns: [
					[__("Table"), (l) => `${l.tab} ‹ ${l.title}`],
					[__("On the System"), (l) => percent(l.old)],
					[__("In the Sheet"), (l) => percent(l.rules), "sp-sync-new"],
				],
			},
			{ part: "prices", title: __("Same price, newer date"), on: true, shut: true, lines: found.dates, columns: price },
			{
				part: "prices",
				title: __("The system's price is newer than the sheet's"),
				note: __("Left as they are. Tick the ones the sheet has right."),
				lines: found.newer_here,
				columns: price,
			},
			{
				title: __("Suppliers not on the system: their cost prices were left out"),
				lines: found.problems,
				columns: [
					[__("Supplier"), (l) => l.supplier || __("No supplier in the sheet")],
					[__("Tab"), (l) => l.tab],
					[__("Items"), (l) => l.names.length],
				],
			},
			{
				title: __("On the system and not in the sheet"),
				note: __("For your knowledge: nothing is deleted."),
				shut: true,
				lines: found.gone,
				columns: [
					[__("Item"), (l) => l.name],
					[__("Tab"), (l) => l.tab],
				],
			},
		].filter((list) => list.lines.length);
	},

	show(file, found) {
		this.shown = this.lists(found);
		const saved_at = frappe.datetime.str_to_user(moment(file.lastModified).format("YYYY-MM-DD HH:mm:ss"));
		this.source = `${file.name} - ${saved_at}`;
		const dialog = (this.dialog = new frappe.ui.Dialog({
			title: __("Update the Price List from Drive"),
			size: "extra-large",
			fields: [{ fieldtype: "HTML", fieldname: "body" }],
			primary_action_label: __("Update"),
			primary_action: () => this.save(),
			secondary_action_label: __("Another File"),
			secondary_action: async () => {
				const file = await this.pick(true).catch(() => null);
				if (!file) return;
				dialog.hide();
				this.compare(file);
			},
		}));
		const $body = dialog.fields_dict.body.$wrapper.addClass("sp-sync");
		$("<p></p>")
			.append($("<b></b>").text(file.name), document.createTextNode(` · ${__("last saved {0}", [saved_at])} · `))
			.append(document.createTextNode(__("{0} rows read", [found.read])))
			.appendTo($body);
		this.shown.forEach((list) => this.draw(list).appendTo($body));
		if (!this.shown.some((list) => list.part)) {
			$(`<p class="text-center p-3"></p>`).text(__("The price list is the same as the sheet.")).prependTo($body);
		}
		this.count();
		dialog.show();
	},

	draw(list) {
		list.ticks = list.lines.map(() => !!list.on);
		const $list = $(`<details class="sp-sync-list"></details>`).prop("open", !list.shut);
		const $head = $("<summary></summary>").appendTo($list);
		if (list.part) {
			$(`<input type="checkbox">`)
				.prop("checked", !!list.on)
				.attr("aria-label", list.title)
				.on("click", (e) => e.stopPropagation())
				.on("change", (e) => {
					list.ticks.fill(e.target.checked);
					$list.find("tbody input[type=checkbox]").prop("checked", e.target.checked);
					this.count();
				})
				.appendTo($head);
		}
		$("<b></b>").text(`${list.title} (${list.lines.length})`).appendTo($head);
		if (list.note) $(`<p class="text-muted small"></p>`).text(list.note).appendTo($list);
		const $table = $(`<table class="table table-bordered"><thead><tr></tr></thead><tbody></tbody></table>`);
		if (list.part) $table.find("tr").append("<th></th>");
		list.columns.forEach(([label]) => $("<th></th>").text(label).appendTo($table.find("thead tr")));
		list.lines.slice(0, this.SHOWN).forEach((line, i) => {
			const $row = $("<tr></tr>").appendTo($table.find("tbody"));
			if (list.part) {
				$(`<input type="checkbox">`)
					.prop("checked", list.ticks[i])
					.on("change", (e) => {
						list.ticks[i] = e.target.checked;
						this.count();
					})
					.appendTo($("<td></td>").appendTo($row));
			}
			list.columns.forEach(([label, value, kind]) => {
				const $cell = $("<td></td>").appendTo($row);
				if (value) $cell.text(value(line)).addClass(kind || "");
				else {
					$(`<input type="text" class="form-control input-xs" dir="auto">`)
						.val(line[kind] || "")
						.toggleClass("sp-sync-code", kind === "item_code")
						.attr("aria-label", label)
						.on("change", (e) => (line[kind] = e.target.value.trim()))
						.appendTo($cell);
				}
			});
		});
		$(`<div class="sp-sync-scroll"></div>`).append($table).appendTo($list);
		if (list.lines.length > this.SHOWN) {
			$(`<p class="text-muted small"></p>`)
				.text(__("The first {0} are shown; the others go with them.", [this.SHOWN]))
				.appendTo($list);
		}
		return $list;
	},

	ticked() {
		return this.shown.flatMap((list) =>
			list.part ? list.lines.filter((l, i) => list.ticks[i]).map((line) => ({ part: list.part, line })) : []
		);
	},

	count() {
		const n = this.ticked().length;
		this.dialog.get_primary_btn().text(__("Update {0}", [n])).prop("disabled", !n);
	},

	// --- saving

	async save() {
		// the new items first: their tables are made once, and the prices follow
		const order = ["items", "names", "tables", "prices"];
		const all = this.ticked().sort((a, b) => order.indexOf(a.part) - order.indexOf(b.part));
		const errors = [];
		let saved = 0;
		this.dialog.disable_primary_action();
		try {
			for (let i = 0; i < all.length; i += this.PART) {
				this.dialog.get_primary_btn().text(__("Saving {0} of {1}", [i, all.length]));
				const changes = {};
				all.slice(i, i + this.PART).forEach(({ part, line }) => (changes[part] = changes[part] || []).push(line));
				const { message } = await frappe.call({
					method: `${this.API}.apply_changes`,
					type: "POST",
					args: { changes: JSON.stringify(changes), source: this.source },
				});
				saved += message.saved;
				errors.push(...message.errors);
			}
		} catch (e) {
			// the parts before it are saved: comparing again shows what is left
			this.dialog.enable_primary_action();
			this.count();
			frappe.msgprint(__("Saved {0}, then it stopped. Press «Update from Drive» again for the rest.", [saved]));
			return;
		}
		this.dialog.hide();
		this.done && this.done();
		frappe.show_alert({ message: __("{0} updates saved.", [saved]), indicator: "green" });
		if (errors.length) this.show_errors(errors);
	},

	show_errors(errors) {
		const $rows = $("<ul></ul>");
		errors.forEach((e) => $("<li></li>").text(`${e.name || ""}: ${strip_html(e.message)}`).appendTo($rows));
		frappe.msgprint({ title: __("Not saved ({0})", [errors.length]), message: $rows.prop("outerHTML"), indicator: "orange" });
	},
});
