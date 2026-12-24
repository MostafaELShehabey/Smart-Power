// The item's catalogues and datasheets from Smart Power's database (Eng. Mohamed, 22-12-2026):
// each opens in a new tab; the folder it is in is written under it.
frappe.ui.form.on("Item", {
	refresh(frm) {
		const field = frm.fields_dict.sp_catalogue_files;
		if (!field || frm.is_new()) return;
		const $box = $(field.wrapper).empty();
		frappe.call({
			method: "smart_power.sp_core.catalogue_links.item_files",
			args: { item: frm.doc.name },
			callback: (r) => {
				const rows = r.message || [];
				const open = (row) => row.file || row.drive_link || "";
				const kind = (row) => __(row.kind || "File");
				const list = rows.length
					? rows
							.map(
								(row) => `<div class="sp-item-file" style="margin-bottom:6px">
						<a href="${encodeURI(open(row))}" target="_blank" rel="noopener">
						<b>${frappe.utils.escape_html(row.title)}</b></a>
						<span class="text-muted"> — ${frappe.utils.escape_html(kind(row))}</span>
						<div class="text-muted small">${frappe.utils.escape_html(row.where || "")}</div>
					</div>`
							)
							.join("")
					: `<div class="text-muted">${__(
							"No catalogue or datasheet is tied to this item yet: from the file in Smart Power's database, «Items»."
					  )}</div>`;
				$box.html(`<label class="control-label">${__("Catalogues and Datasheets")}</label>${list}`);
			},
		});
	},
});
