// «إرسال» for any file, the same everywhere: the price list, the database's folders and the quotes
// (Eng. Mohamed, 22-12-2026). A phone's share sheet has every app and takes the file itself. A
// computer's share sheet gives the file to the WhatsApp program of Windows, which may stay on its
// first screen when it is not signed in (Eng. Mohamed, 24-12-2026): there the ways are ours, with
// WhatsApp opened in the browser. No site may put a file in a WhatsApp chat, so its message carries
// a link to the file, or the file is downloaded and attached by hand, its steps said before
// WhatsApp covers them (Eng. Mohamed, 26-12-2026; sp_core/file_link.py).
//
//     sp.on_phone()                         whether this is a phone or a tablet
//     sp.send_file(file, mobile, url)       the window of ways; url: the file's own, when the system
//                                           keeps it; WhatsApp opens on this mobile's chat, if any
//     sp.send_by_whatsapp(file, mobile, url)  the same window, at its WhatsApp step
//     sp.whatsapp_url(mobile, text)         WhatsApp in the browser, on a mobile's chat, if any,
//                                           with the message written
window.sp = window.sp || {};

(function () {
	sp.on_phone = () => /Android|iPhone|iPad|iPod/i.test(navigator.userAgent);

	// An Egyptian mobile (01xxxxxxxxx) in WhatsApp's international form (201xxxxxxxxx)
	sp.whatsapp_url = (mobile, text) => {
		const digits = (mobile || "").replace(/\D/g, "");
		const phone = digits.startsWith("0") ? `2${digits}` : digits; // sp-allow-number: Egypt country code
		const args = [phone && `phone=${phone}`, text && `text=${encodeURIComponent(text)}`].filter(Boolean);
		return `https://web.whatsapp.com/${args.length ? `send?${args.join("&")}` : ""}`;
	};

	const LINK_DAYS = 7; // sp-allow-number: as DAYS of sp_core/file_link.py

	const in_base64 = (file) =>
		new Promise((done, failed) => {
			const reader = new FileReader();
			reader.onload = () => done(reader.result.split(",")[1]);
			reader.onerror = () => failed(reader.error);
			reader.readAsDataURL(file);
		});

	// The file's link, on this site's address: whoever has it opens the file until its last day
	async function link_of(file, url) {
		const args = url ? { file_url: url } : { file_name: file.name, content: await in_base64(file) };
		const { message } = await frappe.call({
			method: "smart_power.sp_core.file_link.make",
			type: "POST",
			args,
			freeze: true,
			freeze_message: __("Making the link…"),
		});
		return `${window.location.origin}${message.path}`;
	}

	const save_as = (file) => {
		const url = URL.createObjectURL(file);
		Object.assign(document.createElement("a"), { href: url, download: file.name }).click();
	};

	// WhatsApp on a computer: a message with the link, or the file itself attached by hand
	function whatsapp_step($box, file, mobile, url) {
		const button = (label, kind, press) =>
			$(`<button type="button" class="btn btn-block"></button>`).addClass(kind).text(label).on("click", press);
		const note = (text) => $(`<p class="text-muted" style="margin: 6px 0 18px;"></p>`).text(text);
		const $open = $("<div></div>").hide();
		const by_link = async () => {
			// opened on the press itself: a browser stops a window that opens later
			const chat = window.open("", "_blank");
			let address;
			try {
				const link = await link_of(file, url);
				address = sp.whatsapp_url(mobile, `${file.name.replace(/\.\w+$/, "")}\n${link}`);
			} catch (e) {
				if (chat) chat.close();
				return; // the reason is on the screen already
			}
			if (chat) {
				chat.opener = null;
				chat.location.replace(address);
				return;
			}
			const $link = $(`<a class="btn btn-default btn-block mt-2" target="_blank" rel="noopener"></a>`);
			$link.attr("href", address).text(__("The link is ready: open WhatsApp"));
			$open.empty().append($link).show();
		};
		const by_hand = () => {
			window.open(sp.whatsapp_url(mobile), "_blank", "noopener");
			save_as(file);
		};
		const steps = [
			__("Open the chat of whoever you send it to."),
			__("Press the clip 📎 beside the message box, then «Document»."),
			__("Pick the file from «Downloads»: it is the newest there."),
			__("Press Send."),
		];
		const $steps = $(`<ol style="margin: 6px 0; padding-inline-start: 20px;"></ol>`);
		steps.forEach((step) => $("<li></li>").text(step).appendTo($steps));
		$box.empty().append(
			button(`🔗 ${__("Send a Link to the File")}`, "btn-primary", by_link),
			$open,
			note(
				mobile
					? __("The chat opens with the message written: press Send. Whoever has the link opens the file for {0} days.", [LINK_DAYS])
					: __("Pick the name in WhatsApp: the message is written, press Send. Whoever has the link opens the file for {0} days.", [LINK_DAYS])
			),
			button(`📎 ${__("Send the File Itself")}`, "btn-default", by_hand),
			note(__("The file is downloaded and WhatsApp opens, then:")).css("margin-bottom", 0),
			$steps
		);
	}

	const name_line = (file) => $("<p></p>").append($("<b></b>").append($("<bdi></bdi>").text(file.name)));

	sp.send_by_whatsapp = function (file, mobile, url) {
		const dialog = new frappe.ui.Dialog({
			title: __("Send by WhatsApp"),
			fields: [{ fieldtype: "HTML", fieldname: "ways" }],
		});
		const $box = dialog.fields_dict.ways.$wrapper.empty().append(name_line(file));
		whatsapp_step($("<div></div>").appendTo($box), file, mobile, url);
		dialog.show();
	};

	sp.send_file = function (file, mobile, url) {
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
		const download = () => save_as(file);
		const by_phone = sp.on_phone() && can_share;
		const whatsapp = () => {
			if (by_phone) return share();
			$ways.hide();
			$said.hide();
			whatsapp_step($step, file, mobile, url);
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
		name_line(file).appendTo($box);
		const $ways = $(`<div style="display: grid; grid-template-columns: 1fr 1fr; gap: 10px;"></div>`).appendTo($box);
		const $said = $(`<div class="alert alert-info" style="margin-top: 12px;"></div>`).hide().appendTo($box);
		const $step = $("<div></div>").appendTo($box);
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
