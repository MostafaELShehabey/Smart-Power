// قاعدة بيانات سمارت باور (Smart Power Database, Eng. Mohamed, 12-12-2026): the company's data folder
// on the system. The main sections on top, as the price list's tabs (15-12-2026); the sections of the
// one picked on the side, as the folder's folders; in the middle, the folders inside the section picked,
// then its files and those of the sections inside it, each group under its folder's path, the latest
// version of each. A search finds folders and files apart, each with the path it is in. Upload files,
// write a note, add a version, open the older ones; send a file to any app without opening it, and a
// manager deletes one (15-12-2026). Who sees and uploads what is on the server
// (smart_power.sp_core.library).
const SP_LIB_API = "smart_power.sp_core.library";

frappe.pages["sp-library"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Smart Power Database"), single_column: true });
	wrapper.sp_library = new SPLibrary(page);
};

class SPLibrary {
	constructor(page) {
		this.page = page;
		this.top = null; // the main section picked on top; none: all of them
		this.section = null;
		$(`<style>
			.sp-lib-nav { margin-bottom: 12px; flex-wrap: wrap; }
			.sp-lib-nav .nav-link { cursor: pointer; font-weight: bold; }
			.sp-lib-nav .nav-link.active { color: #1f4678; border-bottom: 3px solid #f2a23a; }
			.sp-lib { display: flex; gap: 16px; align-items: flex-start; }
			.sp-lib-tree { flex: 0 0 280px; max-height: 75vh; overflow: auto; border: 1px solid var(--border-color); border-radius: 8px; padding: 6px; }
			.sp-lib-files { flex: 1 1 auto; min-width: 0; }
			.sp-lib-node { padding: 3px 6px; border-radius: 6px; cursor: pointer; display: flex; justify-content: space-between; gap: 6px; }
			.sp-lib-node:hover { background: var(--fg-hover-color); }
			.sp-lib-node.active { background: #1f4678; color: #fff; }
			.sp-lib-node .sp-lib-count { font-size: 11px; color: var(--text-muted); }
			.sp-lib-node.active .sp-lib-count { color: #fff; }
			.sp-lib-files table td, .sp-lib-files table th { vertical-align: middle; }
			.sp-lib-where { color: var(--text-muted); font-size: 12px; }
			.sp-lib-heading { font-weight: bold; color: #1f4678; margin: 12px 0 6px; }
			.sp-lib-folders { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
			.sp-lib-folder { border: 1px solid var(--border-color); border-radius: 8px; padding: 6px 10px; cursor: pointer; }
			.sp-lib-folder:hover { border-color: #f2a23a; }
			.sp-lib-folder .sp-lib-count { color: var(--text-muted); font-size: 11px; margin-inline-start: 6px; }
			.sp-lib-folders.sp-lib-found { flex-direction: column; }
			.sp-lib-group td { background: var(--subtle-fg); font-weight: bold; color: #1f4678; }
			.sp-lib-path-sep { color: #f2a23a; margin: 0 4px; }
		</style>`).appendTo(page.main);
		this.$nav = $('<ul class="nav nav-tabs sp-lib-nav"></ul>').appendTo(page.main);
		this.$main = $('<div class="sp-lib"></div>').appendTo(page.main);
		this.$tree = $('<div class="sp-lib-tree"></div>').appendTo(this.$main);
		this.$files = $('<div class="sp-lib-files"></div>').appendTo(this.$main);
		this.make_bar();
		this.load_tree();
	}

	make_bar() {
		this.search = this.page.add_field({
			fieldname: "search",
			label: __("Search a folder or a file: its name, brand, model or notes"),
			fieldtype: "Data",
			change: () => this.refresh(),
		});
		this.kind = this.page.add_field({
			fieldname: "kind",
			label: __("Kind"),
			fieldtype: "Select",
			options: [{ value: "", label: __("All kinds") }],
			default: "",
			change: () => this.refresh(),
		});
		this.page.set_primary_action(__("Upload Files"), () => this.upload(), "upload");
		this.page.add_inner_button(__("Write a Note"), () => this.write_note());
	}

	async load_tree() {
		const { message } = await frappe.call({ method: `${SP_LIB_API}.tree` });
		this.data = message;
		this.by_name = {};
		this.children = {};
		message.sections.forEach((s) => {
			this.by_name[s.name] = s;
			(this.children[s.parent_section || ""] = this.children[s.parent_section || ""] || []).push(s);
		});
		this.order = {}; // each section's place in the tree, so files are grouped in the tree's order
		const walk = (s) => {
			this.order[s.name] = Object.keys(this.order).length;
			(this.children[s.name] || []).forEach(walk);
		};
		this.roots().forEach(walk);
		if (this.section && !this.by_name[this.section]) this.section = null;
		if (this.top && !this.by_name[this.top]) this.top = null;
		const kind = this.kind.get_value() || "";
		this.kind.df.options = [{ value: "", label: __("All kinds") }].concat(
			message.kinds.map((k) => ({ value: k, label: __(k) }))
		);
		this.kind.refresh();
		this.kind.set_value(kind);
		if (message.is_manager && !this.managed) {
			this.managed = true;
			this.page.add_inner_button(__("Manage Sections"), () => frappe.set_route("List", "SP Library Section"));
		}
		this.draw_nav();
		this.draw_tree();
		this.refresh();
	}

	roots() {
		return this.children[""] || [];
	}

	total(s) {
		return s.files + (this.children[s.name] || []).reduce((sum, c) => sum + this.total(c), 0);
	}

	// the section's path from its main section down: «الطاقة الشمسية › الكتالوجات › البطاريات»
	path(name) {
		const names = [];
		for (let s = this.by_name[name]; s; s = this.by_name[s.parent_section]) names.unshift(s.section_name);
		return names;
	}

	path_html(name) {
		const esc = frappe.utils.escape_html;
		return this.path(name)
			.map((n) => esc(n))
			.join('<span class="sp-lib-path-sep">›</span>');
	}

	main_of(name) {
		let s = this.by_name[name];
		while (s && s.parent_section && this.by_name[s.parent_section]) s = this.by_name[s.parent_section];
		return s ? s.name : null;
	}

	// open a section: its main section on top, the section in the tree
	open(name) {
		this.top = name ? this.main_of(name) : null;
		this.section = name;
		this.draw_nav();
		this.draw_tree();
		this.refresh();
	}

	// the main sections on top, as the price list's tabs
	draw_nav() {
		const esc = frappe.utils.escape_html;
		this.$nav.empty();
		const mains = this.roots().map((s) => ({ name: s.name, label: s.section_name }));
		const tabs = [{ name: null, label: __("All Sections") }].concat(mains);
		tabs.forEach((t) => {
			$(`<li class="nav-item"><a class="nav-link ${t.name === this.top ? "active" : ""}">${esc(t.label)}</a></li>`)
				.on("click", () => this.open(t.name))
				.appendTo(this.$nav);
		});
	}

	// the sections of the main section picked (all of them when none), each under the one it is in
	draw_tree() {
		const esc = frappe.utils.escape_html;
		this.$tree.empty();
		const node = (label, count, name, depth) =>
			$(`<div class="sp-lib-node" style="padding-inline-start: calc(${depth} * 14px + 6px)">
				<span>${esc(label)}</span><span class="sp-lib-count">${count}</span></div>`)
				.toggleClass("active", (this.section || null) === name)
				.on("click", () => {
					this.section = name;
					this.draw_tree();
					this.refresh();
				})
				.appendTo(this.$tree);
		const walk = (s, depth) => {
			node(s.section_name, this.total(s), s.name, depth);
			(this.children[s.name] || []).forEach((c) => walk(c, depth + 1));
		};
		const top = this.top && this.by_name[this.top];
		if (top) {
			walk(top, 0);
		} else {
			node(__("All Sections"), this.roots().reduce((sum, s) => sum + this.total(s), 0), null, 0);
			this.roots().forEach((s) => walk(s, 1));
		}
		const section = this.section && this.by_name[this.section];
		this.page.btn_primary.prop("disabled", !(section && section.can_upload));
		this.page.btn_primary.attr("title", section ? "" : __("Pick the section to upload to"));
	}

	async refresh() {
		const { message: rows } = await frappe.call({
			method: `${SP_LIB_API}.files`,
			args: { section: this.section, search: this.search.get_value(), kind: this.kind.get_value() },
		});
		this.draw_files(rows || []);
	}

	// the sections inside a section (inside every section when none), at any depth
	inside(name) {
		const found = [];
		const walk = (s) => {
			found.push(s);
			(this.children[s.name] || []).forEach(walk);
		};
		(name ? this.children[name] || [] : this.roots()).forEach(walk);
		return found;
	}

	draw_folders(folders, title, found) {
		if (!folders.length) return;
		$(`<div class="sp-lib-heading"></div>`).text(title).appendTo(this.$files);
		const $folders = $(`<div class="sp-lib-folders"></div>`).toggleClass("sp-lib-found", !!found).appendTo(this.$files);
		folders.forEach((s) =>
			$(`<div class="sp-lib-folder">📁 ${found ? this.path_html(s.name) : frappe.utils.escape_html(s.section_name)}
				<span class="sp-lib-count">${__("{0} files in it", [this.total(s)])}</span></div>`)
				.on("click", () => {
					if (found) this.search.set_value("");
					this.open(s.name);
				})
				.appendTo($folders)
		);
	}

	draw_files(rows) {
		const esc = frappe.utils.escape_html;
		this.$files.empty();
		const term = (this.search.get_value() || "").trim().toLowerCase();
		const section = this.section && this.by_name[this.section];
		if (section && section.description) $(`<p class="text-muted">${esc(section.description)}</p>`).appendTo(this.$files);
		if (term) {
			// a search: the folders whose name has it, then the files, each with the path it is in
			const folders = this.inside(this.section).filter((s) => s.section_name.toLowerCase().includes(term));
			this.draw_folders(folders, __("Folders Found ({0})", [folders.length]), true);
			if (!folders.length && !rows.length) {
				$(`<p class="text-muted"></p>`).text(__("Nothing found for «{0}».", [term])).appendTo(this.$files);
				return;
			}
			if (!rows.length) return;
			const files_found = __("Files Found ({0})", [rows.length]);
			$(`<div class="sp-lib-heading"></div>`).text(files_found).appendTo(this.$files);
		} else {
			this.draw_folders(this.section ? this.children[this.section] || [] : [], __("Folders in It"), false);
			if (!rows.length) {
				$(`<p class="text-muted">${__("No files here yet.")}</p>`).appendTo(this.$files);
				return;
			}
		}
		const $table = $(`<table class="table table-bordered table-hover">
			<thead><tr>
				<th>${__("Title")}</th><th>${__("Kind")}</th><th>${__("Brand")}</th><th>${__("Model or Series")}</th>
				<th>${__("Date of the File")}</th><th>${__("Registered On")}</th><th>${__("Version")}</th><th></th>
			</tr></thead><tbody></tbody></table>`).appendTo(this.$files);
		const $body = $table.find("tbody");
		// grouped by their folder, in the tree's order, the folder's path over each group
		const place = (r) => (r.section in this.order ? this.order[r.section] : Object.keys(this.order).length);
		rows.sort((a, b) => place(a) - place(b) || a.title.localeCompare(b.title));
		let group = null;
		rows.forEach((row) => {
			if (row.section !== group) {
				group = row.section;
				$(`<tr class="sp-lib-group"><td colspan="8">📁 ${this.path_html(row.section) || esc(row.section_name)}</td></tr>`)
					.css("cursor", "pointer")
					.on("click", () => this.open(row.section))
					.appendTo($body);
			}
			const $tr = $("<tr></tr>").appendTo($body);
			const $title = $("<td></td>").appendTo($tr);
			if (row.file) {
				$(`<a target="_blank" rel="noopener"></a>`).attr("href", row.file).text(row.title).appendTo($title);
			} else {
				$(`<a href="#"></a>`)
					.text(row.title)
					.on("click", (e) => {
						e.preventDefault();
						this.show_versions(row);
					})
					.appendTo($title);
			}
			if (row.notes) $(`<div class="sp-lib-where">${esc(row.notes)}</div>`).appendTo($title);
			$tr.append(`<td>${esc(__(row.kind))}</td><td>${esc(row.brand || "")}</td><td><bdi>${esc(row.model || "")}</bdi></td>`);
			$tr.append(`<td><bdi>${row.doc_date ? frappe.datetime.str_to_user(row.doc_date) : ""}</bdi></td>`);
			// the day it was put on the system, the date and not how long ago
			$tr.append(`<td><bdi>${row.creation ? frappe.datetime.str_to_user(row.creation) : ""}</bdi></td>`);
			const $version = $(`<td></td>`).appendTo($tr);
			$(`<button class="btn btn-xs btn-default"></button>`)
				.text(row.versions > 1 ? __("Version {0} of {1}", [row.version, row.versions]) : __("Version {0}", [row.version]))
				.on("click", () => this.show_versions(row))
				.appendTo($version);
			const $actions = $(`<td class="text-nowrap"></td>`).appendTo($tr);
			if (row.file) {
				$(`<button class="btn btn-xs btn-default mr-1"></button>`)
					.text(`📤 ${__("Send")}`)
					.attr("title", __("Send it to WhatsApp, Drive or any app, without opening it"))
					.one("mouseenter touchstart", () => this.prepare(row))
					.on("click", (e) => this.send(row, $(e.currentTarget)))
					.appendTo($actions);
			}
			const can_upload = (this.by_name[row.section] || {}).can_upload;
			if (can_upload && row.file) {
				$(`<button class="btn btn-xs btn-default mr-1"></button>`)
					.text(__("New Version"))
					.on("click", () => this.new_version(row))
					.appendTo($actions);
			}
			$(`<a class="btn btn-xs btn-default"></a>`)
				.attr("href", `/desk/sp-library-file/${encodeURIComponent(row.name)}`)
				.text(__("Details"))
				.appendTo($actions);
			if (this.data.is_manager) {
				$(`<button class="btn btn-xs btn-danger ml-1"></button>`)
					.text(__("Delete"))
					.on("click", () => this.remove(row))
					.appendTo($actions);
			}
		});
	}

	// to WhatsApp, Drive, mail or any app of the device, through its share sheet, the file not opened.
	// The file is fetched when the pointer comes over the button, so it is ready by the press; if it
	// took too long for the browser to share it, a second press sends it. A browser that cannot share
	// files, or refuses a file that was ready, downloads it instead.
	prepare(row) {
		if (!this.ready || this.ready.name !== row.name) {
			const ext = (row.file.match(/\.[^./?]+$/) || [""])[0];
			const ready = { name: row.name, done: false };
			ready.file = fetch(row.file)
				.then((r) => r.blob())
				.then((blob) => {
					ready.done = true;
					return new File([blob], `${row.title}${ext}`, { type: blob.type });
				});
			ready.file.catch(() => {
				this.ready = null;
			});
			this.ready = ready;
		}
		return this.ready.file;
	}

	async send(row, $button) {
		const was_ready = !!(this.ready && this.ready.name === row.name && this.ready.done);
		$button.prop("disabled", true);
		let file;
		try {
			file = await this.prepare(row);
		} finally {
			$button.prop("disabled", false);
		}
		const data = { files: [file], title: row.title };
		if (!(navigator.canShare && navigator.canShare(data))) {
			this.download(file);
			return;
		}
		try {
			await navigator.share(data);
		} catch (e) {
			if (e.name !== "NotAllowedError") return; // closed without sending
			if (was_ready) this.download(file);
			else frappe.show_alert({ message: __("The file is ready: press Send again."), indicator: "blue" });
		}
	}

	download(file) {
		const link = document.createElement("a");
		link.href = URL.createObjectURL(file);
		link.download = file.name;
		link.click();
		setTimeout(() => URL.revokeObjectURL(link.href));
		const message = __("This browser cannot send files: it was downloaded, send it from the device.");
		frappe.show_alert({ message, indicator: "orange" });
	}

	// the version shown goes; the one before it, if there is one, is the latest again
	remove(row) {
		frappe.confirm(__("Delete «{0}»? The version before it, if there is one, becomes the latest again.", [frappe.utils.escape_html(row.title)]), async () => {
			await frappe.call({ method: "frappe.client.delete", args: { doctype: "SP Library File", name: row.name } });
			frappe.show_alert({ message: __("Deleted: {0}", [row.title]), indicator: "green" });
			this.load_tree();
		});
	}

	// the details of the files to upload, then the files: each its own record, titled by its name
	upload() {
		const section = this.by_name[this.section];
		if (!section || !section.can_upload) return;
		const dialog = new frappe.ui.Dialog({
			title: __("Upload to {0}", [section.section_name]),
			fields: [
				{ fieldname: "kind", label: __("Kind"), fieldtype: "Select", options: this.kind_options(), default: "File" },
				{ fieldname: "brand", label: __("Brand"), fieldtype: "Data" },
				{ fieldname: "model", label: __("Model or Series"), fieldtype: "Data" },
				{ fieldname: "doc_date", label: __("Date of the File"), fieldtype: "Date" },
				{ fieldname: "notes", label: __("What Is in It or What Changed"), fieldtype: "Small Text" },
			],
			primary_action_label: __("Choose the Files"),
			primary_action: (values) => {
				dialog.hide();
				new frappe.ui.FileUploader({
					allow_multiple: true,
					make_attachments_public: false,
					on_success: async (file) => {
						await frappe.call({
							method: `${SP_LIB_API}.add`,
							args: { section: section.name, file_urls: JSON.stringify([file.file_url]), ...values },
						});
						frappe.show_alert({ message: __("Uploaded: {0}", [file.file_name]), indicator: "green" });
						this.load_tree();
					},
				});
			},
		});
		dialog.show();
	}

	new_version(row) {
		const dialog = new frappe.ui.Dialog({
			title: __("New Version of {0}", [row.title]),
			fields: [
				{ fieldname: "doc_date", label: __("Date of the File"), fieldtype: "Date" },
				{ fieldname: "notes", label: __("What Is in It or What Changed"), fieldtype: "Small Text" },
			],
			primary_action_label: __("Choose the File"),
			primary_action: (values) => {
				dialog.hide();
				new frappe.ui.FileUploader({
					allow_multiple: false,
					make_attachments_public: false,
					on_success: async (file) => {
						await frappe.call({
							method: `${SP_LIB_API}.add_version`,
							args: { name: row.name, file_url: file.file_url, ...values },
						});
						frappe.show_alert({ message: __("Uploaded: {0}", [file.file_name]), indicator: "green" });
						this.load_tree();
					},
				});
			},
		});
		dialog.show();
	}

	write_note() {
		const uploadable = this.data.sections.filter((s) => s.can_upload);
		if (!uploadable.length) {
			frappe.msgprint(__("You cannot write in any section."));
			return;
		}
		const section = this.section && this.by_name[this.section] && this.by_name[this.section].can_upload ? this.section : "";
		const dialog = new frappe.ui.Dialog({
			title: __("Write a Note"),
			fields: [
				{
					fieldname: "section",
					label: __("Section"),
					fieldtype: "Select",
					reqd: 1,
					options: uploadable.map((s) => ({ value: s.name, label: s.section_name })),
					default: section,
				},
				{ fieldname: "title", label: __("Title"), fieldtype: "Data", reqd: 1 },
				{ fieldname: "body", label: __("Note"), fieldtype: "Text Editor", reqd: 1 },
			],
			primary_action_label: __("Save"),
			primary_action: async (values) => {
				await frappe.call({ method: `${SP_LIB_API}.add_note`, args: values });
				dialog.hide();
				this.load_tree();
			},
		});
		dialog.show();
	}

	async show_versions(row) {
		const esc = frappe.utils.escape_html;
		const { message: rows } = await frappe.call({ method: `${SP_LIB_API}.versions`, args: { name: row.name } });
		const html = rows
			.map((v) => {
				const open = v.file
					? `<a target="_blank" rel="noopener" href="${esc(v.file)}">${__("Open the File")}</a>`
					: `<div class="mt-2">${frappe.dom.remove_script_and_style(v.body || "")}</div>`;
				const latest = v.is_latest ? ` <span class="indicator-pill green">${__("Latest")}</span>` : "";
				const date = v.doc_date ? ` · ${__("Date of the File")}: <bdi>${frappe.datetime.str_to_user(v.doc_date)}</bdi>` : "";
				return `<div class="border-bottom py-2">
					<b>${__("Version {0}", [v.version])}</b>${latest}
					<div class="text-muted small">${__("Uploaded on {0} by {1}", [
						`<bdi>${frappe.datetime.str_to_user(v.creation)}</bdi>`,
						esc(frappe.user.full_name(v.uploaded_by)),
					])}${date}</div>
					${v.notes ? `<div>${esc(v.notes)}</div>` : ""}
					${open}
				</div>`;
			})
			.join("");
		frappe.msgprint({ title: esc(row.title), message: html, wide: true });
	}

	kind_options() {
		return this.data.kinds.map((k) => ({ value: k, label: __(k) }));
	}
}
