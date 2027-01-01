// A note spoken in place of typing it (Eng. Mohamed, 27-12-2026): the microphone under the note records, and
// where the browser writes what it hears (Chrome and Edge on a computer) the words go in the note too.
//   const voice = new sp.voice.Note(field)   the button, the time and the recording under a text field
//   await voice.stop()                       the recording is whole, its last words in the note
//   await voice.upload(case)                 the recording saved on the case: its address, or nothing
//   sp.voice.player(url) / sp.voice.html(url)   the recording where the note is shown
//   sp.voice.box(url, remove)                the same with its buttons: download, speed, delete
window.sp = window.sp || {};
sp.voice = {};

const SP_VOICE_BITS = 32000; // sp-allow-number: bits a second, enough for speech
const SP_VOICE_WAIT = 2500; // sp-allow-number: milliseconds the last words are waited for
const SP_VOICE_TICK = 500; // sp-allow-number: milliseconds between two looks at the clock
const SP_VOICE_SPEEDS = ["0.75", "1", "1.25", "1.5", "2"];
const SP_VOICE_KINDS = [
	["audio/mp4", "m4a"],
	["audio/webm", "webm"],
	["audio/ogg", "ogg"],
];

sp.voice.html = (url) =>
	url
		? `<div><audio controls preload="none" style="height: 32px; max-width: 100%; margin-top: 4px" src="${frappe.utils.escape_html(
				url
		  )}"></audio></div>`
		: "";
sp.voice.player = (url) => $(sp.voice.html(url));

// the recording with its own buttons under it, in place of the browser's menu: download, the speed, and
// delete for whoever may (Eng. Mohamed, 1-1-2027)
sp.voice.box = (url, remove) => {
	if (!url) return $();
	const $box = $("<div></div>").append(sp.voice.player(url));
	const audio = $box.find("audio").attr("controlslist", "nodownload noplaybackrate")[0];
	const $bar = $(`<div class="d-flex flex-wrap align-items-center mt-1" style="gap: 6px"></div>`).appendTo($box);
	$(`<a class="btn btn-xs btn-default"></a>`)
		.attr({ href: url, download: "" })
		.text(`⬇ ${__("Download")}`)
		.appendTo($bar);
	const $speed = $(`<select class="btn btn-xs btn-default"></select>`)
		.attr("aria-label", __("Speed"))
		.on("change", () => (audio.playbackRate = flt($speed.val())))
		.appendTo($bar);
	SP_VOICE_SPEEDS.forEach((speed) => $("<option></option>").val(speed).text(`${__("Speed")} ${speed}×`).appendTo($speed));
	$speed.val("1");
	if (remove) {
		$(`<button type="button" class="btn btn-xs btn-default text-danger"></button>`)
			.text(`🗑 ${__("Delete")}`)
			.on("click", () => frappe.confirm(__("Delete this recording for good? What is written stays."), remove))
			.appendTo($bar);
	}
	return $box;
};

sp.voice.Note = class {
	constructor(field) {
		this.field = field;
		this.file = null;
		this.url = null; // where it was saved
		this.$box = $(`<div style="margin-top: 6px"></div>`).insertAfter(field.$input);
		this.draw();
	}

	button(text, kind, press) {
		return $(`<button type="button" class="btn btn-sm ${kind}" style="margin-inline-end: 8px"></button>`)
			.text(text)
			.on("click", press)
			.appendTo(this.$box);
	}

	draw() {
		this.$box.empty();
		if (this.recorder) {
			this.button(`⏹ ${__("Stop Recording")}`, "btn-danger", () => this.stop());
			this.$time = $(`<bdi dir="ltr" style="color: #c0392b; font-weight: bold"></bdi>`).appendTo(this.$box);
			this.tell_time();
			return;
		}
		if (this.file) {
			this.$box.append(sp.voice.player(this.play || (this.play = URL.createObjectURL(this.file))));
			this.button(`🗑 ${__("Remove the Recording")}`, "btn-default", () => {
				this.forget();
				this.draw();
			}).css("margin-top", "6px");
			return;
		}
		this.button(`🎤 ${__("Say It by Voice")}`, "btn-default", () => this.start());
	}

	tell_time() {
		const seconds = Math.floor((Date.now() - this.began) / 1000); // sp-allow-number: milliseconds in a second
		const two = (n) => String(n).padStart(2, "0"); // sp-allow-number: digits
		this.$time.text(`${two(Math.floor(seconds / 60))}:${two(seconds % 60)}`); // sp-allow-number: seconds in a minute
	}

	forget() {
		if (this.play) URL.revokeObjectURL(this.play);
		this.file = this.play = this.url = null;
	}

	async start() {
		if (!navigator.mediaDevices || !window.MediaRecorder) {
			frappe.msgprint(__("This browser cannot record. Open the system in Chrome or Edge."));
			return;
		}
		if (this.asking) return;
		this.asking = true;
		// one microphone: the note recorded beside this one is ended, its words kept
		if (sp.voice.now && sp.voice.now !== this) await sp.voice.now.stop();
		let stream;
		try {
			stream = await navigator.mediaDevices.getUserMedia({ audio: true });
		} catch (e) {
			frappe.msgprint(__("The microphone did not open. Allow it for this site beside the address, then press again."));
			return;
		} finally {
			this.asking = false;
		}
		if (this.closed) {
			stream.getTracks().forEach((t) => t.stop());
			return;
		}
		const [type, extension] = SP_VOICE_KINDS.find(([kind]) => MediaRecorder.isTypeSupported(kind)) || ["", "webm"];
		const recorder = new MediaRecorder(stream, { ...(type && { mimeType: type }), audioBitsPerSecond: SP_VOICE_BITS });
		const parts = [];
		recorder.ondataavailable = (e) => e.data.size && parts.push(e.data);
		this.done = new Promise((resolve) => {
			recorder.onstop = () => {
				stream.getTracks().forEach((t) => t.stop());
				clearInterval(this.clock);
				this.recorder = null;
				if (parts.length && !this.closed) {
					this.file = new File(parts, `voice.${extension}`, { type: type || "audio/webm" });
				}
				this.draw();
				resolve();
			};
		});
		this.recorder = recorder;
		sp.voice.now = this;
		this.began = Date.now();
		recorder.start();
		this.clock = setInterval(() => this.tell_time(), SP_VOICE_TICK);
		this.write();
		this.draw();
	}

	// what is heard, written in the note after what it has. A phone gives the microphone to one of the
	// two only: there the recording is enough
	write() {
		this.heard = null;
		const Listener = window.SpeechRecognition || window.webkitSpeechRecognition;
		if (!Listener || /Android|iPhone|iPad/.test(navigator.userAgent)) return;
		const before = (this.field.get_value() || "").trim();
		const listener = new Listener();
		listener.lang = "ar-EG";
		listener.continuous = true;
		listener.interimResults = true;
		let kept = ""; // the words of the turns that ended
		let turn = "";
		listener.onresult = (e) => {
			turn = Array.from(e.results, (r) => r[0].transcript.trim()).join(" ");
			const words = [before, kept, turn].filter(Boolean).join(" ");
			if (!this.closed) this.field.set_value(words);
		};
		this.heard = new Promise((resolve) => {
			listener.onerror = (e) => {
				// silence ends a turn; anything else (no network, not allowed) ends the writing
				if (e.error !== "no-speech") this.listener = null;
			};
			listener.onend = () => {
				kept = [kept, turn].filter(Boolean).join(" ");
				turn = "";
				if (this.recorder && this.listener) {
					try {
						return listener.start();
					} catch (e) {
						this.listener = null;
					}
				}
				resolve();
			};
		});
		this.listener = listener;
		try {
			listener.start();
		} catch (e) {
			this.listener = this.heard = null;
		}
	}

	async stop() {
		if (!this.recorder) return;
		const { listener, heard } = this;
		this.listener = null; // not started again
		if (listener) listener.stop();
		if (this.recorder.state !== "inactive") this.recorder.stop();
		await this.done;
		// the last words come a moment after the voice stops
		if (heard) await Promise.race([heard, new Promise((resolve) => setTimeout(resolve, SP_VOICE_WAIT))]);
	}

	async upload(case_name) {
		return this.upload_to("smart_power.sp_sales.followup.upload_voice", { case: case_name });
	}

	async upload_to(method, values = {}) {
		if (!this.file || this.url) return this.url;
		const form = new FormData();
		Object.entries(values).forEach(([key, value]) => form.append(key, value));
		form.append("file", this.file, this.file.name);
		const answer = await fetch(`/api/method/${method}`, {
			method: "POST",
			headers: { "X-Frappe-CSRF-Token": frappe.csrf_token, Accept: "application/json" },
			body: form,
		});
		if (!answer.ok) {
			frappe.throw(__("The recording was not saved. Press Save again, or remove it and type the note."));
		}
		this.url = (await answer.json()).message;
		return this.url;
	}

	close() {
		this.closed = true;
		this.stop();
		this.forget();
	}
};
