// «إرسال» for any file, the same everywhere: the price list, the database's folders and the quotes
// (Eng. Mohamed, 22-12-2026). A phone's share sheet has every app and takes the file itself. A
// computer's share sheet gives the file to the WhatsApp program of Windows, which may stay on its
// first screen when it is not signed in (Eng. Mohamed, 24-12-2026): there the ways are ours, with
// WhatsApp opened in the browser, the file downloaded, and the last step said.
//
//     sp.on_phone()                 whether this is a phone or a tablet
//     sp.send_file(file, mobile)    the window; WhatsApp opens on this mobile's chat, if any
//     sp.whatsapp_url(mobile)       WhatsApp in the browser, on a mobile's chat, if any
window.sp = window.sp || {};

(function () {
	sp.on_phone = () => /Android|iPhone|iPad|iPod/i.test(navigator.userAgent);

	// An Egyptian mobile (01xxxxxxxxx) in WhatsApp's international form (201xxxxxxxxx)
	sp.whatsapp_url = (mobile) => {
		const digits = (mobile || "").replace(/\D/g, "");
		const phone = digits.startsWith("0") ? `2${digits}` : digits; // sp-allow-number: Egypt country code
		return `https://web.whatsapp.com/${phone ? `send?phone=${phone}` : ""}`;
	};

	sp.send_file = function (file, mobile) {
		const esc = frappe.utils.escape_html;
		const data = { files: [file], title: file.name };
		const ext = (file.name.match(/\.\w+$/) || [""])[0].toLowerCase();
		const type = file.type.split(";")[0]; // without its charset
		const can_share = !!(navigator.canShare && navigator.canShare(data));
		const share = async () => {
			try {
				await navigator.share(data);
			} catch (e) {
				if (e.name !== "AbortError") frappe.msgprint(esc(e.message));
			}
		};
		const download = () => {
			const url = URL.createObjectURL(file);
			Object.assign(document.createElement("a"), { href: url, download: file.name }).click();
		};
		const by_phone = sp.on_phone() && can_share;
		const whatsapp = () => {
			if (by_phone) return share();
			window.open(sp.whatsapp_url(mobile), "_blank", "noopener");
			download();
			say(__("The file was downloaded and WhatsApp opened: pick the chat, then drag the file into it or attach it."));
		};
		const drive = async () => {
			if (by_phone) return share();
			if (!window.showSaveFilePicker) {
				window.open("https://drive.google.com/drive/my-drive", "_blank", "noopener");
				download();
				say(__("The file was downloaded and Drive opened: drag the file into the folder you want."));
				return;
			}
			// the Drive's folder on the computer syncs by itself; the browser opens on it next time (id)
			try {
				const handle = await window.showSaveFilePicker({
					id: "sp-drive",
					suggestedName: file.name,
					...(ext && type ? { types: [{ accept: { [type]: [ext] } }] } : {}),
				});
				const out = await handle.createWritable();
				await out.write(file);
				await out.close();
				say(__("Saved. If the folder is in «My Drive», it goes up to Drive by itself."));
			} catch (e) {
				if (e.name !== "AbortError") frappe.msgprint(esc(e.message));
			}
		};
		const bluetooth = () => {
			if (by_phone) return share();
			download();
			say(__("The file was downloaded: right-click it, then «Send to», then «Bluetooth device»."));
		};
		const dialog = new frappe.ui.Dialog({
			title: __("Send With"),
			fields: [{ fieldtype: "HTML", fieldname: "ways" }],
		});
		const $box = dialog.fields_dict.ways.$wrapper.empty();
		$(`<p></p>`).append($("<b></b>").append($("<bdi></bdi>").text(file.name))).appendTo($box);
		const $ways = $(`<div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px;"></div>`).appendTo($box);
		const $said = $(`<div class="alert alert-info" style="margin-top: 12px;"></div>`).hide().appendTo($box);
		const say = (text) => $said.text(text).show();
		const ways = [
			["💬", __("WhatsApp"), whatsapp],
			["☁️", __("Google Drive"), drive],
			["📶", __("Bluetooth"), bluetooth],
		];
		if (can_share) ways.push(["📤", __("Other Apps"), share]);
		ways.forEach(([icon, label, press]) =>
			$(`<button type="button" class="btn btn-default" style="padding: 14px;"></button>`)
				.text(`${icon} ${label}`)
				.on("click", press)
				.appendTo($ways)
		);
		dialog.show();
	};
})();
