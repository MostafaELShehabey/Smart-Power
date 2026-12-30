// «مهام الموظفين» (Eng. Mohamed, 30-12-2026): the admin gives each employee tasks, once or repeating,
// sees who finished and who is late, and is the only one who ticks a task done. The employee has them
// in «My Tasks». The rules are on the server (smart_power.sp_core.staff_tasks).

const SP_ST_API = "smart_power.sp_core.staff_tasks";
const SP_ST_WEEKDAYS = ["Saturday", "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday"];

frappe.pages["sp-staff-tasks"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Staff Tasks"), single_column: true });
	wrapper.sp_staff_tasks = new SPStaffTasks(page);
};

frappe.pages["sp-staff-tasks"].on_page_show = function (wrapper) {
	wrapper.sp_staff_tasks && wrapper.sp_staff_tasks.refresh();
};

class SPStaffTasks {
	constructor(page) {
		this.page = page;
		this.person = null;
		page.set_primary_action(__("New Task"), () => this.add(), "add");
		this.$chips = $('<div class="d-flex flex-wrap gap-2 mb-3"></div>').appendTo(page.main);
		this.$body = $("<div></div>").appendTo(page.main);
		frappe.realtime.on("sp_tasks", () => $(page.main).is(":visible") && this.refresh());
	}

	async refresh() {
		this.data = await frappe.xcall(`${SP_ST_API}.board`, { person: this.person });
		this.render();
	}

	render() {
		const { team, waiting, open, done, rules } = this.data;
		this.$chips.empty();
		const chip = (label, count, person) =>
			$(`<button class="btn btn-xs"></button>`)
				.addClass(this.person === person ? "btn-primary" : "btn-default")
				.text(count ? `${label} (${count})` : label)
				.on("click", () => {
					this.person = person;
					this.refresh();
				})
				.appendTo(this.$chips);
		chip(__("All"), team.reduce((sum, p) => sum + p.open, 0), null);
		team.forEach((p) => chip(p.name, p.open, p.user));

		this.$body.empty();
		this.section(__("Finished, Waiting for Your Tick"), waiting, (t) => this.task(t), __("Nothing to check."));
		this.section(__("Not Finished Yet"), open, (t) => this.task(t), __("No open tasks."));
		this.section(__("Repeating Tasks"), rules, (r) => this.rule(r), __("No repeating tasks."));
		this.section(__("Done"), done, (t) => this.task(t), __("Nothing is done yet."), true);
	}

	// `closed`: opens when its title is pressed
	section(title, rows, draw, empty, closed) {
		const $title = $(`<h5 class="mt-4 mb-2"></h5>`).text(`${title} (${rows.length})`).appendTo(this.$body);
		const $rows = $("<div></div>").appendTo(this.$body);
		if (rows.length) rows.forEach((row) => draw(row).appendTo($rows));
		else $(`<div class="text-muted p-2"></div>`).text(empty).appendTo($rows);
		if (!closed) return;
		const show = (open) => {
			this.done_open = open;
			$rows.toggle(open);
			$title.attr("aria-expanded", open).find(".sp-st-arrow").text(open ? "▾" : "◂");
		};
		$title.css("cursor", "pointer").prepend(`<span class="sp-st-arrow"></span> `);
		$title.on("click", () => show(!this.done_open));
		show(!!this.done_open);
	}

	// a card: the title, its small line, the notes under it, and its buttons
	card(title, facts, notes, high) {
		const $card = $(`<div class="frappe-card p-3 mb-2 d-flex align-items-center gap-3 flex-wrap">
			<div class="flex-grow-1"><div class="sp-st-title"></div><div class="text-muted small sp-st-facts"></div></div>
			<div class="d-flex gap-2 flex-wrap sp-st-actions"></div>
		</div>`);
		const $title = $card.find(".sp-st-title").append($("<b></b>").text(title));
		if (high) $(`<span class="indicator-pill red mr-2"></span>`).text(__("High")).prependTo($title);
		$card.find(".sp-st-facts").text(facts.filter(Boolean).join(" · "));
		notes.filter(([, text]) => text).forEach(([label, text]) => {
			$(`<div class="small mt-1" style="white-space: pre-line"></div>`)
				.text(label ? `${label}: ${text}` : text)
				.appendTo($card.find(".flex-grow-1"));
		});
		$card.button = (label, cls, action) =>
			$(`<button class="btn btn-xs ${cls}"></button>`)
				.text(label)
				.on("click", action)
				.appendTo($card.find(".sp-st-actions"));
		return $card;
	}

	task(t) {
		const day = (value) => frappe.datetime.str_to_user(String(value).slice(0, 10)); // sp-allow-number: the date alone
		const $card = this.card(
			t.subject,
			[
				t.assignee,
				t.due_at && `${__("Due At")}: ${day(t.due_at)}`,
				t.submitted_on && `${__("Finished On")}: ${day(t.submitted_on)}`,
				t.completed_on && `${__("Approved On")}: ${day(t.completed_on)}`,
			],
			[
				["", t.description],
				[__("Note"), t.staff_note],
				[__("Sent Back For"), !t.submitted_on && t.return_reason],
			],
			t.priority === "High"
		);
		if (t.late) $(`<span class="indicator-pill red ml-2"></span>`).text(__("Late")).appendTo($card.find(".sp-st-title"));
		if (t.staff_file) {
			$card.button(`📎 ${__("File")}`, "btn-default", () => sp.view_files([{ title: t.subject, url: t.staff_file }]));
		}
		if (t.completed_on) return $card;
		$card.button(`✔ ${__("Tick Done")}`, "btn-primary", () => {
			const approve = () => this.call("approve", { task: t.name }, __("Done"));
			if (t.submitted_on) return approve();
			frappe.confirm(__("{0} has not said it is finished. Tick it done anyway?", [frappe.utils.escape_html(t.assignee)]), approve);
		});
		if (t.submitted_on) {
			$card.button(__("Send Back"), "btn-default", () =>
				frappe.prompt(
					{ fieldname: "reason", fieldtype: "Small Text", label: __("What Is Missing"), reqd: 1 },
					({ reason }) => this.call("send_back", { task: t.name, reason }, __("Sent Back")),
					__("Send Back"),
					__("Send Back")
				)
			);
			return $card;
		}
		$card.button(__("Edit"), "btn-default", () => this.edit_task(t));
		$card.button(__("Cancel Task"), "btn-default", () =>
			frappe.confirm(__("Cancel this task? It leaves the employee's list."), () =>
				this.call("cancel", { task: t.name }, __("Cancelled"))
			)
		);
		return $card;
	}

	repeats(r) {
		if (r.repeat_every === "Weekly") return __("Every week on {0}", [__(r.weekday)]);
		if (r.repeat_every === "Monthly") return __("Every month on day {0}", [r.month_day]);
		return __("Every day except Friday");
	}

	rule(r) {
		const $card = this.card(
			r.subject,
			[r.assignee, this.repeats(r), r.last_made && `${__("Last Given")}: ${frappe.datetime.str_to_user(r.last_made)}`],
			[["", r.description]],
			r.priority === "High"
		);
		if (!r.is_active) {
			$(`<span class="indicator-pill gray ml-2"></span>`).text(__("Stopped")).appendTo($card.find(".sp-st-title"));
			$card.button(__("Start Again"), "btn-default", () => this.call("set_active", { rule: r.name, active: 1 }, __("Started")));
			return $card;
		}
		$card.button(__("Send Now"), "btn-primary", () => this.call("send_now", { rule: r.name }, __("Sent")));
		$card.button(__("Edit"), "btn-default", () => this.edit_rule(r));
		$card.button(__("Stop"), "btn-default", () => this.call("set_active", { rule: r.name, active: 0 }, __("Stopped")));
		return $card;
	}

	// --- the dialogs ------------------------------------------------------------------------------

	what(row = {}) {
		return [
			{ fieldname: "subject", fieldtype: "Data", label: __("What Is Asked For"), reqd: 1, default: row.subject },
			{ fieldname: "description", fieldtype: "Small Text", label: __("Details"), default: row.description },
			{ fieldname: "priority", fieldtype: "Select", label: __("Priority"), options: this.options(["Normal", "High"]), default: row.priority || "Normal" },
		];
	}

	when(row = {}) {
		const weekly = 'eval:doc.repeat_every==="Weekly"';
		const monthly = 'eval:doc.repeat_every==="Monthly"';
		return [
			{ fieldname: "weekday", fieldtype: "Select", label: __("Day of the Week"), options: this.options(SP_ST_WEEKDAYS), default: row.weekday || "Saturday", depends_on: weekly },
			{ fieldname: "month_day", fieldtype: "Int", label: __("Day of the Month"), default: row.month_day || 1, depends_on: monthly },
		];
	}

	options(values) {
		return values.map((value) => ({ value, label: __(value) }));
	}

	REPEATS = [
		{ value: "Daily", label: "Every Day" },
		{ value: "Weekly", label: "Every Week" },
		{ value: "Monthly", label: "Every Month" },
	];

	repeat_options() {
		return this.REPEATS.map(({ value, label }) => ({ value, label: __(label) }));
	}

	add() {
		const dialog = new frappe.ui.Dialog({
			title: __("New Task"),
			fields: [
				{
					fieldname: "users",
					fieldtype: "MultiCheck",
					label: __("Who Does It"),
					columns: 2, // sp-allow-number: the names in two columns
					options: this.data.team.map((p) => ({ value: p.user, label: p.name, checked: p.user === this.person })),
				},
				...this.what(),
				{ fieldname: "when", fieldtype: "Section Break" },
				{ fieldname: "repeat_every", fieldtype: "Select", label: __("Repeats"), options: [{ value: "", label: __("Once") }, ...this.repeat_options()] },
				{ fieldname: "due_date", fieldtype: "Date", label: __("Due At"), default: frappe.datetime.get_today(), depends_on: "eval:!doc.repeat_every" },
				...this.when(),
			],
			primary_action_label: __("Send to the Employee"),
			primary_action: async (values) => {
				const users = dialog.get_field("users").get_checked_options();
				if (!users.length) return frappe.msgprint(__("Choose who does the task."));
				await this.call("add", { values: { ...values, users } }, __("Sent"));
				dialog.hide();
			},
		});
		dialog.show();
	}

	edit(title, fields, method, args) {
		const dialog = new frappe.ui.Dialog({
			title,
			fields,
			primary_action_label: __("Save"),
			primary_action: async (values) => {
				await this.call(method, { ...args, values }, __("Saved"));
				dialog.hide();
			},
		});
		dialog.show();
	}

	edit_task(t) {
		const due = { fieldname: "due_date", fieldtype: "Date", label: __("Due At"), default: t.due_at && String(t.due_at).slice(0, 10) }; // sp-allow-number: the date alone
		this.edit(__("Edit"), [...this.what(t), due], "edit_task", { task: t.name });
	}

	edit_rule(r) {
		const repeat = { fieldname: "repeat_every", fieldtype: "Select", label: __("Repeats"), reqd: 1, options: this.repeat_options(), default: r.repeat_every };
		this.edit(__("Edit"), [...this.what(r), repeat, ...this.when(r)], "edit_rule", { rule: r.name });
	}

	async call(method, args, done) {
		await frappe.xcall(`${SP_ST_API}.${method}`, args);
		frappe.show_alert({ message: done, indicator: "green" });
		$(document).trigger("sp_tasks_changed"); // the menu's count
		await this.refresh();
	}
}
