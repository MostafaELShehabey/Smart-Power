// «مهام الموظفين» (Eng. Mohamed, 30-12-2026): the admin gives each employee tasks, once or repeating,
// and with the project manager sees who finished and who is late, and says how each task went: done right
// or not done. Each employee opens it
// to their own tasks: says one is in progress, comments on it, and says it is finished. A task and a
// comment may be said by voice. The rules are on the server (smart_power.sp_core.staff_tasks).

const SP_ST_API = "smart_power.sp_core.staff_tasks";
const SP_ST_WEEKDAYS = ["Saturday", "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday"];

frappe.pages["sp-staff-tasks"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: sp_st_reviewer() ? __("Staff Tasks") : __("Tasks Asked of Me"), single_column: true });
	wrapper.sp_staff_tasks = new SPStaffTasks(page);
};

frappe.pages["sp-staff-tasks"].on_page_show = function (wrapper) {
	wrapper.sp_staff_tasks && wrapper.sp_staff_tasks.refresh();
};

const sp_st_admin = () => ["SP Admin", "System Manager"].some((role) => frappe.user.has_role(role));
const sp_st_reviewer = () => sp_st_admin() || frappe.user.has_role("SP Project Manager");
const sp_st_day = (value) => frappe.datetime.str_to_user(String(value).slice(0, 10)); // sp-allow-number: the date alone

class SPStaffTasks {
	constructor(page) {
		this.page = page;
		this.person = null;
		if (sp_st_admin()) page.set_primary_action(`🎤 ${__("New Task")}`, () => this.add());
		this.$people = $('<div class="d-flex flex-wrap mb-3" style="gap: 10px"></div>').appendTo(page.main);
		this.$body = $("<div></div>").appendTo(page.main);
		frappe.realtime.on("sp_tasks", () => $(page.main).is(":visible") && this.refresh());
	}

	async refresh() {
		this.data = await frappe.xcall(`${SP_ST_API}.board`, { person: this.person });
		this.render();
	}

	render() {
		const { is_admin, is_reviewer, waiting, open, done, rules } = this.data;
		this.$body.empty();
		const task = (t) => this.task(t);
		if (is_reviewer) {
			this.draw_people();
			const [own, others] = [waiting.filter((t) => t.assigned_to === this.own()), waiting.filter((t) => t.assigned_to !== this.own())];
			this.section(__("Finished, Waiting for Your Tick"), others, task, __("Nothing to check."));
			if (own.length) this.section(__("Finished, Waiting for the Admin"), own, task);
			this.section(__("Not Finished Yet"), open, task, __("No open tasks."), { by_person: !this.person });
			if (is_admin) this.section(__("Repeating Tasks"), rules, (r) => this.rule(r), __("No repeating tasks."));
		} else {
			this.section(__("Asked of Me"), open, task, __("No open tasks."));
			this.section(__("Finished, Waiting for the Admin"), waiting, task, __("Nothing waits for the admin."));
		}
		this.section(__("Done"), done, task, __("Nothing is done yet."), { closed: true });
	}

	// the project manager's own tasks are the admin's to check
	own() {
		return this.data.is_admin ? null : frappe.session.user;
	}

	// a card for each employee, with how their tasks stand: a press shows their tasks alone
	draw_people() {
		const { team } = this.data;
		const sum = (key) => team.reduce((all, p) => all + (p[key] || 0), 0);
		const all = { user: null, name: __("All Employees"), open: sum("open"), late: sum("late"), waiting: 0 };
		team.forEach((p) => (all.waiting += p.user === this.own() ? 0 : p.waiting || 0));
		this.$people.empty();
		[all, ...team].forEach((p) => {
			const chosen = this.person === p.user;
			const $card = $(`<button type="button" class="btn ${chosen ? "btn-primary" : "btn-default"}" style="min-width: 130px; padding: 10px 14px; height: auto; text-align: start"></button>`)
				.attr("aria-pressed", chosen)
				.append($(`<b class="d-block"></b>`).text(p.name))
				.on("click", () => {
					this.person = p.user;
					this.refresh();
				})
				.appendTo(this.$people);
			const said = [
				p.waiting && `✋ ${p.user === this.own() ? __("Waits to Be Checked") : __("To tick: {0}", [p.waiting])}`,
				p.late && `🚩 ${__("Late: {0}", [p.late])}`,
				p.open ? __("Not finished: {0}", [p.open]) : !p.waiting && __("No tasks now"),
			];
			said.filter(Boolean).forEach((text) => $(`<span class="d-block small"></span>`).text(text).appendTo($card));
		});
	}

	// `closed`: opens when its title is pressed. `by_person`: under each employee's name
	section(title, rows, draw, empty, { closed, by_person } = {}) {
		const $title = $(`<h5 class="mt-4 mb-2"></h5>`).text(`${title} (${rows.length})`).appendTo(this.$body);
		const $rows = $("<div></div>").appendTo(this.$body);
		if (by_person && rows.length) {
			[...new Set(rows.map((row) => row.assignee))].forEach((name) => {
				$(`<div class="mt-3 mb-1" style="color: var(--sp-navy); font-weight: 700"></div>`).text(`👤 ${name}`).appendTo($rows);
				rows.filter((row) => row.assignee === name).forEach((row) => draw(row).appendTo($rows));
			});
		} else if (rows.length) rows.forEach((row) => draw(row).appendTo($rows));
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
		const day = sp_st_day;
		const { is_admin, is_reviewer } = this.data;
		// the project manager's own task: they do it, and the admin says how it went
		const checks = is_reviewer && t.assigned_to !== this.own();
		const $card = this.card(
			t.subject,
			[
				is_reviewer && t.assignee,
				`${__("Recorded On")}: ${day(t.creation)}`,
				t.due_at && `${__("To Finish by at Most")}: ${day(t.due_at)}`,
				t.submitted_on && `${__("Finished On")}: ${day(t.submitted_on)}`,
				t.completed_on && `${__("Approved On")}: ${day(t.completed_on)}`,
				t.checked_by && `${__("Checked By")}: ${t.checked_by}`,
			],
			[["", t.description]],
			t.priority === "High"
		);
		const pill = (text, colour) => $(`<span class="indicator-pill ${colour} ml-2"></span>`).text(text).appendTo($card.find(".sp-st-title"));
		pill(...this.state(t));
		if (t.late) pill(__("Late"), "red");
		else if (!t.submitted_on && !t.completed_on && String(t.due_at || "").startsWith(frappe.datetime.get_today())) {
			pill(__("Today Is Its Last Day"), "orange");
		}
		const $text = $card.find(".flex-grow-1").append(sp.voice.player(t.voice_note));
		t.comments.forEach((c) => this.comment(c, t).appendTo($text));
		if (t.completed_on) return $card;
		if (!checks) {
			if (!t.submitted_on) {
				$card.button(`✔ ${__("I Finished It")}`, "btn-primary", () => this.say(t, __("I Finished It"), "finish"));
				if (!t.started_on) {
					$card.button(`▶ ${__("I Am on It")}`, "btn-default", () => this.say(t, __("I Am on It"), "comment", { started: 1 }));
				}
				$card.button(`⚠ ${__("There Is a Problem")}`, "btn-default", () => this.say(t, __("There Is a Problem"), "comment", { problem: 1 }));
			}
			$card.button(`💬 ${__("Add a Comment")}`, "btn-default", () => this.say(t, __("Add a Comment"), "comment"));
			return $card;
		}
		$card.button(`✔ ${__("Tick Done")}`, "btn-primary", () => {
			const approve = () => this.call("approve", { task: t.name }, __("Done"));
			if (t.submitted_on) return approve();
			frappe.confirm(__("{0} has not said it is finished. Tick it done anyway?", [frappe.utils.escape_html(t.assignee)]), approve);
		});
		$card.button(`✖ ${__("Not Done")}`, "btn-default", () =>
			frappe.prompt(
				{ fieldname: "reason", fieldtype: "Small Text", label: __("Why It Was Not Done"), reqd: 1 },
				({ reason }) => this.call("close_not_done", { task: t.name, reason }, __("Closed")),
				__("Close It, Not Done"),
				__("Close It")
			)
		);
		$card.button(`💬 ${__("Add a Comment")}`, "btn-default", () => this.say(t, __("Add a Comment"), "comment"));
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
		if (!is_admin) return $card;
		$card.button(__("Edit"), "btn-default", () => this.edit_task(t));
		$card.button(__("Cancel Task"), "btn-default", () =>
			frappe.confirm(__("Cancel this task? It leaves the employee's list."), () =>
				this.call("cancel", { task: t.name }, __("Cancelled"))
			)
		);
		return $card;
	}

	// where the task stands, the one mark on every card: [the words, the colour]
	state(t) {
		if (t.staff_result === "Not Done") return [`✖ ${__("Not Done")}`, "red"];
		if (t.completed_on) return [`✔ ${__("Done Right")}`, "green"];
		if (t.submitted_on) return [`✋ ${__("Waits to Be Checked")}`, "yellow"];
		if (t.problem) return [`⚠ ${__("Problem")}`, "red"];
		if (t.return_reason) return [`↩ ${__("Sent Back")}`, "orange"];
		if (t.started_on) return [`▶ ${__("In progress since {0}", [sp_st_day(t.started_on)])}`, "blue"];
		return [__("Not Started Yet"), "gray"];
	}

	// what the admin or the employee said on it: who, when, the words, the recording and the file
	comment(c, t) {
		const kinds = { "In Progress": "▶", Finished: "✔", "Sent Back": "↩", Problem: "⚠", "Not Done": "✖", Comment: "💬" };
		const $comment = $(`<div class="small mt-2" style="border-inline-start: 3px solid var(--sp-gold); padding-inline-start: 8px"></div>`);
		$(`<div class="text-muted"></div>`)
			.text(`${kinds[c.kind] || ""} ${c.by} · ${__(c.kind)} · ${sp_st_day(c.said_at)}`)
			.appendTo($comment);
		if (c.note) $(`<div style="white-space: pre-line"></div>`).text(c.note).appendTo($comment);
		$comment.append(sp.voice.player(c.voice_note));
		if (c.file) {
			$(`<button class="btn btn-xs btn-default mt-1"></button>`)
				.text(`📎 ${__("File")}`)
				.on("click", () => sp.view_files([{ title: t.subject, url: c.file }]))
				.appendTo($comment);
		}
		return $comment;
	}

	repeats(r) {
		if (r.repeat_every === "Weekly") return __("Every week on {0}", [__(r.weekday)]);
		if (r.repeat_every === "Monthly") return __("Every month on day {0}", [r.month_day]);
		return __("Every day except Friday");
	}

	rule(r) {
		const $card = this.card(
			r.subject,
			[r.assignee, this.repeats(r), `${__("Recorded On")}: ${sp_st_day(r.creation)}`, r.last_made && `${__("Last Given")}: ${frappe.datetime.str_to_user(r.last_made)}`],
			[["", r.description]],
			r.priority === "High"
		);
		$card.find(".flex-grow-1").append(sp.voice.player(r.voice_note));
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
			{ fieldname: "subject", fieldtype: "Small Text", label: __("What Is Asked For"), default: row.subject },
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

	// the longest a task may take: a press, with its date beside it; or a date of the admin's own
	limits() {
		const days = [__("Today"), __("Tomorrow"), __("In Two Days"), __("In Three Days")];
		const date = (n) => sp_st_day(frappe.datetime.add_days(frappe.datetime.get_today(), n));
		return [...days.map((label, n) => ({ value: String(n), label: `${label} (${date(n)})` })), { value: "date", label: __("Another Date") }];
	}

	due_date({ limit, due_date }) {
		return limit === "date" ? due_date : frappe.datetime.add_days(frappe.datetime.get_today(), cint(limit));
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
				{ fieldname: "limit", fieldtype: "Select", label: __("To Finish by at Most"), options: this.limits(), default: "0", depends_on: "eval:!doc.repeat_every" },
				{ fieldname: "due_date", fieldtype: "Date", label: __("Date"), default: frappe.datetime.get_today(), depends_on: 'eval:!doc.repeat_every && doc.limit==="date"' },
				...this.when(),
			],
			primary_action_label: __("Review It Before Sending"),
			primary_action: async (values) => {
				const users = dialog.get_field("users").get_checked_options();
				if (!users.length) return frappe.msgprint(__("Choose who does the task."));
				await voice.stop(); // still recording: its last words are in the text first
				values.subject = dialog.get_value("subject");
				if (!(values.subject || "").trim() && !voice.file) return frappe.msgprint(__("Write what is asked for, or say it by voice."));
				this.review({ ...values, users, due_date: this.due_date(values) }, voice, () => dialog.hide());
			},
		});
		const voice = new sp.voice.Note(dialog.get_field("subject"));
		dialog.on_hide = () => voice.close();
		dialog.show();
	}

	// the task as it will be given, read once more: sent, or back to change something in it
	review(values, voice, on_sent) {
		const names = this.data.team.filter((p) => values.users.includes(p.user)).map((p) => p.name);
		const dialog = new frappe.ui.Dialog({
			title: __("Is the Task Right?"),
			fields: [{ fieldname: "task", fieldtype: "HTML" }],
			primary_action_label: `✔ ${__("Right, Send It")}`,
			primary_action: async () => {
				if (this.sending) return; // a second press while the recording goes up
				this.sending = true;
				try {
					const url = await voice.upload_to(`${SP_ST_API}.upload_voice`);
					await this.call("add", { values: { ...values, voice: url } }, __("Sent"));
				} finally {
					this.sending = false;
				}
				dialog.hide();
				on_sent();
			},
			secondary_action_label: `✎ ${__("Back to Change It")}`,
			secondary_action: () => dialog.hide(),
		});
		const $task = dialog.get_field("task").$wrapper;
		const line = (label, text) =>
			text &&
			$(`<div class="mb-2" style="white-space: pre-line"></div>`)
				.append($("<span class='text-muted'></span>").text(`${label}: `), $("<b></b>").text(text))
				.appendTo($task);
		line(__("Who Does It"), names.join("، "));
		line(__("What Is Asked For"), (values.subject || "").trim());
		line(__("Details"), values.description);
		if (values.repeat_every) line(__("Repeats"), this.repeats(values));
		else line(__("To Finish by at Most"), sp_st_day(values.due_date || frappe.datetime.get_today()));
		if (values.priority === "High") line(__("Priority"), __("High"));
		if (voice.file) $task.append(sp.voice.player(voice.play));
		dialog.show();
	}

	// what is said on a task, written or by voice, with a file: a comment, «in progress» or «finished»
	say(t, title, method, args = {}) {
		let saving = false;
		const dialog = new frappe.ui.Dialog({
			title,
			fields: [
				{ fieldname: "note", fieldtype: "Small Text", label: __("Comment") },
				{ fieldname: "file_url", fieldtype: "Attach", label: __("File or Photo (Optional)") },
			],
			primary_action_label: __("Send"),
			primary_action: async ({ file_url }) => {
				if (saving) return;
				saving = true;
				try {
					await voice.stop();
					const note = dialog.get_value("note");
					const url = await voice.upload_to(`${SP_ST_API}.upload_voice`);
					await this.call(method, { task: t.name, note, file_url, voice: url, ...args }, __("Sent"));
				} finally {
					saving = false;
				}
				dialog.hide();
			},
		});
		const voice = new sp.voice.Note(dialog.get_field("note"));
		dialog.on_hide = () => voice.close();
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
		const due = { fieldname: "due_date", fieldtype: "Date", label: __("To Finish by at Most"), default: t.due_at && String(t.due_at).slice(0, 10) }; // sp-allow-number: the date alone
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
