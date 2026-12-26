// قاعدة بيانات سمارت باور (Smart Power Database, Eng. Mohamed, 12-12-2026): the company's data folder
// on the system. The main sections on top, as the price list's tabs (15-12-2026); no tree on the side
// (20-12-2026): the path to the section picked, each part opens its folder, then the folders inside it,
// then its files and those of the sections inside it, each group under its folder's path, the latest
// version of each. A search finds folders and files apart, each with the path it is in. Upload files,
// write a note, add a version, open the older ones; send a file to any app without opening it; the
// database manager deletes one and imports a whole folder of the device (15-12-2026). Who sees and
// uploads what is on the server (smart_power.sp_core.library).
const SP_LIB_API = "smart_power.sp_core.library";
// what a file is, read from the name of a folder it is in on the device (the company's folder names,
// not words shown on the page); under the catalogues, the folder below the category is the brand:
// solar/كتالوجات/BATTERIES/DYNESS
const SP_LIB_CATALOGUES = "كتالوجات";
const SP_LIB_FOLDER_KINDS = {
	[SP_LIB_CATALOGUES]: "Catalogue",
	SETTING: "Settings File",
	"شهادات ضمان": "Certificate",
	"شهادات اختبار": "Certificate",
	"لستة أسعار": "Supplier Price List",
	"لستة اسعار": "Supplier Price List",
	"عروض أسعار": "Price Quote",
	"عروض اسعار": "Price Quote",
	نماذج: "Template",
};
// the files' rows drawn at a time, the next ones when the end of the table comes into view: thousands at
// once froze the page for 40 seconds (24-12-2026)
const SP_LIB_ROWS = 50; // sp-allow-number: rows drawn at a time
const SP_LIB_UPLOADS_AT_ONCE = 3; // sp-allow-number: files a folder import sends at the same time
const SP_LIB_UPLOAD_QUIET_S = 120; // sp-allow-number: seconds a file may send nothing more before it is given up
const SP_LIB_QUOTES = "solar/عروض أسعار"; // the main folder of the customers' quotes (case_archive.ROOT_FOLDER)
const SP_LIB_SKIPPED = /^(desktop\.ini|thumbs\.db)$|^~\$/i; // the system's own files, never uploaded
// a file shown small beside its title, by what it is (Eng. Mohamed, 21-12-2026): a picture or a video's
// first second, else a badge in the colour of its kind
const SP_LIB_IMAGE = /^(jpe?g|png|gif|webp|bmp)$/;
const SP_LIB_VIDEO = /^(mp4|webm|mov|m4v|ogv)$/;
// the folders opened last on this device, kept to put them and their tables on top (21-12-2026)
const SP_LIB_OPENED = "sp_library_opened";
const SP_LIB_OPENED_KEPT = 300; // sp-allow-number: folders remembered
// the files that open over the page, with arrows between them (21-12-2026)
const SP_LIB_VIEW = /^(jpe?g|png|gif|webp|bmp|pdf|docx|mp4|webm|mov|m4v|ogv)$/;
const SP_LIB_DOCUMENT = /^docx$/; // shown as a page the server makes of it: a browser cannot show one
// a sheet, a document or a text: its first lines, written small (21-12-2026)
const SP_LIB_PEEK = /^(xlsx|xlsm|docx|txt|csv)$/;
const SP_LIB_BADGES = [
	[/^pdf$/, "#c0392b"],
	[/^(xlsx?|xlsm|csv)$/, "#1d6f42"],
	[/^(docx?|rtf)$/, "#2b579a"],
	[/^(pptx?)$/, "#c43e1c"],
	[/^(mp3|amr|wav|m4a|ogg|opus)$/, "#7d3c98"],
];
// the file's type in words under its preview (Eng. Mohamed, 21-12-2026): a sign, the type, its extension
const SP_LIB_TYPES = [
	[/^(jpe?g|png|gif|webp|bmp|heic|svg)$/, "🖼", "Photo", "#1f4678"],
	[/^(mp4|webm|mov|m4v|ogv|avi|mkv|3gp)$/, "🎬", "Video Clip", "#d35400"],
	[/^(mp3|amr|wav|m4a|ogg|opus|aac)$/, "🎤", "Voice Clip", "#7d3c98"],
	[/^pdf$/, "📕", "PDF File", "#c0392b"],
	[/^(xlsx?|xlsm|csv)$/, "📊", "Excel Sheet", "#1d6f42"],
	[/^(docx?|rtf)$/, "📘", "Word Document", "#2b579a"],
	[/^(pptx?)$/, "📙", "PowerPoint Slides", "#c43e1c"],
	[/^(zip|rar|7z)$/, "🗜", "Compressed Archive", "#7f8c8d"],
	[/^(dwg|dxf)$/, "📐", "CAD Drawing", "#16a085"],
	[/^(txt)$/, "📄", "Text File", "#7f8c8d"],
];

frappe.pages["sp-library"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Smart Power Database"), single_column: true });
	wrapper.sp_library = new SPLibrary(page);
};

// opened on a folder: frappe.route_options = { section } (the project's «ملف العميل», 20-12-2026)
frappe.pages["sp-library"].on_page_show = function (wrapper) {
	const section = frappe.route_options && frappe.route_options.section;
	if (!section || !wrapper.sp_library) return;
	frappe.route_options = null;
	wrapper.sp_library.go_to(section);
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
			.sp-lib-crumbs { margin-bottom: 10px; font-weight: bold; }
			.sp-lib-crumbs a { cursor: pointer; color: #1f4678; }
			.sp-lib-crumbs a:last-of-type { color: inherit; cursor: default; }
			.sp-lib-back { margin-inline-end: 10px; }
			.sp-lib-files table td, .sp-lib-files table th { vertical-align: middle; }
			.sp-lib-where { color: var(--text-muted); font-size: 12px; }
			.sp-lib-heading { font-weight: bold; color: #1f4678; margin: 12px 0 6px; }
			.sp-lib-folders { display: flex; flex-direction: column; gap: 6px; margin-bottom: 12px; }
			.sp-lib-folder { border: 1px solid var(--border-color); border-radius: 8px; padding: 6px 10px; cursor: pointer; }
			.sp-lib-folder:hover { border-color: #f2a23a; }
			.sp-lib-heading .btn.sp-lib-new { margin-inline-start: 12px; border: 1px dashed #1f4678; color: #1f4678; font-weight: bold; }
			.sp-lib-folder .sp-lib-count { color: var(--text-muted); font-size: 11px; margin-inline-start: 6px; }
			.sp-lib-folder .sp-lib-drop { margin-inline-start: 8px; color: #e03131; border: 1px solid #e03131; border-radius: 4px; background: #fff; padding: 0 6px; font-size: 12px; }
			.sp-lib-folder .sp-lib-drop:hover { color: #fff; background: #e03131; }
			.sp-lib-crumbs .btn.sp-lib-drop-here { margin-inline-start: 16px; color: #e03131; border-color: #e03131; }
			.sp-lib-crumbs .btn.sp-lib-drop-here:hover { color: #fff; background: #e03131; }
			.sp-lib-folder .sp-lib-access { margin-inline-start: 6px; color: #1f4678; border: 1px solid #1f4678; border-radius: 4px; background: #fff; padding: 0 6px; font-size: 12px; }
			.sp-lib-folder .sp-lib-access:hover { color: #fff; background: #1f4678; }
			.sp-lib-crumbs .btn.sp-lib-access-here { margin-inline-start: 8px; color: #1f4678; border-color: #1f4678; }
			.sp-lib-group td { background: var(--subtle-fg); font-weight: bold; color: #1f4678; }
			.sp-lib-path-sep { color: #f2a23a; margin: 0 4px; }
			.sp-lib-more { display: block; margin: 12px auto; }
			.sp-lib-waiting { display: flex; align-items: center; justify-content: center; gap: 12px; padding: 32px 16px;
				border: 1px dashed var(--border-color); border-radius: 8px; color: #1f4678; font-weight: bold; }
			.sp-lib-count-all { color: var(--text-muted); margin-bottom: 6px; }
			.sp-lib-thumb { width: 84px; text-align: center; }
			.sp-lib-viewer { position: fixed; inset: 0; z-index: 1060; background: rgba(15, 25, 40, 0.92); display: flex; flex-direction: column; } /* sp-allow-number: a layer and a colour */
			.sp-lib-viewer-bar { display: flex; align-items: center; gap: 12px; padding: 8px 16px; color: #fff; background: #1f4678; }
			.sp-lib-viewer-title { font-weight: bold; flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
			.sp-lib-viewer-count { direction: ltr; color: #f2a23a; font-weight: bold; }
			.sp-lib-viewer-body { flex: 1; display: flex; align-items: center; justify-content: center; padding: 12px 72px; min-height: 0; }
			.sp-lib-viewer-body img, .sp-lib-viewer-body video { max-width: 100%; max-height: 100%; object-fit: contain; background: #fff; }
			.sp-lib-viewer-body iframe { width: 100%; height: 100%; border: 0; background: #fff; }
			/* left to right: in an Arabic page the browser turns ‹ and › over, and they pointed inward */
			.sp-lib-viewer-arrow { direction: ltr; position: absolute; top: 50%; transform: translateY(-50%); width: 52px; height: 52px; border-radius: 50%; border: 0;
				background: #f2a23a; color: #fff; font-size: 34px; line-height: 1; cursor: pointer; box-shadow: 0 2px 8px rgba(0, 0, 0, 0.4); } /* sp-allow-number: a shadow */
			.sp-lib-viewer-arrow:disabled { opacity: 0.3; cursor: default; } /* sp-allow-number: dimmed */
			.sp-lib-viewer-prev { left: 10px; }
			.sp-lib-viewer-next { right: 10px; }
			.sp-lib-thumb a { position: relative; display: inline-block; }
			.sp-lib-thumb img, .sp-lib-thumb video { width: 72px; height: 54px; object-fit: cover; border-radius: 4px;
				border: 1px solid var(--border-color); background: var(--subtle-fg); display: block; }
			.sp-lib-play { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
				color: #fff; font-size: 20px; text-shadow: 0 0 4px #000; pointer-events: none; }
			.sp-lib-peek { display: block; width: 72px; height: 54px; overflow: hidden; background: #fff; border-radius: 4px;
				border: 1px solid var(--border-color); border-top: 4px solid var(--sp-peek); font-size: 5px; line-height: 6px;
				color: #333; text-align: start; padding: 1px 2px; }
			.sp-lib-peek table { border-collapse: collapse; width: 100%; table-layout: fixed; }
			.sp-lib-peek td { border: 1px solid #ddd; padding: 0 1px; white-space: nowrap; overflow: hidden; }
			.sp-lib-peek div { white-space: nowrap; overflow: hidden; }
			.sp-lib-type { display: block; margin-top: 3px; font-size: 11px; font-weight: bold; line-height: 1.3; } /* sp-allow-number: the lines of a text */
			.sp-lib-type small { display: block; font-weight: normal; color: var(--text-muted); direction: ltr; }
			.sp-lib-badge { display: inline-flex; width: 72px; height: 54px; align-items: center; justify-content: center;
				border-radius: 4px; color: #fff; font-weight: bold; font-size: 13px; }
		</style>`).appendTo(page.main);
		this.$nav = $('<ul class="nav nav-tabs sp-lib-nav"></ul>').appendTo(page.main);
		// no tree on the side (Eng. Mohamed, 20-12-2026: it confused): the tabs on top, then where you are
		this.$crumbs = $('<div class="sp-lib-crumbs"></div>').appendTo(page.main);
		this.$files = $('<div class="sp-lib-files"></div>').appendTo(page.main);
		this.make_bar();
		this.draw_loading();
		this.load_tree().catch((e) => {
			this.$files.find(".sp-lib-waiting").remove();
			throw e;
		});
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
			// not when load_tree puts the same kind back: the whole list was asked for twice
			change: () => (this.kind.get_value() || "") !== (this.asked_kind || "") && this.refresh(),
		});
		this.page.set_primary_action(__("Upload Files"), () => this.upload(), "upload");
		this.page.add_inner_button(__("Write a Note"), () => this.write_note());
		this.page.add_inner_button(__("Add a Drive Link"), () => this.add_drive_link());
	}

	async load_tree() {
		const { message } = await frappe.call({ method: `${SP_LIB_API}.tree` });
		this.data = message;
		this.by_name = {};
		this.children = {};
		this.by_folder = {}; // each section by its folder on the device
		message.sections.forEach((s) => {
			this.by_name[s.name] = s;
			if (s.local_folder) this.by_folder[s.local_folder] = s;
			(this.children[s.parent_section || ""] = this.children[s.parent_section || ""] || []).push(s);
		});
		this.order = {}; // each section's place in the tree, so files are grouped in the tree's order
		const walk = (s) => {
			this.order[s.name] = Object.keys(this.order).length;
			(this.children[s.name] || []).forEach(walk);
		};
		this.roots().forEach(walk);
		if (this.wanted) {
			this.section = this.wanted;
			this.top = this.main_of(this.wanted);
			this.wanted = null;
		}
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
			this.page.add_inner_button(__("Import a Folder from the Device"), () => this.import_folder());
			// the items of the price list with no catalogue or datasheet yet, to fill in (22-12-2026)
			this.page.add_inner_button(__("Items with No Catalogue"), () => this.missing_catalogues());
		}
		this.draw_nav();
		this.draw_crumbs();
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

	// a folder asked for from another screen: opened now, or once the sections are loaded
	go_to(name) {
		if (this.by_name && this.by_name[name]) return this.open(name);
		this.wanted = name; // a folder made since the page was opened: the sections again
		if (this.by_name) this.load_tree();
	}

	// the folders opened on this device, newest first (Eng. Mohamed, 21-12-2026): under the folders, the
	// table of the folder opened last comes on top
	opened() {
		try {
			return JSON.parse(localStorage.getItem(SP_LIB_OPENED) || "{}");
		} catch (e) {
			return {};
		}
	}

	remember(name) {
		const opened = this.opened();
		opened[name] = Date.now();
		// the last ones only, so the device keeps little
		const kept = Object.entries(opened).sort((a, b) => b[1] - a[1]).slice(0, SP_LIB_OPENED_KEPT);
		try {
			localStorage.setItem(SP_LIB_OPENED, JSON.stringify(Object.fromEntries(kept)));
		} catch (e) {
			// a browser that keeps nothing: the tree's order stays
		}
	}

	// open a section: its main section on top, the path to it over its folders and files
	open(name) {
		if (name) this.remember(name);
		this.top = name ? this.main_of(name) : null;
		this.section = name;
		this.draw_nav();
		this.draw_crumbs();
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

	// where you are: «كل الأقسام › الطاقة الشمسية › الكتالوجات», each part opens its folder
	draw_crumbs() {
		this.$crumbs.empty();
		const names = [];
		for (let s = this.by_name[this.section]; s; s = this.by_name[s.parent_section]) names.unshift(s.name);
		// back one folder: from الكتالوجات to الطاقة الشمسية, not to the start (Eng. Mohamed, 20-12-2026)
		if (names.length) {
			const up = names.length > 1 ? names[names.length - 1 - 1] : null;
			$(`<button class="btn btn-default btn-sm sp-lib-back">→ ${__("Back")}</button>`)
				.attr("title", up ? this.by_name[up].section_name : __("All Sections"))
				.on("click", () => this.open(up))
				.appendTo(this.$crumbs);
		}
		[null, ...names].forEach((name, i) => {
			if (i) $('<span class="sp-lib-path-sep">›</span>').appendTo(this.$crumbs);
			$("<a></a>")
				.text(name ? this.by_name[name].section_name : __("All Sections"))
				.on("click", () => name !== this.section && this.open(name))
				.appendTo(this.$crumbs);
		});
		// the folder you stand in deleted from here too, by the manager (Eng. Mohamed, 21-12-2026)
		if (this.section && this.data.is_manager) {
			$(`<button class="btn btn-default btn-sm sp-lib-drop-here">🗑 ${__("Delete This Folder")}</button>`)
				.on("click", () => this.remove_folder(this.by_name[this.section]))
				.appendTo(this.$crumbs);
		}
		// in «عروض الأسعار»: the same window as the quotes list's (Eng. Mohamed, 24-12-2026)
		if (this.section && this.folder_of(this.section)?.startsWith(SP_LIB_QUOTES) && sp.outside_quote.allowed()) {
			$(`<button class="btn btn-default btn-sm">📄 ${__("Add a Quote Made Outside")}</button>`)
				.on("click", () => sp.outside_quote.open())
				.appendTo(this.$crumbs);
		}
		if (this.section && this.data.is_admin) {
			$(`<button class="btn btn-default btn-sm sp-lib-access-here">🔒 ${__("Permissions")}</button>`)
				.on("click", () => this.folder_access(this.by_name[this.section]))
				.appendTo(this.$crumbs);
		}
		const section = this.section && this.by_name[this.section];
		this.page.btn_primary.prop("disabled", !(section && section.can_upload));
		this.page.btn_primary.attr("title", section ? "" : __("Pick the section to upload to"));
	}

	async refresh() {
		if (!this.data) return; // load_tree asks for the files once the folders are known
		const args = { section: this.section, search: this.search.get_value(), kind: this.kind.get_value() };
		this.asked_kind = args.kind;
		const view = JSON.stringify(args);
		const asked = (this.asked = {}); // the last one asked for
		// another folder: its folders at once, before its files come
		if (this.view !== view) this.draw_waiting();
		let rows;
		try {
			rows = (await frappe.call({ method: `${SP_LIB_API}.files`, args })).message || [];
		} catch (e) {
			if (this.asked === asked) this.$files.find(".sp-lib-waiting").remove();
			throw e;
		}
		if (this.asked !== asked) return; // a late answer is not drawn over the folder opened after it
		// the same list again, after a delete or an upload: as far down as it was drawn
		this.draw_files(rows, this.view === view ? this.drawn : 0);
		this.view = view;
	}

	draw_waiting() {
		this.view = null;
		this.clear_files();
		if (!(this.search.get_value() || "").trim()) this.draw_folders_in();
		this.draw_loading();
	}

	// said until the first files are drawn (24-12-2026); the folders over it open meanwhile
	draw_loading() {
		$('<div class="sp-lib-waiting" role="status"><span class="spinner-border spinner-border-sm" aria-hidden="true"></span></div>')
			.append($("<span></span>").text(__("The files are loading, one moment...")))
			.appendTo(this.$files);
	}

	clear_files() {
		if (this.seen) this.seen.disconnect(); // the rows that go are not watched any more
		this.seen = null;
		this.$files.empty();
		const section = this.section && this.by_name[this.section];
		if (section && section.description) $('<p class="text-muted"></p>').text(section.description).appendTo(this.$files);
	}

	// with no side tree, the folders are the way in: the main sections when none is picked
	draw_folders_in() {
		const open = this.section && this.by_name[this.section];
		const folders = this.section ? this.children[this.section] || [] : this.roots();
		const can_make = open ? !!open.can_upload : !!this.data.is_manager;
		this.draw_folders(folders, __("Folders in It"), false, can_make);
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

	// one under the other, the folder opened last on top, then the one opened before it (Eng. Mohamed,
	// 24-12-2026). A folder opened inside another counts for it too. Those not opened yet stay in the
	// tree's order under them; the main sections keep the order of their tabs.
	newest_opened(folders) {
		const last = {};
		Object.entries(this.opened()).forEach(([name, when]) => {
			for (let s = this.by_name[name]; s; s = this.by_name[s.parent_section]) {
				last[s.name] = Math.max(last[s.name] || 0, when);
			}
		});
		const at = (s) => (s.parent_section ? last[s.name] || 0 : 0);
		return [...folders].sort((a, b) => at(b) - at(a));
	}

	draw_folders(folders, title, found, can_make) {
		if (!folders.length && !can_make) return;
		const $heading = $(`<div class="sp-lib-heading"></div>`).text(title).appendTo(this.$files);
		// a new folder in the one open, by who uploads to it (Eng. Mohamed, 21-12-2026)
		if (can_make) {
			$(`<button class="btn btn-xs btn-default sp-lib-new"></button>`)
				.text(`📁+ ${__("New Folder")}`)
				.attr("title", __("Make a folder here, then upload files to it"))
				.on("click", () => this.new_folder())
				.appendTo($heading);
		}
		const $folders = $(`<div class="sp-lib-folders"></div>`).appendTo(this.$files);
		this.newest_opened(folders).forEach((s) => {
			const $folder = $(`<div class="sp-lib-folder">📁 ${found ? this.path_html(s.name) : frappe.utils.escape_html(s.section_name)}
				<span class="sp-lib-count">${__("{0} files in it", [this.total(s)])}</span></div>`)
				.on("click", () => {
					if (found) this.search.set_value("");
					this.open(s.name);
				})
				.appendTo($folders);
			// any folder deleted by the database manager, as a file is (Eng. Mohamed, 21-12-2026)
			if (this.data.is_manager) {
				$(`<button class="sp-lib-drop">🗑 ${__("Delete")}</button>`)
					.attr("title", __("Delete the folder"))
					.on("click", (e) => {
						e.stopPropagation();
						this.remove_folder(s);
					})
					.appendTo($folder);
			}
			// who sees it, set by the admin on every folder (Eng. Mohamed, 22-12-2026)
			if (this.data.is_admin) {
				$(`<button class="sp-lib-access">🔒 ${__("Permissions")}</button>`)
					.attr("title", __("Who sees this folder and who uploads to it"))
					.on("click", (e) => {
						e.stopPropagation();
						this.folder_access(s);
					})
					.appendTo($folder);
			}
		});
	}

	draw_files(rows, at_least) {
		this.clear_files();
		this.drawn = 0;
		const term = (this.search.get_value() || "").trim().toLowerCase();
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
			this.draw_folders_in();
			if (!rows.length) {
				$(`<p class="text-muted">${__("No files here yet.")}</p>`).appendTo(this.$files);
				return;
			}
		}
		if (rows.length > SP_LIB_ROWS) {
			const all = __("{0} files here: the rest appear as you scroll down.", [rows.length]);
			$('<div class="sp-lib-count-all"></div>').text(all).appendTo(this.$files);
		}
		const $table = $(`<table class="table table-bordered table-hover">
			<thead><tr>
				<th>${__("Title")}</th><th>${__("Preview")}</th>
				<th>${__("Date of the File")}</th><th>${__("Registered On")}</th><th>${__("Version")}</th><th></th>
			</tr></thead><tbody></tbody></table>`).appendTo(this.$files);
		this.$body = $table.find("tbody");
		// grouped by their folder, in the tree's order, the folder's path over each group
		const end = Object.keys(this.order).length;
		const place = (r) => (r.section in this.order ? this.order[r.section] : end);
		// the folder opened last on top, then the others in the tree's order (21-12-2026); the one open now
		// is not counted, so coming back up from a folder puts that folder's table first
		const opened = this.opened();
		const last = (r) => (r.section === this.section ? 0 : opened[r.section] || 0);
		// in each folder the newest file on top, by the date of the file (Eng. Mohamed, 21-12-2026)
		const { compare } = new Intl.Collator(); // as localeCompare, made once for the whole list
		rows.sort(
			(a, b) =>
				last(b) - last(a) ||
				place(a) - place(b) ||
				compare(b.doc_date || "", a.doc_date || "") ||
				compare(a.title, b.title)
		);
		this.shown = rows; // the order the viewer's arrows follow: all of them, drawn or not
		this.group = null;
		this.$more = $('<button class="btn btn-default btn-sm sp-lib-more"></button>')
			.on("click", () => this.draw_more())
			.appendTo(this.$files);
		this.draw_more(at_least);
	}

	// the next files of the list, then the ones after them once the button under the table is seen
	draw_more(at_least) {
		const next = this.shown.slice(this.drawn, this.drawn + Math.max(at_least || 0, SP_LIB_ROWS));
		this.drawn += next.length;
		this.draw_rows(next);
		if (this.drawn >= this.shown.length) {
			this.$more.remove();
			return;
		}
		this.$more.text(__("Show more files ({0} of {1})", [this.drawn, this.shown.length]));
		this.when_seen(this.$more[0], () => this.draw_more());
	}

	draw_rows(rows) {
		const esc = frappe.utils.escape_html;
		const $body = $(document.createDocumentFragment()); // put in the page once, not row by row
		rows.forEach((row) => {
			if (row.section !== this.group) {
				this.group = row.section;
				$(`<tr class="sp-lib-group"><td colspan="6">📁 ${this.path_html(row.section) || esc(row.section_name)}</td></tr>`)
					.css("cursor", "pointer")
					.on("click", () => this.open(row.section))
					.appendTo($body);
			}
			const $tr = $("<tr></tr>").appendTo($body);
			const $title = $("<td></td>").appendTo($tr);
			if (row.file) {
				const $link = $(`<a target="_blank" rel="noopener"></a>`).attr("href", row.file).text(row.title).appendTo($title);
				this.open_on_press($link, row);
			} else if (row.drive_link) {
				$(`<a target="_blank" rel="noopener"></a>`).attr("href", row.drive_link).text(row.title).appendTo($title);
			} else {
				$(`<a href="#"></a>`)
					.text(row.title)
					.on("click", (e) => {
						e.preventDefault();
						this.show_versions(row);
					})
					.appendTo($title);
			}
			// the quote agreed with the customer, among all the versions in the folder (24-12-2026)
			if (row.agreed) $title.append(` <span class="indicator-pill green">${__("Agreed Quote")}</span>`);
			// the brand and model under the title when there are any: the columns were empty for most files
			const made = [row.brand, row.model].filter(Boolean).join(" · ");
			if (made) $('<div class="sp-lib-where"></div>').append($("<bdi></bdi>").text(made)).appendTo($title);
			if (row.notes) $(`<div class="sp-lib-where">${esc(row.notes)}</div>`).appendTo($title);
			$tr.append(this.preview(row));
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
			// the items of the price list a catalogue or datasheet is for (Eng. Mohamed, 22-12-2026)
			if (["Catalogue", "Datasheet"].includes(row.kind) && (can_upload || row.items)) {
				$(`<button class="btn btn-xs btn-default mr-1"></button>`)
					.text(row.items ? __("Items ({0})", [row.items]) : `🔗 ${__("Items")}`)
					.attr("title", __("The items of the price list this file is for"))
					.on("click", () => this.file_items(row, can_upload))
					.appendTo($actions);
			}
			$(`<a class="btn btn-xs btn-default"></a>`)
				.attr("href", `/desk/sp-library-file/${encodeURIComponent(row.name)}`)
				.text(__("Details"))
				.appendTo($actions);
			// who uploads to the folder deletes there too, but not in a customer's folder (Eng. Mohamed, 22-12-2026)
			if (this.data.is_manager || (this.by_name[row.section] || {}).can_delete) {
				$(`<button class="btn btn-xs btn-danger ml-1"></button>`)
					.text(__("Delete"))
					.on("click", () => this.remove(row))
					.appendTo($actions);
			}
		});
		this.$body.append($body);
	}

	async missing_catalogues() {
		const esc = frappe.utils.escape_html;
		const items = (await frappe.call({ method: "smart_power.sp_core.catalogue_links.missing" })).message || [];
		const groups = {};
		items.forEach((it) => (groups[it.item_group] = groups[it.item_group] || []).push(it));
		const body = Object.keys(groups)
			.map(
				(g) => `<h5 style="margin-top:12px">${esc(g)} (${groups[g].length})</h5>` +
					groups[g]
						.map((it) => `<div><a href="/desk/item/${encodeURIComponent(it.name)}">${esc(it.item_name || it.name)}</a> <span class="text-muted">${esc(it.brand || "")}</span></div>`)
						.join("")
			)
			.join("");
		const dialog = new frappe.ui.Dialog({ title: __("Items with No Catalogue ({0})", [items.length]), size: "large" });
		$(dialog.body).html(
			`<p class="text-muted">${__("Upload the catalogue or datasheet to its folder in «الكتالوجات», then tie it to the item from «Items».")}</p>${body}`
		);
		dialog.show();
	}

	// the items of the price list a catalogue or datasheet is for: those of its brand with its model in
	// the file's name first and ticked for a first tie; another item is added by its code. Who only
	// sees the folder sees the items (Eng. Mohamed, 22-12-2026).
	async file_items(row, can_edit) {
		const esc = frappe.utils.escape_html;
		const call = (method, args) => frappe.call({ method: `smart_power.sp_core.catalogue_links.${method}`, args });
		if (!can_edit) {
			const items = (await call("file_items", { name: row.name })).message || [];
			frappe.msgprint({
				title: __("Items of {0}", [esc(row.title)]),
				message: items
					.map((it) => `<div><a href="/desk/item/${encodeURIComponent(it.name)}">${esc(it.item_name || it.name)}</a></div>`)
					.join(""),
			});
			return;
		}
		const offered = (await call("suggest", { name: row.name })).message || [];
		const first = !offered.some((it) => it.linked);
		const ticked = new Set(offered.filter((it) => it.linked || (first && it.match)).map((it) => it.name));
		const dialog = new frappe.ui.Dialog({
			title: __("Items of {0}", [row.title]),
			size: "large",
			fields: [
				{ fieldtype: "HTML", fieldname: "list" },
				{ fieldtype: "Link", fieldname: "more", options: "Item", label: __("Another Item") },
			],
			primary_action_label: __("Save"),
			primary_action: async () => {
				await call("link_items", { name: row.name, items: [...ticked] });
				dialog.hide();
				frappe.show_alert({ message: __("Saved"), indicator: "green" });
				this.refresh();
			},
		});
		const draw = () => {
			const $list = $(dialog.fields_dict.list.wrapper).empty();
			$list.append(`<p class="text-muted">${__("Tick the items this file is for. Those with its model in its name come first.")}</p>`);
			offered.forEach((it) => {
				const $line = $(`<label class="d-block" style="margin-bottom:4px"><input type="checkbox"> </label>`).appendTo($list);
				$line
					.find("input")
					.prop("checked", ticked.has(it.name))
					.on("change", (e) => (e.target.checked ? ticked.add(it.name) : ticked.delete(it.name)));
				$line.append($("<bdi></bdi>").text([it.item_name || it.name, it.item_group].filter(Boolean).join(" — ")));
				if (it.match) $line.append(` <span class="indicator-pill green">${__("Its model")}</span>`);
			});
		};
		dialog.fields_dict.more.df.onchange = () => {
			const code = dialog.get_value("more");
			if (code && !offered.some((it) => it.name === code)) offered.unshift({ name: code, item_name: code });
			if (code) ticked.add(code);
			dialog.set_value("more", "");
			draw();
		};
		draw();
		dialog.show();
	}

	// to WhatsApp, Drive, mail or any app of the device, the file not opened: a phone's share sheet, or
	// our window of ways on a computer (sp.send_file; its share sheet opened WhatsApp's Windows program,
	// which stayed on its first screen, Eng. Mohamed, 24-12-2026).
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
		if (!sp.on_phone()) {
			sp.send_file(file, null, row.file);
			return;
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

	// what a file put in this folder of the device is: its kind, from the folders it is in, and under
	// the catalogues its brand, the section of the folder below the category (or that folder's name)
	guess(folder) {
		const parts = (folder || "").split("/");
		const kind = Object.keys(SP_LIB_FOLDER_KINDS).find((f) => parts.includes(f));
		const at = parts.indexOf(SP_LIB_CATALOGUES);
		const brand_at = at + 1 + 1; // the category, then the brand
		let brand = "";
		if (at >= 0 && parts.length > brand_at) {
			const brand_folder = parts.slice(0, brand_at + 1).join("/");
			brand = (this.by_folder[brand_folder] || {}).section_name || parts[brand_at];
		}
		return { kind: kind ? SP_LIB_FOLDER_KINDS[kind] : "File", brand };
	}

	// the section's folder on the device, or the one of the section it is in
	folder_of(name) {
		for (let s = this.by_name[name]; s; s = this.by_name[s.parent_section]) if (s.local_folder) return s.local_folder;
		return "";
	}

	// the details of the files to upload, then the files: each its own record, titled by its name.
	// The kind and the brand are filled from the folder (a catalogue of Dyness in its folder).
	upload() {
		const section = this.by_name[this.section];
		if (!section || !section.can_upload) return;
		// a section made by hand has no folder: it is taken as a folder of that name in its parent's
		const folder =
			section.local_folder || [this.folder_of(section.parent_section), section.section_name].filter(Boolean).join("/");
		const guess = this.guess(folder);
		const dialog = new frappe.ui.Dialog({
			title: __("Upload to {0}", [section.section_name]),
			fields: [
				{ fieldname: "kind", label: __("Kind"), fieldtype: "Select", options: this.kind_options(), default: guess.kind },
				{ fieldname: "brand", label: __("Brand"), fieldtype: "Data", default: guess.brand },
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

	// --- a folder of the device, imported whole --------------------------------------------------
	// Each file goes to the section of its folder (a folder with no section yet gets one, in the
	// section of the folder it is in), dated the day it was saved on the device, its kind and brand
	// read from its folders. A file already there (the same name in the section, or the same content),
	// too large for the server, or in a folder left out of the database is passed over and said at
	// the end. It can be run again: what is already there is passed over.
	import_folder() {
		const $input = $('<input type="file" webkitdirectory multiple style="display: none">').appendTo(document.body);
		$input.on("change", () => {
			const files = Array.from($input[0].files);
			$input.remove();
			if (files.length) this.place_folder(files);
		});
		$input[0].click();
	}

	// which section the folder picked is: the one with that folder; the company's whole data folder,
	// whose folders are the main sections; or, two of that name (the catalogues of the solar and of
	// the power), the one the user picks
	place_folder(files) {
		const root = files[0].webkitRelativePath.split("/")[0];
		// a folder open: the import goes into it, never asked (Eng. Mohamed, 21-12-2026). The folder
		// picked is that one itself, a folder of that name already in it, or a new folder in it.
		const open = this.section && this.by_name[this.section];
		if (open && open.can_upload && open.local_folder && this.by_folder[open.local_folder] === open) {
			const own = open.local_folder;
			if (open.section_name === root || own.split("/").pop() === root) return this.import_files(files, own);
			const child = (this.children[open.name] || []).find((s) => s.section_name === root && s.local_folder);
			return this.import_files(files, child ? child.local_folder : `${own}/${root}`);
		}
		const folders = Object.keys(this.by_folder);
		const anchors = folders.filter((f) => f === root || f.endsWith(`/${root}`));
		if (anchors.length === 1) return this.import_files(files, anchors[0]);
		if (!anchors.length) {
			const tops = new Set(folders.map((f) => f.split("/")[0]));
			if (files.some((f) => tops.has(f.webkitRelativePath.split("/")[1]))) return this.import_files(files, "");
			frappe.msgprint(__("No section of the database is the folder «{0}».", [root]));
			return;
		}
		const options = anchors.map((f) => ({ value: f, label: this.path(this.by_folder[f].name).join(" › ") }));
		const dialog = new frappe.ui.Dialog({
			title: __("Where Does «{0}» Go?", [root]),
			fields: [{ fieldname: "folder", label: __("Section"), fieldtype: "Select", options, reqd: 1 }],
			primary_action_label: __("Import"),
			primary_action: ({ folder }) => {
				dialog.hide();
				this.import_files(files, folder);
			},
		});
		dialog.show();
	}

	async import_files(files, base) {
		const left_out = new Set(this.data.left_out || []);
		const max = frappe.boot.max_file_size;
		const report = { done: 0, there: 0, large: [], left: [], failed: [] };
		const jobs = [];
		files.forEach((file) => {
			const parts = file.webkitRelativePath.split("/");
			const name = parts.pop();
			if (SP_LIB_SKIPPED.test(name)) return;
			if (left_out.has(name) || parts.some((p) => left_out.has(p))) report.left.push(file.webkitRelativePath);
			else if (max && file.size > max) report.large.push(file.webkitRelativePath);
			else jobs.push({ file, name, folder: [base, ...parts.slice(1)].filter(Boolean).join("/") });
		});
		// two files of one name in a folder, a PDF and its sheet, are two records: each titled with its
		// kind («… (PDF)», «… (XLSX)»), not taken for one already there (Eng. Mohamed, 21-12-2026)
		const stem = (name) => name.replace(/\.[^.]+$/, "").trim();
		const named = {};
		jobs.forEach((j) => {
			const key = `${j.folder}/${stem(j.name)}`;
			named[key] = (named[key] || 0) + 1;
		});
		jobs.forEach((j) => {
			const ext = (j.name.match(/\.([^.]+)$/) || [])[1];
			j.title = named[`${j.folder}/${stem(j.name)}`] > 1 && ext ? `${stem(j.name)} (${ext.toUpperCase()})` : stem(j.name);
		});
		const there = new Set((await this.post("files", {})).map((r) => `${r.section}/${r.title}`));
		const making = {};
		const section_of = (folder) => {
			if (this.by_folder[folder]) return Promise.resolve(this.by_folder[folder].name);
			if (!making[folder]) {
				const parts = folder.split("/");
				const name = parts.pop();
				making[folder] = parts.length
					? section_of(parts.join("/")).then((parent) =>
							frappe.db
								.insert({ doctype: "SP Library Section", section_name: name, parent_section: parent, local_folder: folder })
								.then((doc) => {
									if (!doc) throw new Error(__("The folder «{0}» could not be made in the database.", [name]));
									return doc.name;
								})
					  )
					: Promise.reject(new Error(__("No section of the database is the folder «{0}».", [name])));
			}
			return making[folder];
		};
		let stopped = false;
		const dialog = new frappe.ui.Dialog({
			title: __("Importing the Folder"),
			fields: [{ fieldname: "state", fieldtype: "HTML" }],
			primary_action_label: __("Stop"),
			primary_action: () => {
				stopped = true;
			},
		});
		// the files on their way, each with how much of it is sent (Eng. Mohamed, 21-12-2026)
		const sending = new Map();
		const show = () => {
			const esc = frappe.utils.escape_html;
			const done = __("{0} of {1} files uploaded", [report.done, jobs.length]);
			const passed = __("Already there: {0}. Could not upload: {1}.", [report.there, report.failed.length]);
			const now = [...sending.values()]
				.map((s) => `<div class="text-muted small"><bdi>${esc(s.path)}</bdi> — ${s.percent}%</div>`)
				.join("");
			dialog.fields_dict.state.$wrapper.html(`<p><b>${done}</b></p><p>${passed}</p>${now}`);
		};
		// closed by the user, the import stops; closed when it is done, it was not stopped (21-12-2026)
		let finished = false;
		const stop_all = () => {
			stopped = true;
			sending.forEach((s) => s.xhr.abort());
		};
		dialog.set_primary_action(__("Stop"), stop_all);
		dialog.onhide = () => {
			if (!finished) stop_all();
		};
		dialog.show();
		show();
		// one file sent, its progress shown; a file nothing more of is sent for a while is given up, so
		// one stuck upload no longer holds the import (Eng. Mohamed, 21-12-2026: it stood at 194 of 426)
		const send = (job) =>
			new Promise((resolve, reject) => {
				const xhr = new XMLHttpRequest();
				const state = { path: job.file.webkitRelativePath, percent: 0, xhr };
				let quiet;
				const wait = () => {
					clearTimeout(quiet);
					quiet = setTimeout(() => {
						// said before the abort, which says «Stopped» itself
						reject(new Error(__("Nothing more of it was sent for {0} seconds.", [SP_LIB_UPLOAD_QUIET_S])));
						xhr.abort();
					}, SP_LIB_UPLOAD_QUIET_S * 1000); // sp-allow-number: milliseconds in a second
				};
				const end = () => {
					clearTimeout(quiet);
					sending.delete(xhr);
					show();
				};
				sending.set(xhr, state);
				xhr.open("POST", "/api/method/upload_file");
				xhr.setRequestHeader("X-Frappe-CSRF-Token", frappe.csrf_token);
				xhr.setRequestHeader("Accept", "application/json");
				xhr.upload.onprogress = (e) => {
					wait();
					if (e.lengthComputable) state.percent = Math.floor((e.loaded / e.total) * 100); // sp-allow-number: percent
					show();
				};
				xhr.upload.onload = wait; // all sent: the server's answer is waited for as long
				xhr.onload = () => {
					end();
					let answer = {};
					let said = "";
					try {
						answer = JSON.parse(xhr.responseText) || {};
						said = JSON.parse(answer._server_messages || "[]")
							.map((m) => JSON.parse(m).message)
							.join(" ");
					} catch {
						// not JSON: the status says it
					}
					if (xhr.status === 200 && answer.message) return resolve(answer.message.file_url); // sp-allow-number: HTTP OK
					if (xhr.status === 413) return reject(new Error(__("Too large for the server"))); // sp-allow-number: HTTP too large
					// a deadlock has no message, only its exception: plain words, never read as JSON (that error
					// was thrown here, the file was never answered for and the import stood still)
					reject(new Error(String(said || answer.exception || answer.exc_type || xhr.statusText || xhr.status)));
				};
				xhr.onerror = () => {
					end();
					reject(new Error(__("The connection was cut")));
				};
				xhr.onabort = () => {
					end();
					reject(new Error(__("Stopped")));
				};
				const form = new FormData();
				form.append("file", job.file, job.name);
				form.append("is_private", 1);
				wait();
				xhr.send(form);
			});
		const one = async (job) => {
			const { file, folder, title } = job;
			const section = await section_of(folder);
			if (there.has(`${section}/${title}`)) {
				report.there++;
				return;
			}
			// two uploads saving at once can meet in the database («Record has changed since last read»):
			// the file is sent once more before it is counted as not uploaded
			let file_url;
			try {
				file_url = await send(job);
			} catch (e) {
				if (stopped || !/changed since last read|deadlock|connection was cut/i.test(String(e.message))) throw e;
				file_url = await send(job);
			}
			const guess = this.guess(folder);
			const doc_date = frappe.datetime.obj_to_str(new Date(file.lastModified));
			await this.post("add", { section, file_urls: JSON.stringify([file_url]), ...guess, doc_date, title });
			there.add(`${section}/${title}`);
			report.done++;
		};
		let next = 0;
		const worker = async () => {
			while (!stopped && next < jobs.length) {
				const job = jobs[next++];
				try {
					await one(job);
				} catch (e) {
					// a refusal with no words (a folder not made) is said too, and never ends the import: it once
					// ended all three uploads at once (Eng. Mohamed, 21-12-2026)
					const said = String((e && e.message) || e || __("The server refused it"));
					// the same content already in the section is refused by the server: it is there
					if (/already|موجود/i.test(said)) report.there++;
					else if (!stopped) report.failed.push(`${job.file.webkitRelativePath}: ${said}`);
				}
				show();
			}
		};
		await Promise.all(Array.from({ length: SP_LIB_UPLOADS_AT_ONCE }, worker));
		finished = true;
		dialog.hide();
		this.import_report(report, jobs.length, stopped);
		this.load_tree();
	}

	import_report(report, total, stopped) {
		const esc = frappe.utils.escape_html;
		const list = (title, rows) =>
			rows.length ? `<p><b>${title}</b></p><ul>${rows.map((r) => `<li><bdi>${esc(r)}</bdi></li>`).join("")}</ul>` : "";
		frappe.msgprint({
			title: stopped ? __("Import Stopped") : __("Import Done"),
			indicator: report.failed.length ? "orange" : "green",
			message:
				`<p>${__("{0} of {1} files uploaded", [report.done, total])}</p>` +
				`<p>${__("Already there: {0}. Could not upload: {1}.", [report.there, report.failed.length])}</p>` +
				(total && report.there === total ? `<p><b>${__("Nothing new: every file of the folder is in the database already, by its name or by the same content.")}</b></p>` : "") +
				list(__("Larger than 100 MB: put them on the Drive, then «Add a Drive Link» in their folder ({0})", [report.large.length]), report.large) +
				list(__("Left out of the database ({0})", [report.left.length]), report.left) +
				list(__("Could not upload ({0})", [report.failed.length]), report.failed),
		});
	}

	// a call to the server whose refusal is given back, not shown: an import goes on past it
	async post(method, args) {
		const body = new URLSearchParams();
		Object.entries(args).forEach(([k, v]) => body.append(k, v == null ? "" : v));
		const res = await fetch(`/api/method/${SP_LIB_API}.${method}`, {
			method: "POST",
			headers: { "X-Frappe-CSRF-Token": frappe.csrf_token, Accept: "application/json" },
			body,
		});
		const data = await res.json();
		if (!res.ok) {
			const messages = JSON.parse(data._server_messages || "[]").map((m) => JSON.parse(m).message);
			throw new Error(messages.join(" ") || data.exception || res.statusText);
		}
		return data.message;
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

	// a file larger than the server takes (100 MB) stays on the Drive, its link here, in the folder open
	// (Eng. Mohamed, 21-12-2026): its name with the extension, so its type is seen
	add_drive_link() {
		const open = this.section && this.by_name[this.section];
		if (!open || !open.can_upload) {
			frappe.msgprint(__("Open the folder the file goes in first."));
			return;
		}
		const dialog = new frappe.ui.Dialog({
			title: __("Add a Drive Link in {0}", [this.path(open.name).join(" › ")]),
			fields: [
				{ fieldname: "title", label: __("File Name"), fieldtype: "Data", reqd: 1, description: __("With its extension: «video.mp4», «offer.pdf»") },
				{ fieldname: "drive_link", label: __("Link on the Drive"), fieldtype: "Data", options: "URL", reqd: 1 },
				{ fieldname: "doc_date", label: __("Date of the File"), fieldtype: "Date" },
				{ fieldname: "notes", label: __("Notes"), fieldtype: "Small Text" },
			],
			primary_action_label: __("Save"),
			primary_action: async (values) => {
				await frappe.call({ method: `${SP_LIB_API}.add_link`, type: "POST", args: { section: open.name, ...values } });
				dialog.hide();
				this.load_tree();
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

	// A picture, a PDF or a video opens over the page, with arrows to the file before and after it in
	// the list as it is shown, so the next file is seen without closing this one (Eng. Mohamed,
	// 21-12-2026). The keyboard's arrows move too (← the next, as the page reads right to left), Esc
	// closes; a press with Ctrl, or the middle button, still opens the file in a new tab.
	viewable(row) {
		return !!row.file && SP_LIB_VIEW.test(row.file.split(".").pop().toLowerCase());
	}

	open_on_press($link, row) {
		if (!this.viewable(row)) return;
		$link.on("click", (e) => {
			if (e.ctrlKey || e.metaKey || e.shiftKey || e.button) return;
			e.preventDefault();
			this.view_file(row);
		});
	}

	// a Word document as a page (smart_power.sp_core.library.as_html), in a frame that runs no script; its
	// links open in a new tab (21-12-2026)
	async show_document(row, $body) {
		$body.html(`<p class="text-white">${__("Opening the document…")}</p>`);
		const { message } = await frappe.call({ method: `${SP_LIB_API}.as_html`, args: { name: row.name } });
		if ($body.data("showing") !== row.name || !$body.closest("body").length) return; // moved on, or closed
		if (!message || !message.html) {
			$body.html(`<p class="text-white">${__("This document cannot be shown here: open it in a new tab to download it.")}</p>`);
			return;
		}
		const page = `<!DOCTYPE html><html><head><meta charset="utf-8"><base target="_blank"><style>
			body { font-family: Calibri, Arial, sans-serif; font-size: 15px; line-height: 1.5; margin: 24px auto; max-width: 820px; /* sp-allow-number: the lines of a text */
				padding: 0 24px; color: #222; } p, li, td, th, h1, h2, h3, h4 { unicode-bidi: plaintext; text-align: start; }
			h1, h2, h3, h4 { color: #1f4678; } table { border-collapse: collapse; margin: 8px 0; }
			td, th { border: 1px solid #ccc; padding: 4px 8px; } img { max-width: 100%; height: auto; }
		</style></head><body dir="auto">${message.html}</body></html>`;
		$body.empty();
		$('<iframe sandbox="allow-popups allow-popups-to-escape-sandbox"></iframe>')
			.attr("title", row.title)
			.attr("srcdoc", page)
			.appendTo($body);
	}

	view_file(row) {
		const list = this.shown.filter((r) => this.viewable(r));
		let at = Math.max(0, list.findIndex((r) => r.name === row.name));
		const esc = frappe.utils.escape_html;
		this.$viewer && this.$viewer.remove();
		const $viewer = (this.$viewer = $(`<div class="sp-lib-viewer" role="dialog" aria-modal="true">
			<div class="sp-lib-viewer-bar">
				<span class="sp-lib-viewer-title"></span>
				<span class="sp-lib-viewer-count"></span>
				<a class="btn btn-sm btn-default sp-lib-viewer-tab" target="_blank" rel="noopener">${esc(__("Open in a New Tab"))}</a>
				<button class="btn btn-sm btn-default sp-lib-viewer-close" title="${esc(__("Close"))}">✕</button>
			</div>
			<div class="sp-lib-viewer-body"></div>
			<button class="sp-lib-viewer-arrow sp-lib-viewer-prev" title="${esc(__("Previous File"))}">‹</button>
			<button class="sp-lib-viewer-arrow sp-lib-viewer-next" title="${esc(__("Next File"))}">›</button>
		</div>`).appendTo(document.body));
		const show = () => {
			const r = list[at];
			const type = r.file.split(".").pop().toLowerCase();
			$viewer.find(".sp-lib-viewer-title").text(r.title);
			$viewer.find(".sp-lib-viewer-count").text(`${at + 1} / ${list.length}`);
			$viewer.find(".sp-lib-viewer-tab").attr("href", r.file);
			$viewer.find(".sp-lib-viewer-prev").prop("disabled", at === 0);
			$viewer.find(".sp-lib-viewer-next").prop("disabled", at === list.length - 1);
			const $body = $viewer.find(".sp-lib-viewer-body").empty();
			$body.data("showing", r.name); // a document that comes late is not shown over the next file
			if (SP_LIB_IMAGE.test(type)) $("<img alt=\"\">").attr("src", r.file).appendTo($body);
			else if (SP_LIB_VIDEO.test(type)) $("<video controls playsinline></video>").attr("src", r.file).appendTo($body);
			else if (SP_LIB_DOCUMENT.test(type)) this.show_document(r, $body);
			else $("<iframe></iframe>").attr("src", r.file).attr("title", r.title).appendTo($body);
		};
		const step = (by) => {
			if (at + by < 0 || at + by >= list.length) return;
			at += by;
			show();
		};
		const close = () => {
			$(document).off("keydown.sp_lib_viewer");
			$viewer.remove();
			if (this.$viewer === $viewer) this.$viewer = null;
		};
		// the older file (the next down the table) on the right, the newer on the left (Eng. Mohamed, 21-12-2026)
		$viewer.find(".sp-lib-viewer-prev").on("click", () => step(-1));
		$viewer.find(".sp-lib-viewer-next").on("click", () => step(1));
		$viewer.find(".sp-lib-viewer-close").on("click", close);
		$(document).on("keydown.sp_lib_viewer", (e) => {
			if (e.key === "Escape") close();
			else if (e.key === "ArrowRight") step(1);
			else if (e.key === "ArrowLeft") step(-1);
			else return;
			e.preventDefault();
		});
		frappe.router.once("change", close); // leaving the page closes it
		show();
	}

	// what is in the file, small, in place of the kind's word (Eng. Mohamed, 21-12-2026): a picture's
	// small copy, a video's first second (fetched when its row comes into view), else a badge with its
	// type; the kind stays in the hover text. A press opens the file.
	preview(row) {
		const $td = $('<td class="sp-lib-thumb"></td>').attr("title", __(row.kind));
		// a file larger than the server takes, kept on the Drive: a press opens its link (21-12-2026)
		if (!row.file && row.drive_link) {
			const ext = (row.title.match(/\.([^.]+)$/) || [])[1] || "";
			$('<a target="_blank" rel="noopener"></a>')
				.attr("href", row.drive_link)
				.append($('<span class="sp-lib-badge" style="background: #f2a23a;">☁️</span>'))
				.appendTo($td);
			const $type = $('<span class="sp-lib-type" style="color: #f2a23a;"></span>').text(`☁️ ${__("On the Drive")}`);
			if (ext) $("<small></small>").text(ext.toUpperCase()).appendTo($type);
			return $td.append($type);
		}
		if (!row.file) {
			$td.append('<span class="sp-lib-badge" style="background: #1f4678;">📝</span>');
			return $td.append($('<span class="sp-lib-type" style="color: #1f4678;"></span>').text(`📝 ${__("Note")}`));
		}
		const type = row.file.split(".").pop().toLowerCase();
		const [, sign, word, tint] = SP_LIB_TYPES.find(([test]) => test.test(type)) || [null, "📎", "Other File", "#7f8c8d"];
		const $type = $('<span class="sp-lib-type"></span>').css("color", tint).text(`${sign} ${__(word)}`);
		if (__(word).toUpperCase() !== type.toUpperCase()) $("<small></small>").text(type.toUpperCase()).appendTo($type);
		const $open = $('<a target="_blank" rel="noopener"></a>').attr("href", row.file).appendTo($td);
		this.open_on_press($open, row);
		if (row.thumb || SP_LIB_IMAGE.test(type)) {
			$('<img loading="lazy" decoding="async" alt="">').attr("src", row.thumb || row.file).appendTo($open);
		} else if (SP_LIB_VIDEO.test(type)) {
			const $video = $('<video muted playsinline preload="none"></video>').attr("data-src", `${row.file}#t=1`);
			$video.appendTo($open);
			$open.append('<span class="sp-lib-play">▶</span>');
			this.when_seen($video[0], () => {
				$video[0].preload = "metadata";
				$video[0].src = $video[0].dataset.src;
			});
		} else if (SP_LIB_PEEK.test(type)) {
			const colour = (SP_LIB_BADGES.find(([test]) => test.test(type)) || [null, "#7f8c8d"])[1];
			const $badge = $('<span class="sp-lib-badge"></span>').css("background", colour).text(type.toUpperCase());
			$badge.appendTo($open);
			this.when_seen($badge[0], () => this.peek(row, $badge, colour));
		} else {
			const colour = (SP_LIB_BADGES.find(([test]) => test.test(type)) || [null, "#7f8c8d"])[1];
			$('<span class="sp-lib-badge"></span>').css("background", colour).text(type.toUpperCase()).appendTo($open);
		}
		return $td.append($type); // under the preview, whichever it is
	}

	// the work done once the row comes into view, so a long folder does not fetch every file at once
	when_seen(el, work) {
		this.seen ||= new IntersectionObserver((entries) => {
			entries
				.filter((e) => e.isIntersecting)
				.forEach(({ target }) => {
					this.seen.unobserve(target);
					target.sp_seen();
				});
		});
		el.sp_seen = work;
		this.seen.observe(el);
	}

	// a sheet's first rows or a document's first lines, written small in place of its badge; the hover
	// text has them in full size. A file that cannot be read keeps its badge.
	async peek(row, $badge, colour) {
		const { message } = await frappe.call({ method: `${SP_LIB_API}.peek`, args: { name: row.name } });
		const lines = (message && (message.rows || message.lines)) || [];
		if (!lines.length) return;
		const $peek = $('<span class="sp-lib-peek" dir="auto"></span>').css("--sp-peek", colour);
		if (message.rows) {
			const $table = $("<table></table>").appendTo($peek);
			message.rows.forEach((cells) => {
				const $tr = $("<tr></tr>").appendTo($table);
				cells.forEach((c) => $("<td></td>").text(c).appendTo($tr));
			});
		} else {
			message.lines.forEach((line) => $("<div></div>").text(line).appendTo($peek));
		}
		const words = lines.map((l) => (Array.isArray(l) ? l.filter(Boolean).join(" · ") : l)).join("\n");
		$badge.closest("td").attr("title", `${__(row.kind)}\n${words}`);
		$badge.replaceWith($peek);
	}

	new_folder() {
		const parent = this.section || null;
		const where = parent ? this.path(parent).join(" › ") : __("the main sections");
		frappe.prompt(
			{ fieldname: "name", label: __("Folder Name"), fieldtype: "Data", reqd: 1 },
			async ({ name }) => {
				const { message } = await frappe.call({
					method: `${SP_LIB_API}.new_folder`,
					type: "POST",
					args: { name, parent },
				});
				frappe.show_alert({ message: __("Folder made: {0}", [name]), indicator: "green" });
				this.wanted = message; // opened, ready for its files
				this.load_tree();
			},
			__("New Folder in {0}", [where]),
			__("Make")
		);
	}

	// the folder, the folders in it and their files, after it says what goes
	remove_folder(s) {
		const esc = frappe.utils.escape_html;
		const where = esc(this.path(s.name).join(" › "));
		const folders = this.inside(s.name).length;
		const files = this.total(s);
		const what = folders || files
			? __("With it go {0} folders and {1} files in it.", [folders, files])
			: __("It is empty.");
		const message = `${__("Delete the folder «{0}»?", [where])}<br>${what}<br><b>${__("A deleted file does not come back.")}</b>`;
		frappe.confirm(message, async () => {
			await frappe.call({ method: `${SP_LIB_API}.delete_folder`, type: "POST", args: { name: s.name } });
			frappe.show_alert({ message: __("Folder deleted: {0}", [s.section_name]), indicator: "green" });
			// standing in it, or in a folder inside it: back to the folder it was in
			for (let o = this.by_name[this.section]; o; o = this.by_name[o.parent_section]) {
				if (o.name === s.name) this.section = s.parent_section || null;
			}
			this.load_tree();
		});
	}

	// «🔒 الصلاحيات»: who sees the folder, chosen by name by the admin; nothing changes before he
	// confirms (Eng. Mohamed, 22-12-2026)
	async folder_access(s) {
		const esc = frappe.utils.escape_html;
		const { message: info } = await frappe.call({ method: `${SP_LIB_API}.folder_access`, args: { name: s.name } });
		const said = {
			none: info.in_quotes ? __("By the case only") : __("Does not see it"),
			read: __("Sees and downloads"),
			upload: __("Uploads"),
		};
		const start = {};
		const rows = info.people.map((p) => {
			const who = `<td><b>${esc(p.full_name)}</b></td>`;
			if (p.manager) return `<tr>${who}<td colspan="3">${__("Database manager: sees and uploads everywhere")}</td></tr>`;
			if (!p.above_reads) return `<tr>${who}<td colspan="3" class="text-muted">${__("Closed to them by the folder above")}</td></tr>`;
			start[p.user] = info.in_quotes ? p.chosen || "none" : p.access;
			const cells = ["none", "read", "upload"].map((a) => {
				const off = a === "read" && p.above_uploads;
				return `<td><label style="font-weight:normal;${off ? "opacity:.5" : ""}">
					<input type="radio" name="sp-acc-${esc(p.user)}" data-user="${esc(p.user)}" value="${a}"
						${start[p.user] === a ? "checked" : ""} ${off ? "disabled" : ""}> ${said[a]}</label></td>`;
			});
			return `<tr>${who}${cells.join("")}</tr>`;
		});
		const note = info.in_quotes
			? __("A customer's folder: who sees what goes by the case. Whoever you choose here sees all of it.")
			: __("Whoever you give «Uploads» uploads and deletes in the folders inside it too; a folder closed here closes what is inside it.");
		const d = new frappe.ui.Dialog({
			title: `🔒 ${__("Permissions of {0}", [esc(this.path(s.name).join(" › "))])}`,
			size: "large",
			fields: [
				{
					// the admin's alone, the database manager's too («الملاحظات», Eng. Mohamed, 22-12-2026)
					fieldname: "admin_only",
					fieldtype: "Check",
					label: __("For the admin only"),
					description: __("No one sees it but you, the database manager too."),
					default: info.admin_only,
					onchange: () => d.fields_dict.people.$wrapper.toggle(!d.get_value("admin_only")),
				},
				{ fieldname: "people", fieldtype: "HTML" },
			],
			primary_action_label: __("Apply the Permissions"),
			primary_action: () => {
				const access = {};
				d.$wrapper.find("input[type=radio]:checked").each((i, el) => (access[el.dataset.user] = el.value));
				const names = Object.fromEntries(info.people.map((p) => [p.user, p.full_name]));
				const admin_only = d.get_value("admin_only") ? 1 : 0;
				const changed = Object.keys(access).filter((u) => access[u] !== start[u]);
				if (!changed.length && admin_only === info.admin_only) {
					frappe.show_alert({ message: __("Nothing changed."), indicator: "orange" });
					return;
				}
				const list = admin_only
					? `<li><b>${__("For the admin only")}</b>: ${__("No one sees it but you, the database manager too.")}</li>`
					: (admin_only !== info.admin_only ? `<li>${__("Open again by the choices below.")}</li>` : "") +
					  changed.map((u) => `<li><b>${esc(names[u])}</b>: ${said[start[u]]} ← ${said[access[u]]}</li>`).join("");
				frappe.confirm(`${__("Apply these permissions on «{0}»?", [esc(s.section_name)])}<ul>${list}</ul>`, async () => {
					await frappe.call({
						method: `${SP_LIB_API}.set_folder_access`,
						type: "POST",
						args: { name: s.name, access, admin_only },
					});
					d.hide();
					frappe.show_alert({ message: __("Permissions applied: {0}", [s.section_name]), indicator: "green" });
					this.load_tree();
				});
			},
		});
		d.fields_dict.people.$wrapper.html(`<p class="text-muted">${note}</p>
			<table class="table table-bordered"><tbody>${rows.join("")}</tbody></table>`);
		d.fields_dict.people.$wrapper.toggle(!info.admin_only);
		d.show();
	}

	kind_options() {
		return this.data.kinds.map((k) => ({ value: k, label: __(k) }));
	}
}
