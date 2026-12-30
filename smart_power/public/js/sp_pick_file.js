// A picture or a PDF chosen from the device, or from the files that are in the database already
// (Eng. Mohamed, 30-12-2026: a payment's receipt).
//   sp.pick_file((file) => …)   file: {url, name}
window.sp = window.sp || {};

const SP_PICK_TYPES = /\.(jpe?g|png|gif|webp|bmp|pdf)$/i;
const SP_PICK_ROWS = 100; // sp-allow-number: the files drawn at once, a screen size
const SP_PICK_WAIT = 400; // sp-allow-number: milliseconds after the last letter of a search

sp.pick_file = function (on_pick) {
	const dialog = new frappe.ui.Dialog({ title: __("Choose the File"), fields: [{ fieldname: "from", fieldtype: "HTML" }] });
	const $from = $(`<div class="d-flex flex-wrap" style="gap: 12px"></div>`).appendTo(dialog.get_field("from").$wrapper);
	const from = (text, press) =>
		$(`<button type="button" class="btn btn-default btn-lg" style="flex: 1 1 200px; padding: 24px 12px"></button>`)
			.text(text)
			.on("click", () => {
				dialog.hide();
				press();
			})
			.appendTo($from);
	from(`💻 ${__("From This Device")}`, () => sp.pick_from_device(on_pick));
	from(`📁 ${__("From the Database")}`, () => sp.pick_from_database(on_pick));
	dialog.show();
};

sp.pick_from_device = function (on_pick) {
	new frappe.ui.FileUploader({
		allow_multiple: false,
		allow_web_link: false,
		disable_file_browser: true,
		make_attachments_public: false,
		restrictions: { allowed_file_types: ["image/*", ".pdf"] },
		on_success: (file) => on_pick({ url: file.file_url, name: file.file_name }),
	});
};

// the folders the user sees, opened one inside the other, and a search in all of them
sp.pick_from_database = async function (on_pick) {
	const API = "smart_power.sp_core.library";
	const { sections } = await frappe.xcall(`${API}.tree`);
	const dialog = new frappe.ui.Dialog({ title: __("From the Database"), size: "large", fields: [{ fieldname: "files", fieldtype: "HTML" }] });
	const $wrapper = dialog.get_field("files").$wrapper;
	const $search = $(`<input type="search" class="form-control mb-3">`)
		.attr({ placeholder: __("Search by the file's name"), "aria-label": __("Search by the file's name") })
		.appendTo($wrapper);
	const $list = $(`<div style="max-height: 55vh; overflow: auto"></div>`).appendTo($wrapper);
	const row = (icon, text, more, press) =>
		$(`<button type="button" class="btn btn-default btn-block d-flex align-items-center mb-1" style="gap: 10px; text-align: start; white-space: normal"></button>`)
			.append(icon, $("<bdi></bdi>").text(text), $(`<span class="text-muted small" style="margin-inline-start: auto"></span>`).text(more || ""))
			.on("click", press)
			.appendTo($list);
	const draw_files = (files) => {
		const shown = files.filter((f) => SP_PICK_TYPES.test(f.file || ""));
		shown.slice(0, SP_PICK_ROWS).forEach((f) => {
			const $icon = f.thumb
				? $(`<img alt="" loading="lazy" style="width: 44px; height: 44px; object-fit: cover; border-radius: 6px">`).attr("src", f.thumb)
				: $("<span></span>").text(/\.pdf$/i.test(f.file) ? "📄" : "🖼");
			row($icon, f.title, f.section_name, () => {
				dialog.hide();
				on_pick({ url: f.file, name: f.title });
			});
		});
		if (shown.length > SP_PICK_ROWS) {
			$(`<div class="text-muted p-2"></div>`).text(__("The first {0} files: search for the one you want.", [SP_PICK_ROWS])).appendTo($list);
		}
		return shown.length;
	};
	let asked = 0; // only the last press or search is drawn
	const show = async (args, folders, back) => {
		const mine = ++asked;
		const files = args ? await frappe.xcall(`${API}.files`, args) : [];
		if (mine !== asked) return;
		$list.empty();
		if (back) row("↩", __("Back"), "", back);
		folders.forEach((s) => row("📁", s.section_name, "", () => open(s)));
		const count = draw_files(args && args.section ? files.filter((f) => f.section === args.section) : files);
		if (!count && !folders.length) $(`<div class="text-muted p-3"></div>`).text(__("No picture or PDF here.")).appendTo($list);
	};
	const open = (at) => {
		const parent = at && (sections.find((s) => s.name === at.parent_section) || null);
		const folders = sections.filter((s) => (s.parent_section || null) === (at ? at.name : null));
		return show(at && at.files ? { section: at.name } : null, folders, at && (() => open(parent)));
	};
	let typing;
	$search.on("input", () => {
		clearTimeout(typing);
		typing = setTimeout(() => {
			const search = $search.val().trim();
			search ? show({ search }, []) : open(null);
		}, SP_PICK_WAIT);
	});
	dialog.show();
	open(null);
};
