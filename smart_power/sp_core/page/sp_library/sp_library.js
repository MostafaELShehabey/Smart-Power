// مكتبة سمارت باور (Smart Power Library, Eng. Mohamed, 12-12-2026): the company's data folder on the
// system. The sections on the side, as the folder's folders; the files of the section picked and of
// the sections inside it in the middle, their latest version each. Upload files, write a note, add a
// version, open the older ones. Who sees and uploads what is on the server
// (smart_power.sp_core.library).
const SP_LIB_API = "smart_power.sp_core.library";

frappe.pages["sp-library"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Smart Power Database"), single_column: true });
	wrapper.sp_library = new SPLibrary(page);
};

class SPLibrary {
	constructor(page) {
		this.page = page;
		this.section = null;
		$(`<style>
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
		</style>`).appendTo(page.main);
		this.$main = $('<div class="sp-lib"></div>').appendTo(page.main);
		this.$tree = $('<div class="sp-lib-tree"></div>').appendTo(this.$main);
		this.$files = $('<div class="sp-lib-files"></div>').appendTo(this.$main);
		this.make_bar();
		this.load_tree();
	}

	make_bar() {
		this.search = this.page.add_field({
			fieldname: "search",
			label: __("Search the title, brand, model or notes"),
			fieldtype: "Data",
			change: () => this.refresh(),
		});
		this.kind = this.page.add_field({
			fieldname: "kind",
			label: __("Kind"),
			fieldtype: "Select",
			options: [""],
			change: () => this.refresh(),
		});
		this.page.set_primary_action(__("Upload Files"), () => this.upload(), "upload");
		this.page.add_inner_button(__("Write a Note"), () => this.write_note());
	}

	async load_tree() {
		const { message } = await frappe.call({ method: `${SP_LIB_API}.tree` });
		this.data = message;
		this.by_name = {};
		message.sections.forEach((s) => (this.by_name[s.name] = s));
		this.kind.df.options = [{ value: "", label: __("All kinds") }].concat(
			message.kinds.map((k) => ({ value: k, label: __(k) }))
		);
		this.kind.refresh();
		if (message.is_manager && !this.managed) {
			this.managed = true;
			this.page.add_inner_button(__("Manage Sections"), () => frappe.set_route("List", "SP Library Section"));
		}
		this.draw_tree();
		this.refresh();
	}

	// the sections as the folder's tree: each under the one it is in, in their order
	draw_tree() {
		const esc = frappe.utils.escape_html;
		const children = {};
		this.data.sections.forEach((s) => (children[s.parent_section || ""] = children[s.parent_section || ""] || []).push(s));
		const total = (s) => s.files + (children[s.name] || []).reduce((sum, c) => sum + total(c), 0);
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
		const roots = children[""] || [];
		node(__("All Sections"), roots.reduce((sum, s) => sum + total(s), 0), null, 0);
		const walk = (s, depth) => {
			node(s.section_name, total(s), s.name, depth);
			(children[s.name] || []).forEach((c) => walk(c, depth + 1));
		};
		roots.forEach((s) => walk(s, 1));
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

	draw_files(rows) {
		const esc = frappe.utils.escape_html;
		this.$files.empty();
		const section = this.section && this.by_name[this.section];
		if (section && section.description) $(`<p class="text-muted">${esc(section.description)}</p>`).appendTo(this.$files);
		if (!rows.length) {
			$(`<p class="text-muted">${__("No files here yet.")}</p>`).appendTo(this.$files);
			return;
		}
		const $table = $(`<table class="table table-bordered table-hover">
			<thead><tr>
				<th>${__("Title")}</th><th>${__("Kind")}</th><th>${__("Brand")}</th><th>${__("Model or Series")}</th>
				<th>${__("Date of the File")}</th><th>${__("Version")}</th><th></th>
			</tr></thead><tbody></tbody></table>`).appendTo(this.$files);
		const $body = $table.find("tbody");
		rows.forEach((row) => {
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
			if (row.section !== this.section) $(`<div class="sp-lib-where">${esc(row.section_name)}</div>`).appendTo($title);
			if (row.notes) $(`<div class="sp-lib-where">${esc(row.notes)}</div>`).appendTo($title);
			$tr.append(`<td>${esc(__(row.kind))}</td><td>${esc(row.brand || "")}</td><td><bdi>${esc(row.model || "")}</bdi></td>`);
			$tr.append(`<td><bdi>${row.doc_date ? frappe.datetime.str_to_user(row.doc_date) : ""}</bdi></td>`);
			const $version = $(`<td></td>`).appendTo($tr);
			$(`<button class="btn btn-xs btn-default"></button>`)
				.text(row.versions > 1 ? __("Version {0} of {1}", [row.version, row.versions]) : __("Version {0}", [row.version]))
				.on("click", () => this.show_versions(row))
				.appendTo($version);
			const $actions = $(`<td class="text-nowrap"></td>`).appendTo($tr);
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
