// A task the admin gave, wherever its person meets it: on «المهام المطلوبة مني» and among the day's other
// tasks in «مهامي» (Eng. Mohamed, 30-12-2026). How it stands, and what the person does with it. The rules
// are on the server (smart_power.sp_core.staff_tasks).
//   sp.staff_task.mark($title, task)          its marks beside its title
//   sp.staff_task.voices(task, run, rule)    the recordings of what is asked for and of its details;
//                                             with run, the admin deletes one
//   sp.staff_task.buttons(button, task, run)  the person's buttons. button(label, class, press);
//                                             run(method, args, done) calls the server and draws again
//   sp.staff_task.say(task, title, run, method, args)  a comment, written or by voice, with a file
window.sp = window.sp || {};
sp.staff_task = {
	API: "smart_power.sp_core.staff_tasks",

	day: (value) => frappe.datetime.str_to_user(String(value).slice(0, 10)), // sp-allow-number: the date alone

	// where the task stands, the one mark on every card: [the words, the colour]
	state(t) {
		if (t.staff_result === "Not Done") return [`✖ ${__("Not Done")}`, "red"];
		if (t.completed_on) return [`✔ ${__("Done Right")}`, "green"];
		if (t.submitted_on) return [`✋ ${__("Waits to Be Checked")}`, "yellow"];
		if (t.problem) return [`⚠ ${__("Problem")}`, "red"];
		if (t.return_reason) return [`↩ ${__("Sent Back")}`, "orange"];
		if (t.started_on) return [`▶ ${__("In progress since {0}", [this.day(t.started_on)])}`, "blue"];
		return [__("Not Started Yet"), "gray"];
	},

	mark($title, t) {
		const pill = (text, colour) => $(`<span class="indicator-pill ${colour} ml-2"></span>`).text(text).appendTo($title);
		pill(...this.state(t));
		if (t.late) pill(__("Late"), "red");
		else if (!t.submitted_on && !t.completed_on && String(t.due_at || "").startsWith(frappe.datetime.get_today())) {
			pill(__("Today Is Its Last Day"), "orange");
		}
	},

	admin: () => ["SP Admin", "System Manager"].some((role) => frappe.user.has_role(role)),

	voices(t, run, rule = 0) {
		const box = (field) =>
			sp.voice.box(
				t[field],
				run && this.admin() && (() => run("remove_voice", { name: t.name, field, rule }, __("Deleted")))
			);
		if (!t.details_voice) return box("voice_note");
		const named = (label, field) =>
			t[field] && $(`<div class="small mt-1"></div>`).text(`🎤 ${label}:`).append(box(field));
		return [named(__("What Is Asked For"), "voice_note"), named(__("Details"), "details_voice")].filter(Boolean);
	},

	// a comment's: deleted by the admin, or by who said it while the task is open
	comment_voice(c, t, run) {
		const may = this.admin() || (c.said_by === frappe.session.user && !t.completed_on);
		return sp.voice.box(c.voice_note, may && (() => run("remove_voice", { name: t.name, comment: c.name }, __("Deleted"))));
	},

	buttons(button, t, run) {
		const says = (label, mark, kind, method, args) =>
			button(`${mark} ${label}`, kind, () => this.say(t, label, run, method, args));
		if (!t.submitted_on) {
			says(__("I Finished It"), "✔", "btn-primary", "finish");
			if (!t.started_on) says(__("I Am on It"), "▶", "btn-default", "comment", { started: 1 });
			says(__("There Is a Problem"), "⚠", "btn-default", "comment", { problem: 1 });
		}
		says(__("Add a Comment"), "💬", "btn-default", "comment");
	},

	say(t, title, run, method = "comment", args = {}) {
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
					const url = await voice.upload_to(`${this.API}.upload_voice`);
					await run(method, { task: t.name, note, file_url, voice: url, ...args }, __("Sent"));
				} finally {
					saving = false;
				}
				dialog.hide();
			},
		});
		const voice = new sp.voice.Note(dialog.get_field("note"));
		dialog.on_hide = () => voice.close();
		dialog.show();
	},
};
